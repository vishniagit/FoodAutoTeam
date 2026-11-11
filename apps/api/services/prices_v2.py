"""Actual prices per product and marketplace from loaded sales.

Last 7 complete days against the 21 days before. Seller price is the price
the seller set; buyer price is what the buyer paid after the marketplace's
own discount; payout is what the marketplace transfers for one unit (Ozon:
after commission and delivery, WB: after commission, before logistics).
"""
from .marketplace_reports import today as moscow_today
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from ..models import now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..security import permissions
from .money_v2 import catalog, amount, PROVIDERS, per_session
from .offer_units import confirmed_factor, quality

ZERO = Decimal(0)


def ozon_units(raw, external):
    """(units, seller, buyer, payout) of one Ozon accrual for one product."""
    products = (raw.get('posting') or {}).get('products') or []
    total = sum((amount((p.get('commission') or {}).get('sale_amount')) for p in products), ZERO)
    for p in products:
        if str(p.get('sku')) != external: continue
        c = p.get('commission') or {}
        quantity = abs(p.get('quantity') or 0)
        seller = abs(amount(c.get('sale_amount'))) or abs(amount(c.get('seller_price')))*quantity
        buyer = abs(amount(c.get('sale_price')))
        share = abs(amount(c.get('sale_amount')))/abs(total) if total else Decimal(1)
        return quantity, seller, buyer, abs(amount(raw.get('total_amount')))*share
    return 0, ZERO, ZERO, ZERO


INDEX = {'SUPER': 'выгодная', 'GREEN': 'выгодная', 'YELLOW': 'умеренная', 'RED': 'невыгодная'}


def index_data(indexes):
    """Ozon compares the buyer price with the lowest price found elsewhere.
    When that lowest price is the seller's own listing on another
    marketplace, the source is 'own'."""
    external = indexes.get('external_index_data') or {}
    own = indexes.get('self_marketplaces_index_data') or {}
    value, lowest = external.get('price_index_value') or 0, external.get('min_price') or 0
    if not value or not lowest: return {'index_value': None, 'external_price': None, 'external_source': None}
    return {'index_value': value, 'external_price': str(Decimal(str(lowest)).quantize(Decimal('1'))),
            'external_source': 'own' if own.get('min_price') == lowest else 'other'}


def current_prices(db, tenant, accounts, offers, skus):
    """Prices set now, keyed by SKU, account and marketplace offer."""
    result = {}
    for account_id, external, amount, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.amount, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'prices').order_by(Fact.external_sku)):
        account, offer = accounts.get(account_id), offers.get((account_id, external))
        if not account or not offer or offer.sku_id not in skus: continue
        key = (offer.sku_id, account.id, external)
        if key in result: continue
        raw = raw or {}
        if account.provider == 'ym':
            price = raw.get('price') or {}
            result[key] = {'current_price': str(amount) if amount is not None else None,
                           'list_price': str(price['discountBase']) if price.get('discountBase') is not None else None,
                           'seller_discount': None, 'commission_percent': None, 'price_index': None, 'actions': []}
        elif account.provider == 'wb':
            size = (raw.get('sizes') or [{}])[0]
            result[key] = {'current_price': str(amount.quantize(Decimal('1'))) if amount is not None else None,
                           'list_price': str(size.get('price')) if size.get('price') is not None else None,
                           'seller_discount': raw.get('discount'), 'commission_percent': None, 'price_index': None, 'actions': []}
        else:
            price = raw.get('price') or {}
            color = ((raw.get('price_indexes') or {}).get('color_index') or '').upper()
            today = str(moscow_today())
            actions = [a.get('title') for a in (raw.get('marketing_actions') or {}).get('actions') or []
                       if a.get('title') and str(a.get('date_from') or '')[:10] <= today <= str(a.get('date_to') or '9999')[:10]]
            result[key] = {'current_price': str(Decimal(str(price.get('price'))).quantize(Decimal('1'))) if price.get('price') is not None else None,
                           'list_price': str(price.get('old_price')) if price.get('old_price') else None,
                           'promo_price': str(Decimal(str(price['marketing_seller_price'])).quantize(Decimal('1'))) if price.get('marketing_seller_price') else None,
                           'seller_discount': None, 'commission_percent': (raw.get('commissions') or {}).get('sales_percent_fbo'),
                           'price_index': color if color in INDEX else None, 'price_index_label': INDEX.get(color), 'actions': actions,
                           **index_data(raw.get('price_indexes') or {})}
    return result


# Only the finance fields depend on who asks.
@per_session(scope=lambda user: 'finance.read' in permissions(user))
def overview(db, user, provider='all'):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    if provider != 'all': accounts = {k: a for k, a in accounts.items() if a.provider == provider}
    offers, skus, photos = catalog(db, tenant)
    end = moscow_today()-timedelta(days=1); split = end-timedelta(days=6); start = end-timedelta(days=27)
    sums = {}
    for account_id, external, day, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= start, Fact.day <= end)):
        account = accounts.get(account_id); offer = offers.get((account_id, external))
        if not account or not offer or offer.sku_id not in skus: continue
        raw = raw or {}
        if account.provider == 'ym':
            # Realization rows do not establish buyer price or net payout.
            continue
        elif account.provider == 'wb':
            units, seller, buyer, payout = 1, abs(Decimal(str(raw.get('priceWithDisc') or 0))), abs(Decimal(str(raw.get('finishedPrice') or 0))), abs(Decimal(str(raw.get('forPay') or 0)))
        else:
            units, seller, buyer, payout = ozon_units(raw, external)
        if not units: continue
        part = 'recent' if day >= split else 'before'
        item = sums.setdefault((offer.sku_id, account.id, external), {'factor': confirmed_factor(offer), 'recent': [0, ZERO, ZERO, ZERO], 'before': [0, ZERO, ZERO, ZERO]})
        bucket = item[part]
        bucket[0] += units; bucket[1] += seller; bucket[2] += buyer; bucket[3] += payout
    finance = 'finance.read' in permissions(user)
    current = current_prices(db, tenant, accounts, offers, skus)
    items = []
    for key in current:
        sums.setdefault(key, {'factor': confirmed_factor(offers.get((key[1], key[2]))), 'recent': [0, ZERO, ZERO, ZERO], 'before': [0, ZERO, ZERO, ZERO]})
    for (sku_id, account_id, external), item in sums.items():
        account, offer = accounts[account_id], offers[account_id, external]
        provider = account.provider
        sku = skus[sku_id]
        recent, before = item['recent'], item['before']
        basis = recent if recent[0] else before
        avg = lambda b, i: (b[i]/b[0]).quantize(Decimal('1')) if b[0] else None
        seller, previous = avg(basis, 1), avg(before, 1)
        buyer, payout = avg(basis, 2), avg(basis, 3)
        row = {'id': sku_id, 'code': sku.code, 'name': sku.name, 'photo_url': photos.get(sku_id), 'provider': provider,
               'offer_id': offer.id, 'account_id': account_id, 'account': account.label, 'external_sku': external,
               'unit_factor': item['factor'], **quality(sku_id, item['factor'] is not None), 'units_basis': 'marketplace_offer_units',
               'units': recent[0], 'units_before': before[0], 'recent': bool(recent[0]),
               'seller_price': str(seller) if seller is not None else None, 'previous_price': str(previous) if previous is not None else None,
               'price_change': round(float((seller-previous)*100/previous), 1) if seller is not None and previous else None,
               'buyer_price': str(buyer) if buyer else None,
               'marketplace_discount': round(float((seller-buyer)*100/seller), 1) if seller and buyer else None,
               'payout': str(payout) if payout is not None else None,
               'payout_share': round(float(payout*100/seller), 1) if seller and payout is not None else None,
               'includes_logistics': provider == 'ozon', **current.get((sku_id, account_id, external), {'current_price': None})}
        if finance:
            cost = sku.cost*item['factor'] if sku.cost and sku.cost > 0 and item['factor'] is not None else None
            profit = payout-cost if cost is not None and payout is not None else None
            row.update(unit_cost=str(sku.cost) if sku.cost and sku.cost > 0 else None, cost=str(cost.quantize(Decimal('.01'))) if cost is not None else None, version=sku.version,
                       profit=str(profit.quantize(Decimal('1'))) if profit is not None else None,
                       margin=round(float(profit*100/seller), 1) if profit is not None and seller else None)
        items.append(row)
    items.sort(key=lambda r: (-(r['units']+r['units_before']/3), r['name']))
    return {'since': str(split), 'until': str(end), 'before_since': str(start), 'items': items, 'current_loaded': bool(current),
            'providers': sorted({PROVIDERS.get(a.provider, a.provider) for a in accounts.values()})}


def ceil(value):
    return int(-(-value//1))


def competition(db, user):
    """Ozon products with a price index: what makes the buyer price on Ozon no
    higher than the lowest price elsewhere, and what each option changes.

    Option 1 lowers the Ozon price, option 2 raises the WB price. The buyer
    price follows the seller price proportionally (marketplace discounts are
    percentages), so the needed change is the index itself. Payout per unit
    changes by the marketplace's current payout share."""
    data = overview(db, user)
    wb = {}
    for p in data['items']:
        if p['provider'] == 'wb' and p.get('unit_factor_confirmed'):
            wb.setdefault((p['id'], p['unit_factor']), []).append(p)
    rows = []
    for p in data['items']:
        if p['provider'] != 'ozon' or not p.get('index_value') or not p.get('current_price'): continue
        index = Decimal(str(p['index_value'])); price = Decimal(p['current_price'])
        share = Decimal(str(p['payout_share']))/100 if p['payout_share'] is not None else None
        ozon_price = int(price/index) if index > 1 else None
        row = {k: p.get(k) for k in ('id', 'code', 'name', 'photo_url', 'offer_id', 'account_id', 'external_sku', 'unit_factor', 'unit_factor_confirmed', 'quality', 'next_action', 'units', 'units_before', 'current_price', 'payout', 'payout_share', 'price_index', 'price_index_label', 'index_value', 'external_price', 'external_source', 'commission_percent')}
        row['buyer_price'] = str((Decimal(row['external_price'])*index).quantize(Decimal('1')))
        row['ozon'] = {'price': ozon_price, 'change': ozon_price-int(price) if ozon_price else 0,
                       'payout_change': int((ozon_price-price)*share) if ozon_price and share is not None else None,
                       'weekly': int((ozon_price-price)*share*p['units']) if ozon_price and share is not None else None} if index > 1 else None
        matches = wb.get((p['id'], p.get('unit_factor')), []) if p.get('unit_factor_confirmed') else []
        other = matches[0] if len(matches) == 1 else None
        if index > 1 and other and other.get('current_price'):
            current = Decimal(other['current_price']); target = ceil(current*index)
            wb_share = Decimal(str(other['payout_share']))/100 if other['payout_share'] is not None else None
            row['wb'] = {'price': target, 'current_price': other['current_price'], 'change': target-int(current), 'units': other['units'],
                         'payout_change': int((target-current)*wb_share) if wb_share is not None else None}
        else: row['wb'] = None
        if 'profit' in p:
            cost = Decimal(p['cost']) if p.get('cost') else None
            row['profit_now'] = p.get('profit')
            row['profit_after'] = str((Decimal(p['payout'])+row['ozon']['payout_change']-cost).quantize(Decimal('1'))) if cost is not None and row['ozon'] and row['ozon']['payout_change'] is not None and p.get('payout') else None
        rows.append(row)
    order = {'RED': 0, 'YELLOW': 1, 'GREEN': 2, 'SUPER': 3}
    rows.sort(key=lambda r: (order.get(r['price_index'], 4), -r['units'], r['name']))
    return {'since': data['since'], 'until': data['until'], 'items': rows,
            'own_source': sum(1 for r in rows if r['external_source'] == 'own'), 'loaded': data['current_loaded']}
