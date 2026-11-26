"""WB sales funnel by product: card opens, adds to cart and orders for the
last 7 full days against the 7 before, as WB counts them. Read-only."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import func, select
from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer

FIELDS = ('openCount', 'cartCount', 'orderCount', 'orderSum', 'buyoutCount')


def percent(part, whole):
    return round(part*100/whole, 1) if whole else None


def latest_facts(db, tenant, accounts):
    # Select the newest snapshot per account. Older cards missing from that
    # snapshot must not reappear in an overview as if they were current.
    scope = (Fact.tenant_id == tenant, Fact.kind == 'funnel', Fact.account_id.in_(accounts))
    latest = select(Fact.account_id.label('account'), func.max(Fact.day).label('day')).where(
        *scope).group_by(Fact.account_id).subquery()
    facts = db.scalars(select(Fact).join(latest, (latest.c.account == Fact.account_id) &
        (latest.c.day == Fact.day)).where(*scope).order_by(Fact.day.desc(), Fact.id)).all()
    if not facts:
        return facts
    empty = dict(db.execute(select(Job.account_id, func.max(Job.until)).where(
        Job.tenant_id == tenant, Job.account_id.in_(accounts), Job.kind == 'funnel',
        Job.status == 'done', Job.result['products'].as_integer() == 0,
        Job.result['superseded'].as_boolean().is_not(True)).group_by(Job.account_id)).all())
    return [row for row in facts if row.account_id not in empty or row.day >= empty[row.account_id]-timedelta(days=1)]



def by_product(db, tenant, provider='wb'):
    """{sku_id: funnel} summed over the product's WB cards."""
    accounts = {a.id for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == provider))}
    offers = {(o.account_id, o.external_sku): o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)))}
    result = {}
    for f in latest_facts(db, tenant, accounts):
        sku = offers.get((f.account_id, f.external_sku))
        if not sku: continue
        raw = f.raw or {}
        item = result.setdefault(sku, {'until': str(f.day), 'nm_ids': [], 'rating': None,
                                       'now': dict.fromkeys(FIELDS, 0), 'before': dict.fromkeys(FIELDS, 0)})
        item['nm_ids'].append(f.external_sku)
        item['rating'] = (raw.get('product') or {}).get('productRating') or item['rating']
        for period, key in (('now', 'selected'), ('before', 'past')):
            for field in FIELDS: item[period][field] += Decimal(str((raw.get(key) or {}).get(field) or 0))
            # Hours from order to the pickup point, as WB counts them; the slowest card counts.
            ready = (raw.get(key) or {}).get('timeToReady') or {}
            hours = (ready.get('days') or 0)*24+(ready.get('hours') or 0)
            if hours: item[period]['ready_hours'] = max(item[period].get('ready_hours') or 0, hours)
    for item in result.values():
        for period in ('now', 'before'):
            p = item[period]
            for field in FIELDS: p[field] = int(p[field])
            p['to_cart'] = percent(p['cartCount'], p['openCount'])
            p['to_order'] = percent(p['orderCount'], p['cartCount'])
    return result


def ru(value):
    return str(value).replace('.', ',')


def causes(f, channel='WB'):
    """Where the WB funnel narrowed this week: fewer opens or worse conversion."""
    if not f: return []
    now, before, found = f['now'], f['before'], []
    if before['openCount'] >= 50 and now['openCount'] <= before['openCount']*0.8:
        found.append(f'{channel}: карточку открывали на {round(100-now["openCount"]*100/before["openCount"])} % реже ({before["openCount"]} → {now["openCount"]}) — меньше показов в поиске и рекламе')
    if now['to_cart'] is not None and before['to_cart'] and before['cartCount'] >= 10 and now['to_cart'] <= before['to_cart']*0.8:
        found.append(f'{channel}: в корзину кладут реже — {ru(before["to_cart"])} % → {ru(now["to_cart"])} % открытий (цена, фото, отзывы)')
    if now['to_order'] is not None and before['to_order'] and before['orderCount'] >= 10 and now['to_order'] <= before['to_order']*0.8:
        found.append(f'{channel}: из корзины заказывают реже — {ru(before["to_order"])} % → {ru(now["to_order"])} % (цена в корзине, срок доставки)')
    slow, was = now.get('ready_hours') or 0, before.get('ready_hours') or 0
    if was and slow >= 72 and slow >= was*1.3:
        found.append(f'{channel}: доставка стала дольше — {hours(was)} → {hours(slow)} до пункта выдачи, покупатель видит этот срок до заказа')
    return found


def hours(value):
    """58 → «2 дн. 10 ч»."""
    d, h = divmod(int(value), 24)
    return ' '.join(p for p in (f'{d} дн.' if d else '', f'{h} ч' if h else '') if p)




def median(values):
    values = sorted(values)
    if not values: return None
    mid = len(values)//2
    return values[mid] if len(values) % 2 else round((values[mid-1]+values[mid])/2, 1)


def overview(db, user, provider='wb'):
    min_opens = calc_settings.get(db, user['tenant_id'], 'channels.funnel_min_opens', provider)
    """All WB cards' funnel for the last full week against the one before.

    A card opened at least 100 times is compared with the median of such
    cards: adds to cart under 60 % of the median point at the card itself
    (price, photos, reviews), orders from cart under 60 % — at the price in
    the cart or the delivery time. Delivery half as long again as the median
    (and three days or more) is flagged too. Causes are the week-on-week
    narrowing."""
    from .money_v2 import catalog
    tenant = user['tenant_id']
    data = by_product(db, tenant, provider)
    _, skus, photos = catalog(db, tenant)
    accounts = {a.id for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == provider))}
    period, unlinked = None, 0
    linked = {(o.account_id, o.external_sku) for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)))}
    for f in latest_facts(db, tenant, accounts):
        raw = f.raw or {}
        period = period or {'now': (raw.get('selected') or {}).get('period'), 'before': (raw.get('past') or {}).get('period')}
        if (f.account_id, f.external_sku) not in linked: unlinked += 1
    big = [f for f in data.values() if f['now']['openCount'] >= min_opens]
    norm = {'to_cart': median([f['now']['to_cart'] for f in big if f['now']['to_cart'] is not None]),
            'to_order': median([f['now']['to_order'] for f in big if f['now']['to_order'] is not None and f['now']['cartCount'] >= 10]),
            'ready_hours': median([f['now']['ready_hours'] for f in big if f['now'].get('ready_hours')])}
    items, totals = [], {p: dict.fromkeys(FIELDS, 0) for p in ('now', 'before')}
    for sku, f in data.items():
        s = skus.get(sku)
        if not s: continue
        for p in ('now', 'before'):
            for field in FIELDS: totals[p][field] += f[p][field]
        now, flags = f['now'], []
        if now['openCount'] >= min_opens:
            if norm['to_cart'] and now['to_cart'] is not None and now['to_cart'] < norm['to_cart']*0.6: flags.append('cart')
            if norm['to_order'] and now['to_order'] is not None and now['cartCount'] >= 10 and now['to_order'] < norm['to_order']*0.6: flags.append('order')
            if norm['ready_hours'] and (now.get('ready_hours') or 0) >= max(72, norm['ready_hours']*1.5): flags.append('delivery')
        items.append({'id': sku, 'code': s.code, 'name': s.name, 'photo_url': photos.get(sku), 'rating': f['rating'],
                      'now': now, 'before': f['before'], 'flags': flags, 'causes': causes(f, {'wb': 'WB', 'ozon': 'Ozon'}[provider])})
    for p in totals.values():
        p['to_cart'] = percent(p['cartCount'], p['openCount'])
        p['to_order'] = percent(p['orderCount'], p['cartCount'])
    items.sort(key=lambda i: (-i['now']['openCount'], i['name']))
    from .marketplace_source_state import sources
    return {'provider': provider, 'sources': sources(db, tenant, 'funnel'), 'connected': bool(accounts), 'period': period, 'min_opens': min_opens, 'norm': norm, 'totals': totals,
            'unlinked': unlinked, 'items': items}
