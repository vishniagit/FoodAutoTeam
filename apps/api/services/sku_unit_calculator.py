"""New SKU scenario on local facts, with append-only idea calculations."""
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..calculation_models import CalculationRecord as Record
from ..calculation_schemas import Amount, ExactInput, Rate
from ..models import SKU
from ..report_models import FactSKUDay as Fact
from ..unit_sync_models import FFNorm
from ..workspace_models import Idea
from .audit import log
from . import calc_settings
from .calculation_center import digest
from .lost_revenue import round_money
from .marketplace_analytics_data import complete
from .marketplace_reports import today
from .unit_math import HUNDRED, contribution, marketplace_expenses

ZERO = Decimal(0)
CENT = Decimal('.01')
TAX_RATES = {'none': ZERO, **{code: Decimal(calc_settings.PARAMETERS[f'unit.{code}_pct'].default) / HUNDRED
                              for code in ('usn6', 'usn15', 'osno')}}


def tax_rates(db, tenant):
    return {'none': ZERO, **{code: calc_settings.get(db, tenant, f'unit.{code}_pct') / HUNDRED
                              for code in ('usn6', 'usn15', 'osno')}}
KIND = 'new_sku_unit_calculation'


class CalculatorInput(ExactInput):
    price: Decimal = Amount
    discount: Decimal = Rate
    discount_kind: Literal['seller', 'marketplace'] = 'seller'
    cost: Decimal = Amount
    packaging: Decimal = Amount
    scheme: Literal['fbo', 'fbs']
    commission: Decimal = Rate
    logistics: Decimal = Amount
    storage: Decimal = Amount
    turnover_days: Decimal = Amount
    buyout: Decimal = Rate
    reverse_logistics: Decimal = Amount
    ads: Decimal = Rate
    tax: Literal['none', 'usn6', 'usn15', 'osno']
    vat: Literal[0, 5, 7, 20]
    fulfillment: Decimal = Amount
    target_margin: Decimal | None = Rate


class WaterfallLine(BaseModel):
    key: str
    amount: Decimal


class CalculatorResult(BaseModel):
    seller_price: Decimal
    buyer_price: Decimal
    profit: Decimal | None = None
    margin: Decimal | None = None
    roi: Decimal | None = None
    break_even_price: Decimal | None = None
    max_discount: Decimal | None = None
    max_target_discount: Decimal | None = None
    target_margin: Decimal | None = None
    waterfall: list[WaterfallLine]
    reason: str | None = None


class CalculatorSave(ExactInput):
    inputs: CalculatorInput
    request_key: UUID


class CalculatorHistoryItem(BaseModel):
    id: str
    created_at: datetime
    inputs: CalculatorInput
    result: CalculatorResult


class CalculatorDefault(BaseModel):
    value: Decimal
    source: str


class CalculatorDefaults(BaseModel):
    category: str
    commission: CalculatorDefault | None
    logistics: CalculatorDefault | None
    fulfillment: CalculatorDefault | None
    target_margin: Decimal | None
    turnover_days: int
    buyout: Decimal


def calculate(inputs, *, idea=None, rates=TAX_RATES):
    target = idea.min_margin_pct if idea is not None else inputs.target_margin
    buyer = inputs.price * (1-inputs.discount/HUNDRED)
    seller = buyer if inputs.discount_kind == 'seller' else inputs.price
    base = {'seller_price': round_money(seller), 'buyer_price': round_money(buyer),
            'target_margin': target, 'waterfall': []}
    if not inputs.buyout:
        return CalculatorResult(**base, reason='При выкупе 0 % затраты на один выкуп определить нельзя')

    logistics = inputs.logistics * HUNDRED / inputs.buyout
    reverse = inputs.reverse_logistics * (HUNDRED-inputs.buyout) / inputs.buyout
    storage = inputs.storage * inputs.turnover_days / 30
    fixed = logistics + reverse + storage + inputs.packaging + inputs.fulfillment
    vat_rate = Decimal(inputs.vat) / (HUNDRED + inputs.vat)
    tax = rates[inputs.tax]
    variable = inputs.commission + inputs.ads + vat_rate*HUNDRED
    slope = 1-variable/HUNDRED
    unit_fixed = inputs.cost + fixed

    def tax_on(price, pre_tax):
        if inputs.tax == 'usn6':
            return price * (1-vat_rate) * tax
        return max(ZERO, pre_tax) * tax

    def minimum_price(goal):
        # For a nonnegative target and nonzero costs the profitable branch
        # also determines the price at which the contribution reaches zero.
        net_slope = slope
        net_fixed = unit_fixed
        if inputs.tax == 'usn6':
            net_slope -= (1-vat_rate)*tax
        elif inputs.tax in ('usn15', 'osno'):
            net_slope *= 1-tax
            net_fixed *= 1-tax
        denominator = net_slope-goal/HUNDRED
        if denominator > 0:
            return net_fixed/denominator
        if denominator == 0 and net_fixed == 0:
            return ZERO
        return None

    def maximum_discount(goal, *, require_margin=False):
        if goal is None or inputs.price <= 0:
            return None
        minimum = minimum_price(goal)
        if minimum is None or minimum > inputs.price:
            return None
        # A marketplace-funded discount leaves the seller price intact; the answer is then the seller's own room for a discount.
        discount = min(HUNDRED, (1-minimum/inputs.price)*HUNDRED).quantize(CENT, rounding=ROUND_DOWN)
        # At a zero effective selling price margin is undefined.
        return HUNDRED-CENT if require_margin and discount == HUNDRED else discount

    pre_tax, _ = contribution(seller, inputs.cost, marketplace_expenses(seller, variable, fixed))
    tax_amount = tax_on(seller, pre_tax)
    expenses = marketplace_expenses(seller, variable, fixed) + tax_amount
    profit, margin = contribution(seller, inputs.cost, expenses)
    invested = inputs.cost + expenses
    minimum = minimum_price(ZERO)
    waterfall = [('price', inputs.price), ('discount', seller-inputs.price), ('cost', -inputs.cost),
                 ('packaging', -inputs.packaging), ('commission', -seller*inputs.commission/HUNDRED),
                 ('logistics', -logistics), ('storage', -storage), ('reverse_logistics', -reverse),
                 ('ads', -seller*inputs.ads/HUNDRED), ('fulfillment', -inputs.fulfillment),
                 ('vat', -seller*vat_rate), ('tax', -tax_amount)]
    # Each rounded bar is a difference of rounded running balances. The
    # waterfall ends at the same cent as the separately displayed profit.
    running, lines = ZERO, []
    for key, amount in waterfall:
        next_total = running + amount
        lines.append(WaterfallLine(key=key, amount=round_money(next_total)-round_money(running)))
        running = next_total
    # Equivalent decimal expressions may differ at the last context digit.
    lines[-1].amount += round_money(profit)-sum(line.amount for line in lines)
    return CalculatorResult(**{**base, 'waterfall': lines}, profit=round_money(profit),
        margin=round_money(margin) if margin is not None else None,
        roi=round_money(profit*HUNDRED/invested) if invested else None,
        break_even_price=minimum.quantize(CENT, rounding=ROUND_CEILING) if minimum is not None else None,
        max_discount=maximum_discount(ZERO), max_target_discount=maximum_discount(target, require_margin=True),
        reason='При нулевой цене маржа не определяется' if not seller else None)


def get_idea(db, user, identity):
    idea = db.scalar(select(Idea).where(Idea.tenant_id == user['tenant_id'], Idea.id == identity))
    if idea is None:
        raise HTTPException(404, 'Идея не найдена')
    return idea


def assumptions(db, user, category, provider, idea=None):
    category = category or (idea.category if idea is not None else '')
    tenant, end = user['tenant_id'], today()-timedelta(days=1)
    result = dict(category=category, commission=None, logistics=None, fulfillment=None,
                  turnover_days=calc_settings.get(db, tenant, 'unit.turnover_days'),
                  buyout=calc_settings.get(db, tenant, 'unit.buyout_pct'),
                  target_margin=idea.min_margin_pct if idea is not None else None)
    if not category:
        return result
    ids = select(SKU.id).where(SKU.tenant_id == tenant, SKU.category == category)
    start = end-timedelta(days=calc_settings.get(db, tenant, 'unit.facts_days') - 1)
    query = select(Fact).where(Fact.tenant_id == tenant, Fact.grain == 'offer',
                              Fact.sku_id.in_(ids), Fact.day.between(start, end))
    if provider != 'all':
        query = query.where(Fact.provider == provider)
    totals = {'commission': [ZERO, ZERO], 'logistics': [ZERO, ZERO]}
    for row in db.scalars(query):
        for key, basis in (('commission', 'revenue'), ('logistics', 'units')):
            if complete(row, key) and complete(row, basis) and getattr(row, basis) > 0:
                totals[key][0] += getattr(row, key)
                totals[key][1] += getattr(row, basis)
    for key, (cost, basis) in totals.items():
        if basis > 0 and cost >= 0:
            value = round_money(cost*(HUNDRED if key == 'commission' else 1)/basis)
            if value <= (HUNDRED if key == 'commission' else 1000000000):
                result[key] = dict(value=value, source=f'Финансовые факты · {category} · {start:%d.%m.%Y}–{end:%d.%m.%Y}')
    norms = {}
    for row in db.scalars(select(FFNorm).where(FFNorm.tenant_id == tenant, FFNorm.sku_id.in_(ids),
        FFNorm.month <= end).order_by(FFNorm.month.desc(), FFNorm.created_at.desc(), FFNorm.id.desc())):
        norms.setdefault(row.sku_id, row)
    valid = [row for row in norms.values() if row.normative is not None and row.normative >= 0]
    if valid:
        result['fulfillment'] = dict(value=round_money(sum(row.normative for row in valid)/len(valid)),
            source=f'!ЮНИТ ОБЩИЙ · нормы ФФ · {category} · {len(valid)} SKU')
    return result


def receipt(row):
    return {'id': row.id, 'created_at': row.created_at, **row.snapshot}


def history(db, user, idea, offset=0):
    query = select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == KIND,
                                Record.snapshot['idea_id'].as_string() == idea.id)
    return [receipt(row) for row in db.scalars(query.order_by(Record.created_at.desc(), Record.id.desc()).offset(offset).limit(50))]


def save(db, user, idea, body):
    tenant = user['tenant_id']
    key = str(uuid5(NAMESPACE_URL, f'{KIND}:{idea.id}:{body.request_key}'))
    inputs = body.inputs.model_dump(mode='json')
    fingerprint = digest(inputs)
    query = select(Record).where(Record.tenant_id == tenant, Record.request_key == key, Record.kind == KIND)
    row = db.scalar(query)
    if row is None:
        result = calculate(body.inputs, idea=idea, rates=tax_rates(db, tenant)).model_dump(mode='json')
        snapshot = {'idea_id': idea.id, 'inputs': inputs, 'result': result}
        row = Record(tenant_id=tenant, kind=KIND, request_key=key, request_hash=fingerprint,
                     fingerprint=digest(snapshot), snapshot=snapshot, created_by=user['id'])
        try:
            db.add(row)
            db.flush()
            log(db, user, 'idea.unit_calculation_saved', {'idea_id': idea.id, 'calculation_id': row.id})
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.scalar(query)
            if row is None:
                raise
    if row.request_hash != fingerprint:
        raise HTTPException(409, 'Ключ запроса уже использован')
    return receipt(row)
