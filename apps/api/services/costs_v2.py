"""Unit cost for many products at once: typed in a list or pasted from a
spreadsheet. Products that sell come first; without cost there is no profit."""
from ..security import effective_roles
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from ..models import SKU
from ..security import permissions
from .assortment import DEMO_CODES
from .access_scope_guard import context_for_actor, sku_predicates
from . import workspace_v2 as read


def can_edit(user):
    return 'catalog.write' in permissions(user) or 'finance' in effective_roles(user)


def missing_products(db, user):
    return select(SKU).where(
        *sku_predicates(db, context_for_actor(user)),
        SKU.status != 'archived', SKU.code.not_in(DEMO_CODES),
        or_(SKU.cost.is_(None), SKU.cost == 0),
    )


def missing_count(db, user):
    return db.scalar(missing_products(db, user).with_only_columns(func.count(SKU.id)))


def listing(db, user):
    start, end = read.period()
    # Drafts too: a new product needs its cost before it sells.
    items = [p for p in read.products(db, user, start, end, q='', status='', offset=0, limit=1000)['items'] if p['code'] not in DEMO_CODES and p['status'] != 'archived']
    from .calculation_center import business_today
    from .product_cost_history import DatedCosts
    today = business_today(db, user['tenant_id'])
    dated = DatedCosts(db, user['tenant_id'], [p['id'] for p in items]).rows
    # With dated versions an edit here starts today; without them it is the
    # cost of the whole sales history (see DatedCosts.value).
    since = lambda identity: next((r.effective_on.isoformat() for r in reversed(dated.get(identity, [])) if r.effective_on <= today), None)
    rows = [{'id': p['id'], 'code': p['code'], 'name': p['name'], 'ean': p.get('ean'), 'version': p['version'], 'cost': p['cost'],
             'units': p['units'], 'revenue': p['revenue'], 'price': p['price'], 'dated': bool(dated.get(p['id'])), 'cost_since': since(p['id'])} for p in items]
    rows.sort(key=lambda r: (r['cost'] is not None, r['units'] is None, -(r['units'] or 0), r['name']))
    return {'items': rows, 'missing': sum(1 for r in rows if r['cost'] is None), 'since': start.isoformat(), 'until': end.isoformat(), 'today': today.isoformat(), 'can_edit': can_edit(user)}


def save(db, user, items):
    """Each product separately: one that changed meanwhile is reported, the rest are saved."""
    from ..domains.catalog import invalidate_approvals
    from .operations import claim
    from .audit import log
    if not can_edit(user): raise HTTPException(403, 'Нет права менять себестоимость')
    saved, failed = 0, []
    for item in items:
        sku = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id == item.id).with_for_update())
        if not sku: failed.append({'id': item.id, 'message': 'Товар не найден'}); continue
        if sku.version != item.version: failed.append({'id': item.id, 'message': 'Товар изменился. Обновите страницу'}); continue
        if sku.cost == item.cost: continue
        before = sku.cost
        claim(db, sku, item.version)
        sku.cost = item.cost
        from .product_cost_history import record_legacy_edit
        record_legacy_edit(db, user, sku, before)
        invalidate_approvals(db, sku, user)
        log(db, user, 'catalog.cost_updated', {'id': sku.id, 'before': str(before), 'after': str(item.cost), 'bulk': True})
        saved += 1
    return {'saved': saved, 'failed': failed}
