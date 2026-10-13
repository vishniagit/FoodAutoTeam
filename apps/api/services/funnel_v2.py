"""WB sales funnel by product: card opens, adds to cart and orders for the
last 7 full days against the 7 before, as WB counts them. Read-only."""
from decimal import Decimal
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer

FIELDS = ('openCount', 'cartCount', 'orderCount', 'orderSum', 'buyoutCount')


def percent(part, whole):
    return round(part*100/whole, 1) if whole else None


def by_product(db, tenant):
    """{sku_id: funnel} summed over the product's WB cards."""
    accounts = {a.id for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb'))}
    offers = {(o.account_id, o.external_sku): o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)))}
    result = {}
    for f in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'funnel', Fact.account_id.in_(accounts or ['']))):
        sku = offers.get((f.account_id, f.external_sku))
        if not sku: continue
        raw = f.raw or {}
        item = result.setdefault(sku, {'until': str(f.day), 'nm_ids': [], 'rating': None,
                                       'now': dict.fromkeys(FIELDS, 0), 'before': dict.fromkeys(FIELDS, 0)})
        item['nm_ids'].append(f.external_sku)
        item['rating'] = (raw.get('product') or {}).get('productRating') or item['rating']
        for period, key in (('now', 'selected'), ('before', 'past')):
            for field in FIELDS: item[period][field] += Decimal(str((raw.get(key) or {}).get(field) or 0))
    for item in result.values():
        for period in ('now', 'before'):
            p = item[period]
            for field in FIELDS: p[field] = int(p[field])
            p['to_cart'] = percent(p['cartCount'], p['openCount'])
            p['to_order'] = percent(p['orderCount'], p['cartCount'])
    return result


def ru(value):
    return str(value).replace('.', ',')


def causes(f):
    """Where the WB funnel narrowed this week: fewer opens or worse conversion."""
    if not f: return []
    now, before, found = f['now'], f['before'], []
    if before['openCount'] >= 50 and now['openCount'] <= before['openCount']*0.8:
        found.append(f'WB: карточку открывали на {round(100-now["openCount"]*100/before["openCount"])} % реже ({before["openCount"]} → {now["openCount"]}) — меньше показов в поиске и рекламе')
    if now['to_cart'] is not None and before['to_cart'] and before['cartCount'] >= 10 and now['to_cart'] <= before['to_cart']*0.8:
        found.append(f'WB: в корзину кладут реже — {ru(before["to_cart"])} % → {ru(now["to_cart"])} % открытий (цена, фото, отзывы)')
    if now['to_order'] is not None and before['to_order'] and before['orderCount'] >= 10 and now['to_order'] <= before['to_order']*0.8:
        found.append(f'WB: из корзины заказывают реже — {ru(before["to_order"])} % → {ru(now["to_order"])} % (цена в корзине, срок доставки)')
    return found
