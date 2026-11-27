"""WB daily product history. Only complete, validated jobs publish facts."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select

from ..connectors.http import ResponseError
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from . import platform_core as core, sales_settlement
from .yandex_market import integer, money


COUNTS = {'openCount': 'funnel_opens', 'cartCount': 'funnel_cart', 'orderCount': 'funnel_orders',
          'buyoutCount': 'funnel_buyouts', 'addToWishlistCount': 'funnel_wishlist'}
PERCENTAGES = {'addToCartConversion': 'funnel_to_cart', 'cartToOrderConversion': 'funnel_to_order',
               'buyoutPercent': 'funnel_buyout_rate'}


def prepare(db, job, today):
    active = select(Fact.external_sku).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
        Fact.quantity > 0, or_((Fact.kind == 'stocks') & (Fact.category == 'quantity'),
        (Fact.kind == 'orders') & (Fact.category == 'ordered') & (Fact.day >= today-timedelta(days=29)) & (Fact.day <= today)))
    skus = db.scalars(select(Offer.external_sku).where(Offer.tenant_id == job.tenant_id,
        Offer.account_id == job.account_id, Offer.external_sku.in_(active)))
    return {'ids': sorted({int(sku) for sku in skus if sku.isascii() and sku.isdecimal() and int(sku) > 0}), 'offset': 0}


def capture(db, job, rows):
    from .marketplace_work import save_fact
    seen = {}
    for row in rows:
        product, history = row.get('product'), row.get('history')
        if not isinstance(product, dict) or not isinstance(history, list):
            raise ResponseError('invalid_funnel_day_row')
        nm = str(integer(product.get('nmId')))
        for metrics in history:
            if not isinstance(metrics, dict):
                raise ResponseError('invalid_funnel_day_row')
            try:
                day = date.fromisoformat(metrics['date'])
            except (KeyError, TypeError, ValueError):
                raise ResponseError('invalid_funnel_day_date') from None
            if not job.since <= day <= job.until:
                raise ResponseError('invalid_funnel_day_date')
            orders = integer(metrics.get('orderCount'), zero=True)
            amount = money(metrics.get('orderSum'))
            for key in COUNTS:
                if metrics.get(key) is not None:
                    integer(metrics[key], zero=True)
            if metrics.get('buyoutSum') is not None:
                money(metrics['buyoutSum'])
            for key in PERCENTAGES:
                value = metrics.get(key)
                if value is not None:
                    try:
                        if not Decimal(str(value)).is_finite():
                            raise InvalidOperation
                    except InvalidOperation:
                        raise ResponseError('invalid_funnel_day_conversion') from None
            key = f'{nm}:{day}'
            if key in seen and seen[key] != metrics:
                raise ResponseError('conflicting_funnel_day_rows')
            if key not in seen:
                save_fact(db, job, key, nm, day, 'day', amount, orders, metrics, kind='funnel_day')
                seen[key] = metrics
    job.result = {'days': len(seen), 'products': len({key.split(':', 1)[0] for key in seen})}


def metrics(rows):
    """Sum observed counters and compute conversion from the underlying counts."""
    values = {key: sum(r.raw[key] for r in rows) if rows and all(r.raw.get(key) is not None for r in rows) else None
              for key in COUNTS}
    for key, numerator, denominator in [('addToCartConversion', 'cartCount', 'openCount'),
            ('cartToOrderConversion', 'orderCount', 'cartCount'), ('buyoutPercent', 'buyoutCount', 'orderCount')]:
        value, base = values[numerator], values[denominator]
        observed = rows[0].raw.get(key) if len(rows) == 1 else None
        values[key] = Decimal(str(observed)) if observed is not None else (
            (Decimal(value)*100/base).quantize(Decimal('.01')) if value is not None and base else None)
    return values


def report(db, tenant, window=None):
    query = select(Fact).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id)).where(
        Fact.tenant_id == tenant, Account.provider == 'wb', Fact.kind == 'funnel_day')
    if window:
        query = query.where(Fact.day.between(window.since, window.until))
    else:
        last = db.scalar(query.with_only_columns(Fact.day).order_by(Fact.day.desc()).limit(1))
        if last:
            query = query.where(Fact.day >= last-timedelta(days=6))
    days = defaultdict(list)
    for fact in db.scalars(query.order_by(Fact.day)):
        days[fact.day].append(fact)
    cutoff = sales_settlement.cutoffs(db, tenant)['wb']
    daily = [{'day': day, 'provisional': day > cutoff,
              'metrics': {key: core.measure(value) for key, value in metrics(rows).items()}}
             for day, rows in days.items()]
    return {'provider': 'wb', 'current': {}, 'previous': {}, 'items': [], 'daily': daily,
            'period': window or (dict(since=min(days), until=max(days)) if days else None),
            'reason': None if daily else 'Нет данных дневной воронки WB за выбранный период. Проверьте поток в Настройках.'}
