"""Read source checkpoints for the DD1 summaries."""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import and_, inspect, select

from ..finance_source_models import FinancialLinkedSource
from ..marketplace_work_models import MarketplaceAccount, MarketplaceStream
from ..models import now
from ..security import permissions
from ..warehouse_stock_models import IntegrationKey, OnecStockSettings, WarehouseStockSnapshot
from . import attention_rules
from .onec_stock import freshness
from .queue_health import utc


class StaleSource(BaseModel):
    source: attention_rules.SourceKind
    provider: attention_rules.Provider | None = None
    reason: Literal['failed', 'outdated']
    age_days: Decimal | None
    limit_days: Decimal
    last_success_at: datetime | None = None


def sources(db, user, instant=None):
    instant = utc(instant or now())
    settings = attention_rules.read(db, user)
    if not settings.rules['stale'].enabled:
        return []
    tenant = user['tenant_id']
    grants = permissions(user)
    warnings = []

    def exists(*models):
        return db.get_bind().dialect.name != 'sqlite' or all(
            inspect(db.connection()).has_table(model.__tablename__) for model in models)

    def check(kind, timestamp=None, *, seconds=None, provider=None, failed=False):
        if timestamp is not None:
            seconds = max(0, (instant - utc(timestamp)).total_seconds())
        age = Decimal(str(seconds)) / 86400 if seconds is not None else None
        if age is None and not failed:
            return
        rule = attention_rules.evaluate(settings, 'stale', age if age is not None else 0,
                                        target=settings.freshness_days[kind], failed=failed)
        if rule:
            warnings.append(StaleSource(source=kind, provider=provider, reason='failed' if failed else 'outdated',
                                        age_days=age.quantize(Decimal('.01')) if age is not None else None,
                                        limit_days=rule.threshold,
                                        last_success_at=utc(timestamp) if timestamp is not None else
                                        instant - timedelta(seconds=float(seconds)) if seconds is not None else None))

    kinds = set()
    if grants & {'sales.read', 'reports.read'}:
        kinds.update(('sales', 'prices'))
    if 'finance.read' in grants:
        kinds.add('finance')
    if 'catalog.read' in grants:
        kinds.add('stocks')
    if grants & {'marketing.read', 'sales.read'}:
        kinds.add('ads')
    if 'reviews.read' in grants:
        kinds.update(('reviews', 'questions'))
    if 'catalog.read' in grants:
        kinds.add('catalog')
    source_names = {'reviews': 'feedback', 'questions': 'feedback', 'catalog': 'content', 'stocks': 'stock'}
    if kinds and exists(MarketplaceAccount, MarketplaceStream):
        streams = db.execute(select(MarketplaceAccount.provider, MarketplaceStream.kind,
                                     MarketplaceStream.last_success_at, MarketplaceStream.error)
            .join(MarketplaceStream, and_(MarketplaceStream.account_id == MarketplaceAccount.id,
                                         MarketplaceStream.tenant_id == MarketplaceAccount.tenant_id))
            .where(MarketplaceAccount.tenant_id == tenant, MarketplaceStream.kind.in_(kinds),
                   MarketplaceStream.enabled.is_(True)).order_by(MarketplaceAccount.provider, MarketplaceStream.kind))
        for provider, kind, timestamp, error in streams:
            check(source_names.get(kind, kind), timestamp, provider=provider, failed=bool(error))
    if 'finance.read' in grants and exists(FinancialLinkedSource):
        links = db.scalars(select(FinancialLinkedSource).where(
            FinancialLinkedSource.tenant_id == tenant, FinancialLinkedSource.enabled.is_(True)))
        for link in links:
            name = ' '.join(link.name.upper().split())
            if 'ТОНЯ ПП' in name:
                check('tonya', link.last_success_at, failed=bool(link.last_error_code))
            if 'ЮНИТ ОБЩИЙ' in name:
                check('unit_sheet', link.last_success_at, failed=bool(link.last_error_code))
    if 'catalog.read' in grants and exists(IntegrationKey, OnecStockSettings, WarehouseStockSnapshot):
        warehouse = freshness(db, tenant, instant)
        if warehouse['status'] != 'unconfigured':
            check('fulfillment', seconds=warehouse['age_seconds'])
    return warnings
