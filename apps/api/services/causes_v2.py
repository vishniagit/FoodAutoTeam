"""Probable causes of a sales drop, from data the workspace already loads.

Checked per marketplace whose sales fell: stock in its warehouses, the price
index Ozon assigns, a price change over the last week, and recent low
ratings. A cause is a hint for the manager, not a verdict.
"""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from .marketplace_reports import today as moscow_today
from . import stock_v2, prices_v2, funnel_v2

NAMES = {'wb': 'WB', 'ozon': 'Ozon'}


def reviews_word(n):
    if n % 10 == 1 and n % 100 != 11: return 'отзыв'
    return 'отзыва' if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 'отзывов'


def low_ratings(db, tenant, since):
    """{sku_id: (low ratings since, all ratings since)} from loaded reviews."""
    accounts = {a.id for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    offers = {(o.account_id, o.external_sku): o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None)))}
    result = {}
    for account_id, external, rating in db.execute(select(Fact.account_id, Fact.external_sku, Fact.quantity).where(
            Fact.tenant_id == tenant, Fact.kind == 'reviews', Fact.day >= since)):
        sku_id = offers.get((account_id, external))
        if account_id not in accounts or not sku_id: continue
        low, total = result.get(sku_id, (0, 0))
        result[sku_id] = (low+(1 if (rating or 5) <= 3 else 0), total+1)
    return result


def drop_causes(db, user, drops):
    """{sku_id: [cause text]} for drops shaped like signals_v2 drops."""
    if not drops: return {}
    stock = {(p['id'], p['provider']): p for p in stock_v2.overview(db, user)['products']}
    known = {provider for _, provider in stock}
    prices = {(p['id'], p['provider']): p for p in prices_v2.overview(db, user)['items']}
    reviews = low_ratings(db, user['tenant_id'], moscow_today()-timedelta(days=14))
    funnel = funnel_v2.by_product(db, user['tenant_id'])
    result = {}
    for drop in drops:
        id, causes = drop['id'], []
        for channel in drop['channels']:
            provider, before, after = channel['provider'], Decimal(str(channel['before'])), Decimal(str(channel['after']))
            if not before or after > before*Decimal('0.8'): continue
            name, s, p = NAMES.get(provider, provider), stock.get((id, provider)), prices.get((id, provider))
            if provider not in known: causes.append(f'{name}: остатки не загружаются — проверьте наличие в кабинете площадки')
            elif s and s['status'] in ('out', 'idle'): causes.append(f'{name}: нет в наличии на складах площадки')
            elif s and s['status'] == 'own': causes.append(f'{name}: нет на складах площадки, продаётся только со своего склада')
            elif s and s['status'] == 'one_region': causes.append(f'{name}: {s["top_share"]} % остатка в одном регионе ({s["top_region"]})')
            elif s and s['status'] == 'deficit': causes.append(f'{name}: дефицит в регионах — {", ".join(s["deficit_regions"][:3])}')
            if p and p.get('price_change') is not None and p['price_change'] >= 5: causes.append(f'{name}: цена выросла на {p["price_change"]} %')
            if p and p.get('current_price') and p.get('seller_price') and Decimal(p['current_price']) > Decimal(p['seller_price'])*Decimal('1.15'):
                causes.append(f'{name}: цена сейчас {p["current_price"]} ₽ — выше, чем продавали ({p["seller_price"]} ₽)')
            if provider == 'wb': causes.extend(funnel_v2.causes(funnel.get(id)))
            if p and p.get('price_index') in ('RED', 'YELLOW'): causes.append(f'{name}: индекс цены «{p["price_index_label"]}» — Ozon показывает реже')
        low, total = reviews.get(id, (0, 0))
        if low >= 2: causes.append(f'{low} {reviews_word(low)} на 1–3★ за 2 недели из {total}')
        result[id] = causes
    return result
