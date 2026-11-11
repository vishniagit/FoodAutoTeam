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
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceFact as Fact
from ..security import permissions
from .offer_units import confirmed_factor, add_known
from . import money_v2, stock_v2
from .marketplace_reports import today as moscow_today

BANDS = (('unknown', None, 'Нужна проверка комплектации'), ('fast', 30, 'До 30 дней'), ('normal', 60, '31–60 дней'), ('slow', 120, '61–120 дней'), ('stuck', None, 'Больше 120 дней или не продаётся'))
NAMES = {key: name for key, _, name in BANDS}
PRICE_DAYS = 28


def band(days):
    """The band for days of cover; None (no sales from the marketplace's warehouses) is stuck."""
    if days is None: return 'stuck'
    return next((key for key, limit, _ in BANDS if limit is not None and days <= limit), 'stuck')


def prices(db, user, days=PRICE_DAYS):
    """Net revenue / net internal units, converted separately for every offer."""
    until = moscow_today()-timedelta(days=1)
    accounts = money_v2.accounts_of(db, user['tenant_id'])
    offers, _, _ = money_v2.catalog(db, user['tenant_id'])
    totals = {}
    for account_id, external, category, amount, quantity in db.execute(select(
            Fact.account_id, Fact.external_sku, Fact.category, Fact.amount, Fact.quantity).where(
            Fact.tenant_id == user['tenant_id'], Fact.kind == 'sales', Fact.day >= until-timedelta(days=days-1),
            Fact.day <= until, Fact.category.in_(('sale', 'return')))):
        account, offer = accounts.get(account_id), offers.get((account_id, external))
        if not account or not offer or not offer.sku_id: continue
        value = totals.setdefault((offer.sku_id, account.provider), {'revenue': Decimal(0), 'units': 0, 'complete': True})
        factor = confirmed_factor(offer)
        if factor is None:
            value['complete'] = False
            continue
        sign = -1 if category == 'return' else 1
        value['units'] += sign*abs(quantity or 0)*factor
        value['revenue'] += sign*abs(amount or Decimal(0))
    return {key: v['revenue']/v['units'] for key, v in totals.items()
            if v['complete'] and v['units'] > 0 and v['revenue'] > 0}


def report(db, user):
    stock = stock_v2.overview(db, user)
    money = 'marketplace_reports.read' in permissions(user)
    price = prices(db, user) if money else {}
    providers = sorted({'wb', 'ozon'} | {p['provider'] for p in stock['products']})
    items, totals = [], {(key, p): {'units': 0, 'value': Decimal(0), 'products': 0} for key, _, _ in BANDS for p in providers}
    for s in stock['products']:
        if s['available'] == 0: continue
        days = int(s['days']) if s['days'] is not None else None
        complete = s.get('quantity_complete', True)
        key = band(days) if complete else 'unknown'
        unit = price.get((s['id'], s['provider']))
        value = unit*s['available'] if complete and unit is not None and s['available'] is not None else None
        t = totals[key, s['provider']]
        t['units'] = add_known(t['units'], s['available']); t['products'] += 1
        t['value'] = add_known(t['value'], value)
        items.append({'id': s['id'], 'code': s['code'], 'name': s['name'], 'photo_url': s['photo_url'], 'provider': s['provider'],
                      'available': s['available'], 'daily': s['daily'], 'daily_own': s['daily_own'], 'days': days, 'band': key,
                      'quality': s.get('quality', 'confirmed'), 'quantity_complete': complete,
                      'next_action': s.get('next_action'), 'offers': s.get('offers', []),
                      'price': str(unit.quantize(Decimal('1'))) if unit is not None else None,
                      'value': str(value.quantize(Decimal('1'))) if value is not None else None})
    order = {key: i for i, (key, _, _) in enumerate(BANDS)}
    items.sort(key=lambda i: (0 if i['band'] == 'unknown' else 1, -order[i['band']],
                              -(Decimal(i['value']) if i['value'] is not None else Decimal(i['available'] or 0)), i['name']))
    bands = []
    for key, _, name in BANDS:
        rows = {p: totals[key, p] for p in providers}
        units = None if any(r['units'] is None for r in rows.values()) else sum(r['units'] for r in rows.values())
        value = None if not money or any(r['value'] is None for r in rows.values()) else sum((r['value'] for r in rows.values()), Decimal(0))
        bands.append({'band': key, 'name': name, 'units': units, 'products': sum(r['products'] for r in rows.values()),
                      'value': str(value.quantize(Decimal('1'))) if value is not None else None,
                      'channels': {p: {'units': r['units'], 'products': r['products'],
                                       'value': str(r['value'].quantize(Decimal('1'))) if money and r['value'] is not None else None} for p, r in rows.items()}})
    total = None if not money or any(b['value'] is None for b in bands) else sum((Decimal(b['value']) for b in bands), Decimal(0))
    units = None if any(b['units'] is None for b in bands) else sum(b['units'] for b in bands)
    known_value = sum((Decimal(i['value']) for i in items if i['value'] is not None), Decimal(0))
    return {'sources': stock['sources'], 'missing': stock['missing'], 'price_days': PRICE_DAYS,
            'value_known': total is not None, 'can_value': money, 'quantity_complete': units is not None,
            'units': units, 'known_value': str(known_value.quantize(Decimal('1'))) if money else None,
            'value': str(total) if total is not None else None, 'bands': bands, 'items': items}
