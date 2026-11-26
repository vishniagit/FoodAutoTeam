"""How each product sells on WB against Ozon, and why one lags.

Units over the last 4 full weeks (Monday to Sunday) on each marketplace,
from the sales themselves, as on the price page. A product sells on both
when each side has a card linked to it; the lagging side is the one with
fewer units. What to check there, first match:
- no card — it sells on one marketplace and has no card on the other;
- no stock — the card is there, but its marketplace warehouses are empty
  (stock now, from stock_v2) and it does not sell from the seller's own
  warehouse either;
- weaker — it sells there half as much or less (the leader has 2 times
  the units or more); the buyer price on both sides shows whether the
  lagging side is dearer for buyers.
Only from 8 units on the leading side: a few units either way read as huge
gaps. The gap in units is the leader's units less the lagging side's; in
money, at the lagging side's own seller price (the leader's when it has no
sales). A hint, not a promise: the audiences of the marketplaces differ,
and ads, promotions and ratings move sales too. Read-only.
"""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account
from . import stock_v2
from .money_v2 import catalog
from .price_effect_v2 import weekly
from .marketplace_reports import today as moscow_today

NAMES = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
STATUS = {'no_card': 'Нет карточки', 'no_stock': 'Нет запаса', 'weaker': 'Продаётся хуже', 'even': 'Ровно', 'few': 'Мало продаж'}
ORDER = list(STATUS)
ZERO = Decimal(0)


def unit_price(total, units):
    return (total/units).quantize(Decimal('1')) if units else None


def report(db, user):
    week_count = calc_settings.get(db, user['tenant_id'], 'channels.weeks')
    min_units = calc_settings.get(db, user['tenant_id'], 'channels.min_units')
    ratio = calc_settings.get(db, user['tenant_id'], 'channels.ratio')
    tenant = user['tenant_id']
    until = moscow_today()-timedelta(days=1)
    last = until-timedelta(days=(until.weekday()+1) % 7)
    weeks, start = weekly(db, tenant, last, week_count)
    offers, skus, photos = catalog(db, tenant)
    accounts = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    providers = sorted(set(accounts.values()), key=lambda p: list(NAMES).index(p) if p in NAMES else 9)
    from .sales_coverage import SalesCoverage
    coverage = SalesCoverage(db, tenant, start, last)
    # A pending Market realization report must not become a zero-sales loser
    # in a comparison against already loaded WB/Ozon history.
    unavailable = ['ym'] if 'ym' in providers and not coverage.complete('ym', start, last) else []
    providers = [provider for provider in providers if provider not in unavailable]
    cards = {}
    for (account_id, _), o in offers.items():
        if o.sku_id in skus and account_id in accounts: cards.setdefault(o.sku_id, set()).add(accounts[account_id])
    stock = {(p['id'], p['provider']): p for p in stock_v2.overview(db, user)['products']}
    items, totals = [], {k: 0 for k in STATUS}
    for sku_id in sorted({s for s, _ in weeks} | set(cards)):
        s, channels = skus[sku_id], []
        for provider in providers:
            rows = weeks.get((sku_id, provider)) or []
            units = sum(r[0] for r in rows)
            seller, buyer = sum((r[1] for r in rows), ZERO), sum((r[2] for r in rows), ZERO)
            st = stock.get((sku_id, provider))
            channels.append({'provider': provider, 'name': NAMES.get(provider, provider), 'card': provider in cards.get(sku_id, ()),
                             'units': units, 'revenue': str(seller.quantize(Decimal('1'))), 'price': unit_price(seller, units),
                             'buyer_price': unit_price(buyer, units), 'stock': st['available'] if st else None,
                             'out': st is None or st['status'] in ('out', 'idle')})
        if len(channels) < 2 or not any(c['units'] for c in channels): continue
        ranked = sorted(channels, key=lambda c: (-c['units'], providers.index(c['provider'])))
        lead, lag = ranked[0], ranked[-1]
        if lead['units'] < min_units: key = 'few'
        elif not lag['card']: key = 'no_card'
        elif lag['out'] and lag['units']*ratio <= lead['units']: key = 'no_stock'
        elif lag['units']*ratio <= lead['units']: key = 'weaker'
        else: key = 'even'
        gap = lead['units']-lag['units'] if key in ('no_card', 'no_stock', 'weaker') else 0
        price = lag['price'] or lead['price'] or ZERO
        dearer = None
        if lead['buyer_price'] and lag['buyer_price']:
            dearer = round((lag['buyer_price']-lead['buyer_price'])*100/lead['buyer_price'])
        totals[key] += 1
        for c in channels:
            for f in ('price', 'buyer_price'): c[f] = str(c[f]) if c[f] is not None else None
        items.append({'id': sku_id, 'code': s.code, 'name': s.name, 'photo_url': photos.get(sku_id), 'status': key,
                      'lead': lead['provider'], 'lag': lag['provider'], 'ratio': round(lead['units']/lag['units'], 1) if lag['units'] else None,
                      'gap_units': gap, 'gap_revenue': str((price*gap).quantize(Decimal('1'))),
                      'dearer': dearer if dearer is not None and dearer >= calc_settings.get(db, tenant, 'channels.dearer', lag['provider']) and key == 'weaker' else None, 'channels': channels})
    items.sort(key=lambda i: (ORDER.index(i['status']), -Decimal(i['gap_revenue']), i['name']))
    return {'connected': len(providers) > 1, 'since': str(start), 'until': str(last), 'weeks': week_count, 'min_units': min_units, 'ratio': ratio, 'dearer': calc_settings.get(db, tenant, 'channels.dearer'),
            'providers': [{'key': p, 'name': NAMES.get(p, p)} for p in providers],
            'unavailable_providers': [{'key': p, 'name': NAMES[p], 'limitation': 'Реализация не покрывает весь период сравнения.'} for p in unavailable],
            'statuses': [{'key': k, 'name': v, 'count': totals[k]} for k, v in STATUS.items()],
            'gap_revenue': str(sum((Decimal(i['gap_revenue']) for i in items), ZERO)), 'items': items}
