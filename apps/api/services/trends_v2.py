"""Which products are growing, falling, new or no longer selling.

Units by full weeks (Monday to Sunday) over the last 8 weeks, from sales on
both marketplaces, as on the price page. The last 4 weeks are set against
the 4 before: growing — 30 % more or better, falling — 30 % less or worse,
counted only from 20 units over the 8 weeks (a few units either way read as
huge swings). New — no sales in the first 4 weeks and at least 8 in the
last 4. Stopped — at least 8 units in the first 4 weeks and none in the last
two. Stock on the marketplace warehouses now (from stock_v2) is the first
thing to check: a product that ran out there stops selling from them. For a
growing product it says how long that stock lasts at the pace of the last
two weeks, counting only sales from the marketplace warehouses. A hint, not
a verdict: promotions, ads and season move sales too. Read-only.
"""
from datetime import timedelta
from decimal import Decimal
from . import stock_v2
from .money_v2 import catalog
from .price_effect_v2 import weekly
from .marketplace_reports import today as moscow_today

WEEKS = 8
HALF = 4
STEP = 30
MIN_UNITS = 20
MIN_NEW = 8
SHORT_DAYS = 21
STATUS = {'stopped': 'Перестал продаваться', 'down': 'Падает', 'up': 'Растёт', 'new': 'Новый', 'steady': 'Ровно', 'few': 'Мало продаж'}
ORDER = list(STATUS)
ZERO = Decimal(0)
NAMES = {'wb': 'WB', 'ozon': 'Ozon'}


def status(units):
    """The trend of weekly units, oldest first."""
    before, after = sum(units[:HALF]), sum(units[HALF:])
    if before >= MIN_NEW and not sum(units[-2:]): return 'stopped'
    if not before: return 'new' if after >= MIN_NEW else 'few'
    if before+after < MIN_UNITS: return 'few'
    change = (after-before)*100/before
    return 'up' if change >= STEP else 'down' if change <= -STEP else 'steady'


def change(before, after):
    return round((after-before)*100/before) if before else None


def report(db, user):
    tenant = user['tenant_id']
    until = moscow_today()-timedelta(days=1)
    last = until-timedelta(days=(until.weekday()+1) % 7)
    weeks, start = weekly(db, tenant, last, WEEKS)
    _, skus, photos = catalog(db, tenant)
    stock = {(p['id'], p['provider']): p for p in stock_v2.overview(db, user)['products']}
    products = {}
    for (sku_id, provider), rows in weeks.items():
        p = products.setdefault(sku_id, {'units': [0]*WEEKS, 'revenue': [ZERO]*WEEKS, 'channels': {}})
        units = [r[0] for r in rows]
        for i, r in enumerate(rows): p['units'][i] += r[0]; p['revenue'][i] += r[1]
        p['channels'][provider] = units
    items, totals = [], {k: 0 for k in STATUS}
    for sku_id, p in products.items():
        s, units = skus[sku_id], p['units']
        key = status(units)
        before, after = sum(units[:HALF]), sum(units[HALF:])
        channels = []
        for provider, u in sorted(p['channels'].items()):
            st = stock.get((sku_id, provider))
            ch = {'provider': provider, 'name': NAMES.get(provider, provider), 'before': sum(u[:HALF]), 'after': sum(u[HALF:]),
                  'change': change(sum(u[:HALF]), sum(u[HALF:])), 'status': status(u), 'stock': st['available'] if st else None, 'days': None}
            if st and st['available'] and Decimal(st['daily']) > 0:
                # The pace of the last two weeks, only the part sold from the marketplace warehouses.
                share = max(ZERO, 1-Decimal(st['daily_own'])/Decimal(st['daily']))
                daily = Decimal(sum(u[-2:]))/14*share
                ch['days'] = int(st['available']/daily) if daily > 0 else None
            ch['out'] = st is not None and st['status'] in ('out', 'idle')
            channels.append(ch)
        short = key == 'up' and any(c['days'] is not None and c['days'] < SHORT_DAYS for c in channels)
        out = key in ('down', 'stopped') and any(c['out'] and c['before'] > c['after'] for c in channels)
        totals[key] += 1
        items.append({'id': sku_id, 'code': s.code, 'name': s.name, 'photo_url': photos.get(sku_id), 'status': key, 'units': units,
                      'before': before, 'after': after, 'change': change(before, after),
                      'revenue_before': str(sum(p['revenue'][:HALF], ZERO).quantize(Decimal('1'))),
                      'revenue_after': str(sum(p['revenue'][HALF:], ZERO).quantize(Decimal('1'))),
                      'channels': channels, 'short': short, 'out_of_stock': out})
    items.sort(key=lambda i: (ORDER.index(i['status']), -abs(i['after']-i['before']), i['name']))
    return {'since': str(start), 'until': str(last), 'weeks': [str(start+timedelta(days=7*i)) for i in range(WEEKS)], 'half': HALF,
            'step': STEP, 'min_units': MIN_UNITS, 'short_days': SHORT_DAYS, 'statuses': [{'key': k, 'name': v, 'count': totals[k]} for k, v in STATUS.items()],
            'short': sum(1 for i in items if i['short']), 'items': items}
