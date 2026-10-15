"""How fast marketplace stock turns and how much money sits in it.

Stock and the sales rate come from stock_v2: stock in marketplace warehouses
and sales from those warehouses over the last 28 days (sales from the
seller's own warehouse do not use that stock). Days of cover put each
product on each marketplace in a band: fast (up to 30 days), normal (up to
60), slow (up to 120) and stuck (more, or no sales from the marketplace's
warehouses at all). Money is stock at the product's average sale price on
that marketplace over the last 28 days, net of returns — what the stock
would bring, not what it cost; shown only to those who see sales reports.
Read-only.
"""
from datetime import timedelta
from decimal import Decimal
from ..security import permissions
from . import money_v2, stock_v2
from .marketplace_reports import today as moscow_today

BANDS = (('fast', 30, 'До 30 дней'), ('normal', 60, '31–60 дней'), ('slow', 120, '61–120 дней'), ('stuck', None, 'Больше 120 дней или не продаётся'))
NAMES = {key: name for key, _, name in BANDS}
PRICE_DAYS = 28


def band(days):
    """The band for days of cover; None (no sales from the marketplace's warehouses) is stuck."""
    if days is None: return 'stuck'
    return next((key for key, limit, _ in BANDS if limit is not None and days <= limit), 'stuck')


def prices(db, user):
    """{(sku_id, provider): average sale price per product unit over the last 28 days, net of returns}.
    Sales count marketplace offer units, stock counts product units (a set of two is two)."""
    until = moscow_today()-timedelta(days=1)
    accounts = money_v2.accounts_of(db, user['tenant_id'])
    offers, _, _ = money_v2.catalog(db, user['tenant_id'])
    factor = {}
    for (account_id, _), o in offers.items():
        if o.sku_id and account_id in accounts: factor.setdefault((o.sku_id, accounts[account_id].provider), o.unit_factor or 1)
    out = {}
    for p in money_v2.sales(db, user, until-timedelta(days=PRICE_DAYS-1), until)['products']:
        if not p['id']: continue
        for provider, c in p['channels'].items():
            if c['units'] > 0 and Decimal(c['revenue']) > 0:
                out[(p['id'], provider)] = Decimal(c['revenue'])/c['units']/factor.get((p['id'], provider), 1)
    return out


def report(db, user):
    stock = stock_v2.overview(db, user)
    money = 'marketplace_reports.read' in permissions(user)
    price = prices(db, user) if money else {}
    items, totals = [], {(key, p): {'units': 0, 'value': Decimal(0), 'products': 0} for key, _, _ in BANDS for p in ('wb', 'ozon')}
    for s in stock['products']:
        if not s['available']: continue
        days = int(s['days']) if s['days'] is not None else None
        key = band(days)
        unit = price.get((s['id'], s['provider']))
        value = unit*s['available'] if unit is not None else None
        t = totals.setdefault((key, s['provider']), {'units': 0, 'value': Decimal(0), 'products': 0})
        t['units'] += s['available']; t['products'] += 1
        if value is not None: t['value'] += value
        items.append({'id': s['id'], 'code': s['code'], 'name': s['name'], 'photo_url': s['photo_url'], 'provider': s['provider'],
                      'available': s['available'], 'daily': s['daily'], 'daily_own': s['daily_own'], 'days': days, 'band': key,
                      'price': str(unit.quantize(Decimal('1'))) if unit is not None else None,
                      'value': str(value.quantize(Decimal('1'))) if value is not None else None})
    order = {key: i for i, (key, _, _) in enumerate(BANDS)}
    items.sort(key=lambda i: (-order[i['band']], -(Decimal(i['value']) if i['value'] else Decimal(i['available'])), i['name']))
    bands = []
    for key, _, name in BANDS:
        rows = {p: totals[(key, p)] for p in ('wb', 'ozon')}
        bands.append({'band': key, 'name': name, 'units': sum(r['units'] for r in rows.values()), 'products': sum(r['products'] for r in rows.values()),
                      'value': str(sum((r['value'] for r in rows.values()), Decimal(0)).quantize(Decimal('1'))) if money else None,
                      'channels': {p: {'units': r['units'], 'products': r['products'], 'value': str(r['value'].quantize(Decimal('1'))) if money else None} for p, r in rows.items()}})
    total = sum((Decimal(b['value']) for b in bands), Decimal(0)) if money else None
    return {'sources': stock['sources'], 'missing': stock['missing'], 'price_days': PRICE_DAYS, 'value_known': money,
            'units': sum(b['units'] for b in bands), 'value': str(total) if total is not None else None, 'bands': bands, 'items': items}
