"""Indexed data versions shared by screen caches and durable snapshots.

Business audit's (created_at, id) is an append-only version, not a row count.
Source marks cover importers that update data outside the audited UI commands.
"""
from hashlib import sha256
import json
from weakref import WeakKeyDictionary
from sqlalchemy import func, or_, select
from ..models import Audit, SKU
from ..marketplace_work_models import MarketplaceFact, MarketplaceJob, MarketplaceOffer
from ..report_models import FactSKUDay
from ..platform_models import PlatformDataVersion

FINANCE = ('finance.', 'cash.', 'pnl.', 'cost', 'calculation', 'opex', 'expense',
           'reports.', 'table_changed', 'product.', 'sku.', 'offer.', 'marketplace.', 'lot_', 'order_payment')
SALES = ('sales.', 'sales_', 'reports.', 'marketplace.', 'product.', 'sku.', 'offer.',
         'rule.', 'workspace.', 'stock', 'warehouse.', 'integration.', 'price', 'cost', 'calculation')
PRODUCTS = SALES + ('catalog.', 'quality.', 'design.', 'content.', 'mp_action.', 'task', 'review', 'compliance.',
                    'fulfillment.', 'inventory.')
SUPPLY = PRODUCTS + ('purchase.', 'receipt.', 'supplier.', 'procurement.', 'shipment.', 'order_payment.')
SOURCES = {
    'finance': (MarketplaceJob, MarketplaceFact, FactSKUDay, SKU, MarketplaceOffer),
    'sales': (MarketplaceJob, MarketplaceFact, FactSKUDay, SKU, MarketplaceOffer),
    'products': (MarketplaceJob, MarketplaceFact, FactSKUDay, SKU, MarketplaceOffer),
    'supply': (MarketplaceJob, MarketplaceFact, FactSKUDay, SKU, MarketplaceOffer),
    'all': (MarketplaceJob, MarketplaceFact, FactSKUDay, SKU, MarketplaceOffer),
}


def business_audit(tenant):
    return select(Audit.created_at, Audit.id).where(
        Audit.tenant_id == tenant, ~Audit.action.like('platform.snapshot%'),
        ~Audit.action.like('auth.%'), ~Audit.action.like('platform.prefs.%'),
        Audit.action != 'integration.onec_attempt')


def version(db, tenant, *, domain='all', prefixes=()):
    audit = business_audit(tenant)
    if prefixes:
        audit = audit.where(or_(*(Audit.action.startswith(p, autoescape=True) for p in prefixes)))
    newest = db.execute(audit.order_by(Audit.created_at.desc(), Audit.id.desc()).limit(1)).first()
    generation = (db.scalar(select(PlatformDataVersion.version).where(
        PlatformDataVersion.tenant_id == tenant, PlatformDataVersion.domain == domain)) or 0) if _has_versions(db) else 0
    marks = [generation, tuple(newest) if newest else None]
    for model in SOURCES[domain]:
        query = select(func.max(model.updated_at)).where(model.tenant_id == tenant)
        if model is MarketplaceJob:
            # A queued job or heartbeat has not changed source data yet.
            query = query.where(model.status.in_(('done', 'failed')))
        marks.append(db.scalar(query))
    return sha256(json.dumps(marks, default=str, separators=(',', ':')).encode()).hexdigest()


def request_version(db, tenant, *, domain='all', prefixes=()):
    # Session == request or a worker calculation. Transaction identity ensures
    # a later commit in tests/tools cannot reuse an earlier request's stamp.
    scope = db.info.get('projection-request')
    if scope is None:
        db.connection()
        scope = db.get_transaction()
    # A read projection deliberately commits each materialized SELECT. Its
    # request stamp remains stable across those commits; publication rechecks
    # the uncached source version after computation.
    key = ('platform-version', scope, tenant, domain, tuple(prefixes))
    if key not in db.info:
        db.info[key] = version(db, tenant, domain=domain, prefixes=prefixes)
    return db.info[key]


_VERSION_TABLE = WeakKeyDictionary()


def _has_versions(db):
    """The counter must never break an audited write on a schema/fixture without the table."""
    bind = db.get_bind()
    key = getattr(bind, 'engine', bind)
    if key not in _VERSION_TABLE:
        from sqlalchemy import inspect
        # Inspect through the session's own connection: a fresh checkout would end its transaction on StaticPool.
        _VERSION_TABLE[key] = inspect(db.connection()).has_table(PlatformDataVersion.__tablename__)
    return _VERSION_TABLE[key]


def advance(db, tenant, action):
    """Monotonic versions commit/roll back with their audited business write."""
    if action.startswith(('platform.snapshot', 'auth.', 'platform.prefs.')):
        return
    if not _has_versions(db):
        return
    domains = ['all'] + [domain for domain, prefixes in (
        ('finance', FINANCE), ('sales', SALES), ('products', PRODUCTS), ('supply', SUPPLY)) if action.startswith(prefixes)]
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    insert = pg_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
    with db.no_autoflush:
        for domain in domains:
            db.execute(insert(PlatformDataVersion).values(tenant_id=tenant, domain=domain, version=1).on_conflict_do_update(
                index_elements=['tenant_id', 'domain'], set_={'version': PlatformDataVersion.version + 1}))
