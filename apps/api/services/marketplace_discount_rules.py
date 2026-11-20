"""Detect a deeper marketplace discount without treating a seller cut as one."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer
from ..models import SKU
from ..workspace_models import ProductPolicy
from . import marketplace_price_rules as prices
from .autopilot_planning import decision
from .pagination import utc


def propose(db, sku, account, offer, settings, at):
    target = f'{account.id}:{offer.external_sku}'
    snapshot = {'sku_id': sku.id, 'sku_version': sku.version, 'account_id': account.id}

    def blocked(reason):
        return decision(target, sku.name, snapshot, reason=reason, blocked=True)

    current = prices.current_price(db, offer, account.provider)
    if not current or utc(current[0].updated_at) < at - timedelta(minutes=settings.fresh_minutes):
        return blocked('Нет свежей базовой цены')
    if not offer.confirmed_by:
        return blocked('Требуется подтверждённая связь товара с площадкой')
    current_fact, base, discount, seller = current
    if account.provider == 'ozon' and base != seller:
        return blocked('Базовая цена управляется акцией')
    samples = prices.observations(db, offer, account.provider, at, limit=2)
    if len(samples) != 2:
        return blocked('Нет двух последних продаж с ценами продавца и покупателя')
    (last, last_seller, buyer), (previous, previous_seller, previous_buyer) = samples
    snapshot['observations'] = [[row.id, row.revision, str(s), str(b)] for row, s, b in samples]
    snapshot['price_fact'] = [current_fact.id, current_fact.revision]
    if last_seller != seller or buyer >= last_seller or buyer / last_seller >= previous_buyer / previous_seller:
        return blocked('Рост скидки площадки по текущей цене не подтверждён')
    if buyer >= settings.target_buyer_price or (last_seller * previous_buyer / previous_seller) < settings.target_buyer_price:
        return blocked('Падение ниже цели из-за скидки площадки не подтверждено')
    policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == sku.tenant_id, ProductPolicy.sku_id == sku.id))
    if policy is None:
        return blocked('Нет данных: заполните ценовой коридор товара')
    seller_factor = seller / base
    ceiling = policy.price_ceiling / seller_factor
    if settings.price_ceiling is not None:
        ceiling = min(ceiling, settings.price_ceiling)
    step = min(settings.max_step_pct, policy.max_price_step_pct)
    quantum = Decimal(1) if account.provider == 'wb' else prices.CENT
    new_base, new_seller, new_buyer = prices.raise_price(base, seller, buyer, settings.target_buyer_price, step, ceiling, quantum)
    before = {'price': format(base, '.2f')}
    payload = {'sku_id': sku.id, 'external_sku': offer.external_sku, 'offer_id': offer.article, 'before': before,
               'price': str(new_base)}
    if account.provider == 'wb':
        payload['discount'] = before['discount'] = discount
    if new_base <= base:
        return blocked('Шаг или потолок не допускают повышения')
    explanation = 'Скидка площадки выросла. Шаг или потолок ограничивает возврат к цели' if new_buyer < settings.target_buyer_price else 'Скидка площадки выросла. Расчётная цена возвращается к цели'
    return {**decision(target, sku.name, snapshot, payload), 'explanation': explanation,
            'display_before': {**before, 'seller_price': format(seller, '.2f'), 'buyer_price': format(buyer, '.2f')},
            'display_after': {**before, 'price': format(new_base, '.2f'), 'seller_price': format(new_seller, '.2f'),
                              'buyer_price': format(new_buyer, '.2f')}}


def proposals(db, policy, settings, cursor, at, limit):
    query = select(SKU, Account, Offer).join(Offer, (Offer.tenant_id == SKU.tenant_id) & (Offer.sku_id == SKU.id)).join(
        Account, (Account.id == Offer.account_id) & (Account.tenant_id == SKU.tenant_id)).where(
        SKU.tenant_id == policy.tenant_id, SKU.status == 'active', Account.provider == policy.provider, Offer.id > cursor)
    if settings.sku_ids:
        query = query.where(SKU.id.in_(settings.sku_ids))
    if settings.account_ids:
        query = query.where(Account.id.in_(settings.account_ids))
    rows = db.execute(query.order_by(Offer.id).limit(limit+1)).all()
    return [propose(db, *row, settings, at) for row in rows[:limit]], rows[limit-1][2].id if len(rows) > limit else ''
