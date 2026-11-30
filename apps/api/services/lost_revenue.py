"""Estimate sales forgone on observed out-of-stock offer days."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, inspect, select

from ..marketplace_analytics_models import MarketplaceStockDay as StockDay
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..marketplace_work_models import MarketplaceJob as Job, MarketplaceOffer as Offer
from ..models import SKU
from ..security import permissions
from . import attention_rules, calc_settings, marketplace_analytics_data, platform_core as core
from .marketplace_work import coverage

def default_period(db, user, provider='all'):
    days = calc_settings.get(db, user['tenant_id'], 'products.lost_days', provider)
    return core.period(f'{days}d', db, user)


def round_money(value):
    return value.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


@dataclass
class Estimate:
    offer: Offer
    provider: str
    stockouts: list
    in_stock: int
    units_sold: int | None
    sales: Decimal | None
    reason: str | None = None

    @property
    def units(self):
        if self.units_sold is not None:
            return round_money(Decimal(self.units_sold) * len(self.stockouts) / self.in_stock)
        return None

    @property
    def amount(self):
        if self.sales is not None:
            return round_money(self.sales * len(self.stockouts) / self.in_stock)
        return None

    def contributions(self, *, units=False):
        # Allocate the rounded cumulative difference to each day. Summing the
        # displayed cents gives exactly the same result as rounding the total.
        sales = Decimal(self.units_sold) if units else self.sales
        previous = Decimal(0)
        for index, row in enumerate(self.stockouts, 1):
            cumulative = round_money(sales * index / self.in_stock)
            yield row, cumulative - previous
            previous = cumulative


def linked_offers(db, tenant, ids, provider='all'):
    query = select(Offer, Account.provider).join(Account, (Account.id == Offer.account_id) &
        (Account.tenant_id == Offer.tenant_id)).where(Offer.tenant_id == tenant, Offer.sku_id.in_(ids))
    if provider != 'all':
        query = query.where(Account.provider == provider)
    return db.execute(query.order_by(Offer.id)).all()


def stock_history(db, tenant, offers, window):
    if not offers or (db.get_bind().dialect.name == 'sqlite' and
                      not inspect(db.connection()).has_table(StockDay.__tablename__)):
        return {}
    aliases = defaultdict(list)
    for offer, provider in offers:
        key = marketplace_analytics_data.external_key(provider, offer, offer.external_sku)
        aliases[offer.account_id, key].append(offer.id)
    by_offer = defaultdict(list)
    for row in db.scalars(select(StockDay).where(StockDay.tenant_id == tenant,
        marketplace_analytics_data.offer_pairs(StockDay.account_id, StockDay.offer_key, aliases),
        StockDay.day.between(window.since, window.until)).order_by(StockDay.day, StockDay.id)):
        matched = aliases[row.account_id, row.offer_key]
        if len(matched) == 1:
            by_offer[matched[0]].append(row)
    return by_offer


def covered_days(db, tenant, accounts, window, kinds):
    jobs = defaultdict(list)
    for row in db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(accounts),
        Job.kind.in_(kinds), Job.status == 'done', Job.since <= window.until, Job.until >= window.since)):
        jobs[row.account_id, row.kind].append(row)
    return {(account, kind): {day for offset in range((window.until-window.since).days+1)
                              if coverage(source, day := window.since+timedelta(days=offset), day)}
            for (account, kind), source in jobs.items()}


def estimates(db, user, ids, window, provider='all'):
    tenant = user['tenant_id']
    if not ids:
        return []
    offers = linked_offers(db, tenant, ids, provider)
    stock = stock_history(db, tenant, offers, window)
    facts = {}
    if stock:
        # Same gross sale facts as replenishment. Returns are a separate
        # measure there and do not represent repeatable in-stock sales.
        for account, sku, day, units, amount, rows, unit_rows, amount_rows in db.execute(
            select(Fact.account_id, Fact.external_sku, Fact.day, func.sum(Fact.quantity), func.sum(Fact.amount),
                   func.count(), func.count(Fact.quantity), func.count(Fact.amount)).where(
                Fact.tenant_id == tenant,
                marketplace_analytics_data.offer_pairs(Fact.account_id, Fact.external_sku,
                    ((offer.account_id, offer.external_sku) for offer, _ in offers if offer.id in stock)),
                Fact.kind == 'sales', Fact.category == 'sale',
                Fact.day.between(window.since, window.until)).group_by(Fact.account_id, Fact.external_sku, Fact.day)):
            facts[account, sku, day] = (units if rows == unit_rows else None, amount if rows == amount_rows else None)
    coverage_by_account = covered_days(db, tenant, {o.account_id for o, _ in offers}, window, ('sales',)) if stock else {}
    values = []
    for offer, provider in offers:
        min_days = calc_settings.get(db, tenant, 'products.lost_min_stock_days', provider)
        observed = stock.get(offer.id, [])
        in_stock = [row.day for row in observed if row.in_stock]
        missing = [row for row in observed if not row.in_stock]
        if len(in_stock) < min_days:
            values.append(Estimate(offer, provider, missing, len(in_stock), None, None, f'Мало данных: меньше {min_days} дней с остатком'))
            continue
        known = coverage_by_account.get((offer.account_id, 'sales'), set())
        evidence = [facts.get((offer.account_id, offer.external_sku, day), (0, Decimal(0)) if day in known else (None, None))
                    for day in in_stock]
        units = sum(n for n, _ in evidence) if all(n is not None for n, _ in evidence) else None
        amount = sum((money for _, money in evidence), Decimal(0)) if all(money is not None for _, money in evidence) else None
        reason = None if units is not None and amount is not None else 'Нет полных фактов продаж за дни с остатком'
        values.append(Estimate(offer, provider, missing, len(in_stock), units, amount, reason))
    return values


def summarize(user, values, settings):
    visible = 'finance.read' in permissions(user)
    amounts = [estimate.amount for estimate in values if estimate.amount is not None] if visible else []
    units = [estimate.units for estimate in values if estimate.units is not None]
    amount = sum(amounts, Decimal(0)) if amounts else None
    reason = next((entry.reason for entry in values if entry.reason), 'Нет связанных офферов' if not values else None)
    return {'amount': core.redact(user, core.measure(amount, reason=reason or core.MISSING)),
            'units': core.measure(sum(units) if units else None, reason=reason or core.MISSING),
            'attention': attention_rules.evaluate(settings, 'lost_revenue', amount),
            'excluded_offers': sum((entry.amount if visible else entry.units) is None for entry in values)}


def by_product(db, user, ids, window, provider='all'):
    settings = attention_rules.read(db, user)
    grouped = defaultdict(list)
    values = estimates(db, user, ids, window, provider)
    for estimate in values:
        grouped[estimate.offer.sku_id].append(estimate)
    items = {identity: summarize(user, grouped[identity], settings) for identity in ids}
    return items, summarize(user, values, settings)


def home(db, user):
    if not {'catalog.read', 'finance.read'} <= permissions(user):
        return None
    from .platform_products import catalog
    skus = catalog(db, user)
    window = default_period(db, user)
    items, total = by_product(db, user, [sku.id for sku in skus], window)
    top = [dict(id=sku.id, code=sku.code, name=sku.name, **items[sku.id]) for sku in skus
           if Decimal(items[sku.id]['amount']['value'] or 0) > 0]
    top.sort(key=lambda row: (-Decimal(row['amount']['value']), row['id']))
    return {'period': window, 'total': total, 'items': top[:5]}
