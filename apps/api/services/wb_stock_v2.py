"""Stock in WB warehouses against where WB sales actually ship from.

WB reports its warehouse stock as one total per card (the basic token gives
no split by warehouse) with its own assessment of it: balanced, deficient,
non-liquid or too little data. Sales of the last 28 complete days are split
by warehouse type: from WB warehouses or from the seller's own (FBS). A card
with stock in WB warehouses that barely sells from them while it sells from
the seller's warehouse is «stuck»: the stock is there but buyers are served
from elsewhere — why is visible only in the WB account (the warehouse it is
in, whether it is on sale). A card that sells from the seller's warehouse
with little stock in WB warehouses can be shipped there: the quantity covers
the chosen days of all its WB sales, less the stock already there and what
is on its way back from buyers. Value is at the card's average WB sale price
over the last 28 days, shown only to those who see sales reports. Read-only.
"""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select
from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from .marketplace_reports import today as moscow_today
from .offer_units import confirmed_factor, quality
from .money_v2 import catalog
from . import funnel_v2
from ..security import permissions

DAYS = (14, 28, 42)
OWN = 'Склад продавца'
AVAILABILITY = {'balanced': 'в норме', 'deficient': 'дефицит', 'nonLiquid': 'неликвид', 'invalidData': 'мало данных'}


def report(db, user, days=None):
    tenant = user['tenant_id']
    window = calc_settings.get(db, tenant, 'stock.wb_window', 'wb')
    stuck_days = calc_settings.get(db, tenant, 'stock.wb_stuck_days', 'wb')
    stuck_min = calc_settings.get(db, tenant, 'stock.wb_stuck_min', 'wb')
    minimum = calc_settings.get(db, tenant, 'stock.wb_ship_min', 'wb')
    default_days = calc_settings.get(db, tenant, 'stock.wb_ship_days', 'wb')
    days = default_days if days is None else days
    choices = sorted({*DAYS, default_days})
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb'))}
    offers, skus, photos = catalog(db, tenant)
    streams = [s for s in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.kind == 'stocks')) if s.account_id in accounts]
    end = moscow_today()-timedelta(days=1)
    cards = {}
    blank = lambda: {'stock': 0, 'returning': 0, 'to_buyers': 0, 'availability': None, 'wb': 0, 'own': 0, 'revenue': Decimal(0), 'units': 0}
    for account_id, external, category, quantity, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.category, Fact.quantity, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'stocks', Fact.account_id.in_(list(accounts) or ['']),
            Fact.category.in_(('quantity', 'inWayFromClient', 'inWayToClient')))):
        c = cards.setdefault((account_id, external), blank())
        units = quantity or 0
        if category == 'quantity':
            c['stock'] += units
            c['availability'] = ((raw or {}).get('report') or {}).get('availability') or c['availability']
        elif category == 'inWayFromClient': c['returning'] += units
        else: c['to_buyers'] += units
    for account_id, external, quantity, amount, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.quantity, Fact.amount, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.account_id.in_(list(accounts) or ['']),
            Fact.day > end-timedelta(days=window), Fact.day <= end)):
        c = cards.setdefault((account_id, external), blank())
        units = abs(quantity or 0)
        c['own' if (raw or {}).get('warehouseType') == OWN else 'wb'] += units
        c['units'] += units; c['revenue'] += abs(amount or Decimal(0))
    ready = funnel_v2.by_product(db, tenant)
    items, unlinked = [], 0
    for (account_id, external), c in cards.items():
        offer = offers.get((account_id, external))
        if not offer or offer.sku_id not in skus:
            unlinked += 1 if c['stock'] or c['units'] else 0
            continue
        if not c['stock'] and not c['units']: continue
        factor = confirmed_factor(offer)
        sold = c['wb']+c['own']
        rate_wb, rate_all = Decimal(c['wb'])/window, Decimal(sold)/window
        price = c['revenue']/c['units'] if c['units'] else None
        cover = (Decimal(c['stock'])/rate_wb).quantize(Decimal('1')) if rate_wb else None
        need = int((rate_all*days-c['stock']-c['returning']).to_integral_value(ROUND_CEILING))
        stuck = c['stock'] >= stuck_min and c['own'] > 0 and (cover is None or cover > stuck_days)
        ship = need if need >= minimum and c['own'] > 0 and not stuck else 0
        status = 'unknown' if factor is None else 'stuck' if stuck else 'ship' if ship else 'ok' if c['stock'] else 'own'
        if factor is None:ship=None
        funnel = ready.get(offer.sku_id) or {}
        s = skus[offer.sku_id]
        items.append({'id': offer.sku_id, 'code': s.code, 'name': s.name, 'photo_url': photos.get(offer.sku_id), 'nm_id': external, 'article': offer.article,
                      'unit_factor': factor, **quality(offer.sku_id, factor is not None), 'units_basis': 'marketplace_offer_units', 'stock': c['stock'], 'returning': c['returning'], 'to_buyers': c['to_buyers'],
                      'availability': c['availability'], 'availability_label': AVAILABILITY.get(c['availability']),
                      'sold_wb': c['wb'], 'sold_own': c['own'], 'own_share': round(c['own']*100/sold) if sold else None,
                      'daily': str(rate_all.quantize(Decimal('.01'))), 'daily_wb': str(rate_wb.quantize(Decimal('.01'))),
                      'cover_days': str(cover) if cover is not None and factor is not None else None, 'ship': ship, 'status': status,
                      'price': str(price.quantize(Decimal('1'))) if price is not None else None,
                      'value': str((price*c['stock']).quantize(Decimal('1'))) if price is not None and c['stock'] else None,
                      'ready_hours': (funnel.get('now') or {}).get('ready_hours')})
    order = {'unknown': -1, 'stuck': 0, 'ship': 1, 'own': 2, 'ok': 3}
    items.sort(key=lambda i: (order[i['status']], -(i['stock'] if i['status'] == 'stuck' else i['ship'] or i['sold_own']), i['name']))
    count = lambda st: [i for i in items if i['status'] == st]
    stuck = count('stuck')
    if 'marketplace_reports.read' not in permissions(user):
        for i in items: i['price'] = i['value'] = None
    return {'connected': bool(accounts), 'loaded': any(s.last_success_at for s in streams), 'updated_at': max((s.last_success_at for s in streams if s.last_success_at), default=None),
            'until': str(end), 'window': window, 'days': days, 'choices': choices, 'stuck_days': stuck_days, 'minimum': minimum,
            'units_basis': 'marketplace_offer_units', 'quantity_complete': all(i['unit_factor_confirmed'] for i in items),
            'totals': {'stock': sum(i['stock'] for i in items), 'sold_wb': sum(i['sold_wb'] for i in items), 'sold_own': sum(i['sold_own'] for i in items),
                       'stuck': len(stuck), 'stuck_units': sum(i['stock'] for i in stuck),
                       'stuck_value': str(sum((Decimal(i['value']) for i in stuck if i['value']), Decimal(0))) if 'marketplace_reports.read' in permissions(user) else None,
                       'ship': len(count('ship')), 'ship_units': None if any(i['ship'] is None for i in items) else sum(i['ship'] for i in items)},
            'unlinked': unlinked, 'items': items}
