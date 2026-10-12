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
from .money_v2 import catalog, amount, PROVIDERS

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


def current_prices(db, tenant, accounts, offers, skus):
    """Prices set now, from the price streams: {(sku_id, provider): fields}."""
    result = {}
    for account_id, external, amount, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.amount, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'prices').order_by(Fact.external_sku)):
        account, offer = accounts.get(account_id), offers.get((account_id, external))
        if not account or not offer or offer.sku_id not in skus: continue
        key = (offer.sku_id, account.provider)
        if key in result: continue
        raw = raw or {}
        if account.provider == 'wb':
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
                           'price_index': color if color in INDEX else None, 'price_index_label': INDEX.get(color), 'actions': actions}
    return result


def overview(db, user):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    offers, skus, photos = catalog(db, tenant)
    end = moscow_today()-timedelta(days=1); split = end-timedelta(days=6); start = end-timedelta(days=27)
    sums = {}
    for account_id, external, day, raw in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.raw).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= start, Fact.day <= end)):
        account = accounts.get(account_id); offer = offers.get((account_id, external))
        if not account or not offer or offer.sku_id not in skus: continue
        raw = raw or {}
        if account.provider == 'wb':
            units, seller, buyer, payout = 1, abs(Decimal(str(raw.get('priceWithDisc') or 0))), abs(Decimal(str(raw.get('finishedPrice') or 0))), abs(Decimal(str(raw.get('forPay') or 0)))
        else:
            units, seller, buyer, payout = ozon_units(raw, external)
        if not units: continue
        part = 'recent' if day >= split else 'before'
        item = sums.setdefault((offer.sku_id, account.provider), {'factor': offer.unit_factor or 1, 'recent': [0, ZERO, ZERO, ZERO], 'before': [0, ZERO, ZERO, ZERO]})
        bucket = item[part]
        bucket[0] += units; bucket[1] += seller; bucket[2] += buyer; bucket[3] += payout
    finance = 'finance.read' in permissions(user)
    current = current_prices(db, tenant, accounts, offers, skus)
    items = []
    for (sku_id, provider), item in sums.items():
        sku = skus[sku_id]
        recent, before = item['recent'], item['before']
        basis = recent if recent[0] else before
        avg = lambda b, i: (b[i]/b[0]).quantize(Decimal('1')) if b[0] else None
        seller, previous = avg(basis, 1), avg(before, 1)
        buyer, payout = avg(basis, 2), avg(basis, 3)
        row = {'id': sku_id, 'code': sku.code, 'name': sku.name, 'photo_url': photos.get(sku_id), 'provider': provider,
               'units': recent[0], 'units_before': before[0], 'recent': bool(recent[0]),
               'seller_price': str(seller) if seller is not None else None, 'previous_price': str(previous) if previous is not None else None,
               'price_change': round(float((seller-previous)*100/previous), 1) if seller is not None and previous else None,
               'buyer_price': str(buyer) if buyer else None,
               'marketplace_discount': round(float((seller-buyer)*100/seller), 1) if seller and buyer else None,
               'payout': str(payout) if payout is not None else None,
               'payout_share': round(float(payout*100/seller), 1) if seller and payout is not None else None,
               'includes_logistics': provider == 'ozon', **current.get((sku_id, provider), {'current_price': None})}
        if finance:
            cost = sku.cost*item['factor'] if sku.cost and sku.cost > 0 else None
            profit = payout-cost if cost is not None and payout is not None else None
            row.update(cost=str(cost.quantize(Decimal('.01'))) if cost is not None else None, version=sku.version,
                       profit=str(profit.quantize(Decimal('1'))) if profit is not None else None,
                       margin=round(float(profit*100/seller), 1) if profit is not None and seller else None)
        items.append(row)
    items.sort(key=lambda r: (-(r['units']+r['units_before']/3), r['name']))
    return {'since': str(split), 'until': str(end), 'before_since': str(start), 'items': items, 'current_loaded': bool(current),
            'providers': sorted({PROVIDERS.get(a.provider, a.provider) for a in accounts.values()})}
