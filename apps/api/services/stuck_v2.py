"""Stock on Ozon warehouses that cannot be sold as it is.

Ozon splits each warehouse's stock into kinds: available, expiring, waiting
for the seller to take it back, defective, not available for sale, waiting
for documents, surplus and other. Only the problem kinds are listed here, by
product and warehouse, with what to do. Value is at the product's average
Ozon sale price over the last 90 days (net of returns), shown only to those
who see sales reports; without sales there is no price and no value.
WB reports no such split, so this is Ozon only. Read-only.
"""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from ..security import permissions
from . import money_v2
from .marketplace_reports import today as moscow_today
from .offer_units import confirmed_factor, add_known, quality

# Kind, Ozon stock categories, name, what to do. Most urgent first.
KINDS = (
    ('expiring', ('expiring_stock_count',), 'Истекает срок годности',
     'Продать быстрее — скидка или акция — или вывезти, пока срок не вышел.'),
    ('return', ('return_to_seller_stock_count',), 'Ждёт вывоза',
     'Ozon готов вернуть товар вам. Оформите вывоз в кабинете Ozon: пока товар лежит, его нельзя продать.'),
    ('blocked', ('stock_not_being_sold',), 'Недоступно к продаже',
     'Товар на складе, но Ozon его не продаёт. Причину видно в кабинете Ozon, в разделе остатков.'),
    ('defect', ('stock_defect_stock_count', 'transit_defect_stock_count'), 'Брак',
     'Повреждён на складе или в пути. Решите в кабинете Ozon: вывезти или утилизировать.'),
    ('docs', ('waiting_docs_stock_count',), 'Ждёт документов',
     'Ozon не продаёт товар без документов — загрузите их в карточку на Ozon.'),
    ('excess', ('excess_stock_count',), 'Излишки',
     'Ozon считает запас лишним. Не довозите, пока он не продастся.'),
    ('other', ('other_stock_count',), 'Другой запас',
     'Ozon не уточняет причину — посмотрите товар в кабинете Ozon.'),
)
CATEGORY = {c: kind for kind, cats, *_ in KINDS for c in cats}
ORDER = {kind: i for i, (kind, *_) in enumerate(KINDS)}


def main_kind(kinds):
    """The kind with the most units decides what to do; ties go to the more urgent."""
    return min(kinds, key=lambda k: (-kinds[k], ORDER[k]))


def prices(db, user):
    """Average Ozon sale price per product over the last 90 days, net of returns."""
    from .turnover_v2 import prices as product_prices
    return {sku: value for (sku, provider), value in product_prices(db, user, calc_settings.get(db, user['tenant_id'], 'stock.stuck_price_days', 'ozon')).items() if provider == 'ozon'}


def report(db, user):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'ozon'))}
    offers, skus, photos = money_v2.catalog(db, tenant)
    streams = [s for s in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.kind == 'stocks')) if s.account_id in accounts]
    updated = max((s.last_success_at for s in streams if s.last_success_at), default=None)
    rows = db.execute(select(Fact.account_id, Fact.external_sku, Fact.warehouse, Fact.category, Fact.quantity, Fact.raw).where(
        Fact.tenant_id == tenant, Fact.kind == 'stocks', Fact.account_id.in_(list(accounts) or ['']),
        Fact.category.in_(list(CATEGORY) + ['available_stock_count']))).all()
    products, unlinked, available = {}, 0, {}
    for account_id, external, warehouse, category, quantity, raw in rows:
        offer = offers.get((account_id, external))
        factor = confirmed_factor(offer)
        units = (quantity or 0)*factor if factor is not None else None
        if (quantity or 0) <= 0: continue
        if not offer or offer.sku_id not in skus:
            if category != 'available_stock_count': unlinked += quantity or 0
            continue
        sku = offer.sku_id
        if category == 'available_stock_count':
            available[sku] = add_known(available.get(sku, 0), units)
            continue
        kind = CATEGORY[category]
        s = skus[sku]
        item = products.setdefault(sku, {'id': sku, 'code': s.code, 'name': s.name, 'photo_url': photos.get(sku),
                                          'units': 0, 'kinds': {}, 'warehouses': {}, 'markable': False, 'unit_factor_confirmed': True, 'offers': []})
        item['unit_factor_confirmed'] &= factor is not None
        item['offers'].append({'account_id': account_id, 'external_sku': external, 'kind': kind, 'warehouse': warehouse, 'offer_units': quantity, 'unit_factor': factor})
        item['units'] = add_known(item['units'], units)
        item['kinds'][kind] = add_known(item['kinds'].get(kind, 0), units)
        name = (raw or {}).get('warehouse_name') or warehouse or 'Склад Ozon'
        w = item['warehouses'].setdefault((name, kind), {'name': name, 'kind': kind, 'units': 0})
        w['units'] = add_known(w['units'], units)
        item['markable'] |= 'MARKABLE' in ((raw or {}).get('item_tags') or [])
    price = prices(db, user) if 'marketplace_reports.read' in permissions(user) else None
    items, totals = [], {kind: {'kind': kind, 'name': name, 'advice': advice, 'units': 0, 'products': 0, 'value': Decimal(0)}
                         for kind, _, name, advice in KINDS}
    for sku, item in products.items():
        unit = price.get(sku) if price is not None else None
        value = (unit*item['units']).quantize(Decimal('1')) if unit is not None and item['units'] is not None else None
        for kind, units in item['kinds'].items():
            t = totals[kind]; t['units'] = add_known(t['units'], units); t['products'] += 1
            t['value'] = add_known(t['value'], unit*units if unit is not None and units is not None else None)
        main = min(item['kinds'], key=lambda k: ORDER[k]) if item['units'] is None else main_kind(item['kinds'])
        items.append({**item, **quality(sku, item['unit_factor_confirmed']), 'quantity_complete': item['unit_factor_confirmed'], 'kind': main, 'available': available.get(sku, 0),
                      'price': str(unit.quantize(Decimal('1'))) if unit is not None else None, 'value': str(value) if value is not None else None,
                      'warehouses': sorted(item['warehouses'].values(), key=lambda w: (ORDER[w['kind']], -(w['units'] or 0), w['name']))})
    items.sort(key=lambda i: (ORDER[i['kind']], -(i['units'] or 0), i['name']))
    for t in totals.values(): t['value'] = str(t['value'].quantize(Decimal('1'))) if price is not None and t['value'] is not None else None
    return {'connected': bool(accounts), 'loaded': bool(rows) or any(s.last_success_at for s in streams), 'updated_at': updated,
            'value_known': price is not None, 'price_days': calc_settings.get(db, user['tenant_id'], 'stock.stuck_price_days', 'ozon'),
            'units': None if any(i['units'] is None for i in items) else sum(i['units'] for i in items), 'unlinked_units': unlinked,
            'kinds': [t for t in totals.values() if t['products']], 'items': items}
