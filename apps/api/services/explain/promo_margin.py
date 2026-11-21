"""Exact cost components behind the promotion screen and rule."""
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException

from ...marketplace_work_models import MarketplacePromoItem
from ...models import now
from ...security import permissions
from .. import marketplace_promo_rules as promos, platform_core as core, price_economics
from ..marketplace_price_rules import CENT
from .common import bad, gap, keys, response, term
from .contracts import LinkNote


def explain(db, user, body, settings):
    core.authorize(user, 'sales.read')
    keys(body, {'identity', 'source_sku'})
    if body.metric not in ('profit', 'margin_pct') or body.path or any(
        not isinstance(body.filters.get(key), str) or not 1 <= len(body.filters[key]) <= 120
        for key in ('identity', 'source_sku')
    ):
        bad()
    at = now()
    identity, source_sku = (body.filters[key] for key in ('identity', 'source_sku'))
    entry = next(((fact, account) for fact, account in promos.calendar(db, user['tenant_id'], at) if fact.id == identity), None)
    if entry is None:
        raise HTTPException(404, 'Акция не найдена')
    is_margin = body.metric == 'margin_pct'
    label, unit = ('Маржа акции', '%') if is_margin else ('Прибыль в акции', '₽')
    if 'finance.read' not in permissions(user):
        return response(body, label, unit, None, hidden=True, gaps=[gap('Суммы доступны с правом на финансы.')])

    fact, account = entry
    state = promos.snapshot_state(db, fact, account)
    if state:
        row = None if state.get('unavailable') else db.scalar(promos.snapshot_query(fact, account).where(
            MarketplacePromoItem.external_sku == source_sku))
        _, sku = promos.linked_skus(db, account, [source_sku], snapshot=True).get(source_sku, (None, None))
        item = promos.snapshot_term(row, None) if row else None
    else:
        _, sku = promos.linked_skus(db, account, [source_sku]).get(source_sku, (None, None))
        item = promos.terms(fact).get(source_sku)
    if not item:
        return response(body, label, unit, None, gaps=[gap('В актуальном снимке нет этого SKU.')])

    profit, margin, floor, reason, inputs, rates = promos.quote(db, account, sku, item, at)
    freshness = [LinkNote(text='Состав и цена из снимка площадки', updated_at=item['captured_at'])] if item.get('captured_at') else []
    if item.get('price_source') == 'max_action_price':
        freshness.append(LinkNote(text='Расчёт по максимальной цене акции'))
    if rates and rates.source:
        freshness.append(LinkNote(text=price_economics.source_label(rates.source)))
    if rates and rates.cost:
        freshness.append(LinkNote(text=price_economics.source_label(rates.cost.source)))
    if inputs is None:
        return response(body, label, unit, None, freshness=freshness, gaps=[gap(reason)])
    price = item['seller']
    cost, logistics, fees, ads, storage = inputs
    rate = 100 * price_economics.RATE_SCALE
    charges = (
        ('Себестоимость', Decimal(cost) / price_economics.COST_SCALE), ('Комиссия', price * fees / rate),
        ('Логистика', Decimal(logistics) / 100), ('Реклама', price * ads / rate),
    )
    if rates.storage_per_unit is not None:
        charges += (('Хранение', Decimal(storage) / 100),)
    formula = [term('Цена в акции', price, unit='₽')]
    displayed = [(name, amount.quantize(CENT, rounding=ROUND_HALF_UP)) for name, amount in charges]
    formula.extend(term(name, amount, '−', '₽') for name, amount in displayed)
    rounding = profit - (price - sum(amount for _, amount in displayed))
    if rounding:
        formula.append(term('Округление до копеек', abs(rounding), '+' if rounding > 0 else '−', '₽'))
    if is_margin:
        facts = formula
        formula = [term('Прибыль', profit, unit='₽'), term('Цена в акции', price, '÷', '₽'), term('Перевод в проценты', 100, '×', '')]
    else:
        facts = []
    gaps = [gap(floor)] if floor else []
    if rates.storage_per_unit is None:
        gaps.append(gap('Нет данных о хранении. Хранение в расчёте не учтено.'))
    return response(body, label, unit, margin.quantize(CENT, rounding=ROUND_HALF_UP) if is_margin else profit,
                    formula=formula, facts=facts, freshness=freshness, gaps=gaps)
