"""Where Wildberries buyers are: sales by country, federal district and
region, and how much was shipped from the seller's own warehouse.

Only the WB sales report carries the buyer's region; Ozon accruals do not,
so the report says so instead of mixing in a partial Ozon picture.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from . import money_v2
from .marketplace_reports import today as moscow_today

UNKNOWN = 'Не указан'
SHORT = {'Центральный федеральный округ': 'Центральный', 'Северо-Западный федеральный округ': 'Северо-Западный',
         'Приволжский федеральный округ': 'Приволжский', 'Южный федеральный округ': 'Южный', 'Уральский федеральный округ': 'Уральский',
         'Сибирский федеральный округ': 'Сибирский', 'Дальневосточный федеральный округ': 'Дальневосточный',
         'Северо-Кавказский федеральный округ': 'Северо-Кавказский'}


def blank(): return {'units': 0, 'revenue': Decimal(0), 'returns': 0, 'previous_units': 0}


def report(db, user, days, sku_id=None, *, since=None, until=None):
    tenant = user['tenant_id']
    until = until or moscow_today()-timedelta(days=1)
    since = since or until-timedelta(days=days-1)
    prev_since, prev_until = money_v2.previous(since, until)
    accounts = [a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb'))]
    base = {'days': days, 'since': str(since), 'until': str(until), 'previous': {'since': str(prev_since), 'until': str(prev_until)}, 'product': None}
    sku = None
    if sku_id:
        from ..models import SKU
        sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == sku_id))
        if sku is None:
            from fastapi import HTTPException
            raise HTTPException(404, 'Товар не найден')
        base['product'] = {'id': sku.id, 'code': sku.code, 'name': sku.name}
    if not accounts: return {**base, 'connected': False}
    ids = [a.id for a in accounts]
    query = select(Fact.day, Fact.category, Fact.amount, Fact.quantity, Fact.raw).where(
        Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.account_id.in_(ids), Fact.day >= prev_since, Fact.day <= until)
    if sku is not None:
        externals = [o.external_sku for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id == sku.id, Offer.account_id.in_(ids)))]
        query = query.where(Fact.external_sku.in_(externals or ['']))
    countries, okrugs, regions, warehouses = defaultdict(blank), defaultdict(blank), defaultdict(blank), defaultdict(blank)
    region_okrug, ship = {}, {'seller': 0, 'wb': 0, 'other': 0}
    total = blank()
    for day, category, amount, quantity, raw in db.execute(query):
        raw = raw or {}
        country = raw.get('countryName') or UNKNOWN
        okrug = raw.get('oblastOkrugName') or UNKNOWN
        region = raw.get('regionName') or UNKNOWN
        warehouse = raw.get('warehouseName') or UNKNOWN
        units, value, is_return = abs(quantity or 0), abs(amount or Decimal(0)), category == 'return'
        buckets = (total, countries[country], okrugs[okrug] if country == 'Россия' else None, regions[region], warehouses[warehouse])
        if day < since:
            for b in buckets:
                if b is not None and not is_return: b['previous_units'] += units
            continue
        region_okrug.setdefault(region, okrug if country == 'Россия' else country)
        for b in buckets:
            if b is None: continue
            if is_return: b['returns'] += units; b['revenue'] -= value
            else: b['units'] += units; b['revenue'] += value
        if not is_return:
            kind = raw.get('warehouseType') or ''
            ship['seller' if kind == 'Склад продавца' else 'wb' if kind == 'Склад WB' else 'other'] += units

    def rows(source, extra=lambda name: {}):
        out = [{'name': name, **extra(name), 'units': b['units'], 'returns': b['returns'], 'revenue': str(b['revenue']), 'previous_units': b['previous_units'],
                'share': round(b['units']*100/total['units'], 1) if total['units'] else 0} for name, b in source.items() if b['units'] or b['previous_units']]
        return sorted(out, key=lambda r: (-r['units'], -r['previous_units'], r['name']))
    russia = countries.get('Россия', blank())['units']
    return {**base, 'connected': True, 'complete': all(money_v2.complete(db, tenant, a.id, 'sales', since, until) for a in accounts),
            'units': total['units'], 'returns': total['returns'], 'revenue': str(total['revenue']), 'previous_units': total['previous_units'],
            'abroad': total['units']-russia, 'shipped': ship,
            'countries': rows(countries), 'okrugs': rows(okrugs, lambda n: {'short': SHORT.get(n, n)}),
            'warehouses': [r for r in rows(warehouses) if r['name'] != UNKNOWN],
            'regions': rows(regions, lambda n: {'area': SHORT.get(region_okrug.get(n, ''), region_okrug.get(n, ''))})[:30],
            'region_count': sum(1 for b in regions.values() if b['units'])}
