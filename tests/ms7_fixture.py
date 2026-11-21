"""Synthetic transactions, dates, cost versions and captured promotions for MS7."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from apps.api.calculation_models import ProductCostVersion
from apps.api.marketplace_work_models import MarketplaceFact, MarketplacePromoItem
from apps.api.models import SKU, now
from apps.api.report_models import BITS, FactSKUDay
from apps.api.services.marketplace_data_policy import business_day
from apps.api.workspace_models import ProductPolicy


def fact(db, tenant, sku, *, provider='wb', account='account', offer=None, ago=1, **values):
    defaults = dict(revenue=1000, units=10, returns=0, commission=120, logistics=70, ads=30, storage=20)
    metrics = {**defaults, **values}
    row = FactSKUDay(tenant_id=tenant, sku_id=sku, provider=provider, account_id=account,
                    offer=offer or sku, grain='offer', day=business_day(now()) - timedelta(days=ago),
                    complete_mask=sum(BITS[key] for key, value in metrics.items() if value is not None), **metrics)
    db.add(row)
    return row


def dated_cost(db, tenant, sku, version, cost, *, days=-1, state='confirmed'):
    day = business_day(now()) + timedelta(days=days)
    row = ProductCostVersion(tenant_id=tenant, sku_id=sku, version=version, effective_on=day,
        state=state, unit='ед.', unit_cost=Decimal(cost), source_ref='Фикстура MS7', lines=[], snapshot={},
        request_key=f'{sku}:{version}', request_hash='fixture', created_by='ms7')
    db.add(row)
    return row


def products(db, tenant):
    sku = db.get(SKU, 'sku')
    sku.category, sku.cost, sku.name = 'Еда', Decimal('40.00'), 'Мармелад с фактами'
    examples = (
        ('ms7-category', 'Мармелад по категории', 'Еда', '45.00'),
        ('ms7-marketplace', 'Чай по площадке', 'Чай', '44.00'),
        ('ms7-no-cost', 'Товар без себестоимости', 'Еда', '0'),
    )
    for identity, name, category, cost in examples:
        db.add(SKU(id=identity, tenant_id=tenant, code=identity, name=name, category=category,
                   stock=1, price=100, cost=Decimal(cost), status='active'))
    dated_cost(db, tenant, sku.id, 1, '43.21')
    dated_cost(db, tenant, sku.id, 2, '80.00', days=1)
    dated_cost(db, tenant, sku.id, 3, '90.00', days=-1, state='draft')


def zero_candidate(db, tenant):
    row = db.scalar(select(MarketplacePromoItem).where(MarketplacePromoItem.tenant_id == tenant,
        MarketplacePromoItem.promo_id == '621', MarketplacePromoItem.external_sku == '2001'))
    assert row and not row.in_action
    row.plan_price = Decimal('0.00')
    row.raw = {**row.raw, 'action_price': {'amount': '0.00', 'currency': 'RUB'},
               'max_action_price': {'amount': '100.25', 'currency': 'RUB'}}
    return row


def price_target(db, tenant, *, account='account', external='42'):
    policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == 'sku'))
    policy.min_margin_pct, policy.price_floor, policy.max_price_step_pct = 20, 75, 25
    price = db.scalar(select(MarketplaceFact).where(MarketplaceFact.tenant_id == tenant,
        MarketplaceFact.account_id == account, MarketplaceFact.kind == 'prices', MarketplaceFact.external_sku == external)
        .order_by(MarketplaceFact.updated_at.desc()).limit(1))
    price.amount, price.raw = 90, {'discount': 0, 'sizes': [{'price': 90}]}
    return policy
