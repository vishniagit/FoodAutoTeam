"""Local price inputs shared by draft validation and rule previews."""
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import or_, select, text

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from ..models import SKU, now
from ..security import permissions
from ..workspace_models import MarketplacePriceFloor as Floor, ProductPolicy
from . import price_economics, prices_v2
from .audit import log
from . import calc_settings
from .marketplace_data_policy import business_day

PROVIDERS = ('wb', 'ozon', 'ym')
CENT = Decimal('.01')


def positive_money(value):
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and 0 < amount <= Decimal(price_economics.MAX_CENTS) / 100:
            return amount
    except (InvalidOperation, ValueError):
        pass
    return None


def rubles(value):
    return f'{value:,.2f}'.replace(',', '\u00a0').replace('.', ',') + ' ₽'


def effective_floor(db, tenant, sku_id, provider, policy=None):
    if policy is None:
        policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == sku_id))
    override = db.get(Floor, (tenant, sku_id, provider), populate_existing=True)
    return max((v for v in (policy.price_floor if policy else None, override.amount if override else None)
                if v is not None), default=None)


def floor_issue(floor, seller, buyer):
    if floor is not None and any(value is not None and value < floor for value in (seller, buyer)):
        return 'Цена ниже минимума ' + rubles(floor)
    return None


def floor_rows(db, user, identities):
    tenant = user['tenant_id']
    ids = set(identities)
    skus = set(db.scalars(select(SKU.id).where(SKU.tenant_id == tenant, SKU.id.in_(ids))))
    if skus != ids:
        raise HTTPException(404, 'Товар не найден в вашей организации')
    defaults = dict(db.execute(select(ProductPolicy.sku_id, ProductPolicy.price_floor).where(
        ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id.in_(ids))).all())
    overrides = {(row.sku_id, row.provider): row.amount for row in db.scalars(select(Floor).where(
        Floor.tenant_id == tenant, Floor.sku_id.in_(ids)))}
    return {'items': [floor_row(sku, provider, defaults.get(sku), overrides.get((sku, provider)))
                      for sku in identities for provider in PROVIDERS],
            'can_write': 'price_floors.write' in permissions(user),
            'default_margin_pct': calc_settings.get(db, user['tenant_id'], 'prices.floor_margin_pct')}


def floor_row(sku, provider, base, override):
    effective = max((value for value in (base, override) if value is not None), default=None)
    return {'sku_id': sku, 'provider': provider, 'amount': override, 'effective': effective, 'default_amount': base}


ECONOMICS_REASONS = {
    'sku_archived': 'Товар выведен из ассортимента',
    'missing_economics_policy': 'Нет сохранённых ставок экономики по площадке',
    'rates_not_effective_yet': 'Ставки ещё не действуют',
    'rates_expired': 'Срок ставок истёк',
    'nonpositive_margin_denominator': 'Сумма ставок и целевой маржи должна быть меньше 100%',
    'required_price_money_overflow': 'Расчётная цена выше допустимого значения',
}


def economics(db, tenant, sku, provider, at):
    # The caller controls disclosure; only the resolved SKU and marketplace enter the calculation.
    account = {'tenant_id': tenant, 'roles': ['head']}
    source = price_economics.source(db, account, sku, provider, allow_marketplace=True)
    try:
        day = at.astimezone(ZoneInfo(source['business_timezone'])).date()
    except ZoneInfoNotFoundError:
        return 'Проверьте часовой пояс рабочего календаря', None
    reason, inputs = price_economics.economics_inputs(source['sku'], source['economics_policy'], day)
    return ECONOMICS_REASONS.get(reason), inputs


def save_floors(db, user, body):
    tenant = user['tenant_id']
    ids = {item.sku_id for item in body.items}
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    skus = set(db.scalars(select(SKU.id).where(SKU.tenant_id == tenant, SKU.id.in_(ids))
                         .order_by(SKU.id).with_for_update()))
    if skus != ids:
        raise HTTPException(404, 'Товар не найден в вашей организации')
    at = now()
    saved = []
    for item in body.items:
        amount = item.amount
        if body.margin_pct is not None:
            reason, inputs = economics(db, tenant, item.sku_id, item.provider, at)
            if inputs is not None:
                reason, cents = price_economics.margin_price(inputs, body.margin_pct)
                if reason:
                    reason = ECONOMICS_REASONS[reason]
                elif cents <= 0:
                    reason = 'Нет положительной расчётной цены'
                else:
                    amount = Decimal(cents) / 100
            if reason:
                raise HTTPException(422, {'message': f'Нет данных для расчёта минимума: {reason}',
                                          'sku_id': item.sku_id, 'provider': item.provider})
        policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == item.sku_id))
        if policy and amount is not None and amount > policy.price_ceiling:
            raise HTTPException(422, {'message': 'Минимум выше потолка товара', 'sku_id': item.sku_id, 'provider': item.provider})
        row = db.get(Floor, (tenant, item.sku_id, item.provider), populate_existing=True)
        old = row.amount if row else None
        if old != item.expected_amount:
            raise HTTPException(409, 'Минимум изменился. Обновите значения и повторите сохранение')
        if amount != old:
            if amount is None:
                db.delete(row)
            elif row is None:
                db.add(Floor(tenant_id=tenant, sku_id=item.sku_id, provider=item.provider, amount=amount))
            else:
                row.amount = amount
            log(db, user, 'marketplace.price_floor_saved', {'sku_id': item.sku_id, 'provider': item.provider,
                'before': format(old, '.2f') if old is not None else None,
                'after': format(amount, '.2f') if amount is not None else None,
                'margin_pct': str(body.margin_pct) if body.margin_pct is not None else None})
        saved.append(floor_row(item.sku_id, item.provider, policy.price_floor if policy else None, amount))
    db.commit()
    return {'items': saved, 'can_write': True,
            'default_margin_pct': calc_settings.get(db, tenant, 'prices.floor_margin_pct')}


def linked_offers(db, tenant, provider, payload):
    identity = str(payload.get('external_sku') if provider == 'wb' else payload.get('offer_id') or '')
    if not identity or identity == 'None':
        return []
    match = Offer.external_sku == identity if provider == 'wb' else or_(Offer.external_sku == identity, Offer.article == identity)
    return list(db.scalars(select(Offer).join(Account, (Account.id == Offer.account_id) & (Account.tenant_id == tenant))
                           .where(Offer.tenant_id == tenant, Account.provider == provider, match)))


def observations(db, offer, provider, at, limit=1):
    if provider not in ('wb', 'ozon'):
        return []
    today = business_day(at)
    sale_time = Fact.raw['date' if provider == 'wb' else 'accrual_date'].as_string()
    facts = db.scalars(select(Fact).where(
        Fact.tenant_id == offer.tenant_id, Fact.account_id == offer.account_id, Fact.external_sku == offer.external_sku,
        Fact.kind == 'sales', Fact.category == 'sale', Fact.day.between(today - timedelta(days=calc_settings.get(db, offer.tenant_id, 'prices.spp_sales_days')), today))
        .order_by(Fact.day.desc(), sale_time.desc().nulls_last(), Fact.updated_at.desc(), Fact.id.desc()).limit(limit))
    result = []
    for fact in facts:
        raw = fact.raw or {}
        if provider == 'wb':
            seller, buyer = positive_money(raw.get('priceWithDisc')), positive_money(raw.get('finishedPrice'))
        else:
            units, total_seller, total_buyer, _ = prices_v2.ozon_units(raw, offer.external_sku)
            seller, buyer = (positive_money(total_seller / units), positive_money(total_buyer / units)) if units else (None, None)
        if seller is not None and buyer is not None:
            result.append((fact, seller, buyer))
    return result


def current_price(db, offer, provider):
    fact = db.scalar(select(Fact).where(Fact.tenant_id == offer.tenant_id, Fact.account_id == offer.account_id,
        Fact.external_sku == offer.external_sku, Fact.kind == 'prices').order_by(Fact.updated_at.desc(), Fact.id.desc()).limit(1))
    if not fact:
        return None
    raw = fact.raw or {}
    if provider == 'wb':
        sizes = raw.get('sizes') or []
        bases = {positive_money(size.get('price')) for size in sizes}
        discount = raw.get('discount')
        if len(bases) != 1 or None in bases or type(discount) is not int or not 0 <= discount < 100:
            return None
        base = bases.pop()
        return fact, base, discount, base * (100 - discount) / 100
    price = raw.get('price') or {}
    base = positive_money(price.get('price') if provider == 'ozon' else price.get('value')) or positive_money(fact.amount)
    seller = positive_money(price.get('marketing_seller_price')) if provider == 'ozon' else None
    return (fact, base, 0, seller or base) if base else None


def raise_price(base, seller, buyer, target, step, ceiling, quantum):
    factor = buyer / base
    required = (target / factor).quantize(quantum, rounding=ROUND_CEILING)
    cap = base * (1 + step / 100)
    if ceiling is not None:
        cap = min(cap, ceiling)
    desired = min(required, cap.quantize(quantum, rounding=ROUND_FLOOR))
    return desired, (desired * seller / base).quantize(CENT), (desired * factor).quantize(CENT)
