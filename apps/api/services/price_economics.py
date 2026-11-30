"""Exact manual rate economics. No price changes, competitor or tariff API calls."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator,model_validator
from sqlalchemy import select,text
from sqlalchemy.orm import load_only
from ..calendar_models import BusinessCalendar
from ..models import SKU,now
from ..price_economics_models import PriceEconomicsPolicy,PriceRecommendationEvidence
from ..workspace_models import ProductPolicy
from ..security import effective_roles, permissions
from .audit import log
from .operations import claim,emit
from .pagination import utc
from .sku_matrix import digest
from .product_cost_history import DatedCosts
from . import calc_settings, sku_economics_facts

MAX_CENTS=999999999999999999
RATE_SCALE=10000
COST_SCALE = 1_000_000
COST_PER_CENT = COST_SCALE // 100
SYSTEMS={'wb','ozon','ym'}
Provider = Literal['wb', 'ozon', 'ym']
RATE_FIELDS = {'fees_pct': 'commission', 'logistics_per_unit': 'logistics', 'ad_pct': 'ads', 'storage_per_unit': 'storage'}
FACT_KINDS = {'sku', 'category', 'marketplace'}
REASONS = {
    'sku_archived': 'Товар выведен из ассортимента',
    'missing_cost': 'Нет себестоимости',
    'missing_economics_policy': 'Нет ставок экономики по площадке за расчётный период',
    'rates_not_effective_yet': 'Ставки ещё не действуют',
    'rates_expired': 'Срок ставок истёк',
    'nonpositive_margin_denominator': 'Сумма ставок и целевой маржи должна быть меньше 100%',
    'required_price_money_overflow': 'Расчётная цена выше допустимого значения',
}
FIELDS=('version','enabled','fees_pct','ad_pct','logistics_per_unit','storage_per_unit','fact_source','fee_source_ref','ad_source_ref','logistics_source_ref','cost_source_ref','effective_from','effective_until')


class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: StrictInt=Field(ge=0,le=2147483647)
    enabled: StrictBool=False
    fees_pct: Decimal=Field(ge=0,le=100,max_digits=8,decimal_places=4)
    ad_pct: Decimal=Field(ge=0,le=100,max_digits=8,decimal_places=4)
    logistics_per_unit: Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    storage_per_unit: Decimal | None=Field(default=None,ge=0,max_digits=18,decimal_places=2)
    fee_source_ref: str=Field(min_length=3,max_length=500)
    ad_source_ref: str=Field(min_length=3,max_length=500)
    logistics_source_ref: str=Field(min_length=3,max_length=500)
    cost_source_ref: str=Field(min_length=3,max_length=500)
    effective_from: date
    effective_until: date | None=None

    @field_validator('fees_pct','ad_pct','logistics_per_unit','storage_per_unit',mode='before')
    @classmethod
    def exact(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Передавайте точные десятичные строки')
        return value

    @field_validator('fee_source_ref','ad_source_ref','logistics_source_ref','cost_source_ref')
    @classmethod
    def source(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите ручной источник значения')
        return value

    @model_validator(mode='after')
    def dates(self):
        if self.effective_until and self.effective_until<self.effective_from:raise ValueError('Конец периода раньше начала')
        return self


class PreviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    target_price: Decimal | None=Field(default=None,gt=0,max_digits=18,decimal_places=2)

    @field_validator('target_price',mode='before')
    @classmethod
    def exact(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Нужна точная цена')
        return value


class RecordInput(PreviewInput):
    policy_version: StrictInt=Field(ge=1,le=2147483647)
    preview_hash: str=Field(pattern=r'^[a-f0-9]{64}$')


def allowed(user,right):
    if right not in permissions(user):raise HTTPException(403,'Недостаточно прав')


def platform(system):
    if system not in SYSTEMS:raise HTTPException(422,'Выберите WB, Ozon или Яндекс Маркет')


def policy_query(tenant,sku,system):return select(PriceEconomicsPolicy).where(PriceEconomicsPolicy.tenant_id==tenant,PriceEconomicsPolicy.sku_id==sku,PriceEconomicsPolicy.system==system)


def policy_data(row):
    result={key:getattr(row,key) for key in FIELDS}
    for key in ('fees_pct','ad_pct'):result[key]=format(result[key],'.4f')
    for key in ('logistics_per_unit','storage_per_unit'):
        if result[key] is not None:result[key]=format(result[key],'.2f')
    if result['storage_per_unit'] is None:result.pop('storage_per_unit')
    if result['fact_source'] is None:result.pop('fact_source')
    for key in ('effective_from','effective_until'):result[key]=result[key].isoformat() if result[key] else None
    return {**result,'system':row.system,'currency':'RUB','verification':'facts_saved_as_policy' if row.fact_source else 'manual_unverified','cost_basis':'registered_SKU_cost_not_ERP_or_lot'}


def set_policy(db,user,sku_id,system,body,*,fact_source=None):
    allowed(user,'finance.write');platform(system)
    if db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update()):raise HTTPException(404,'Товар не найден')
    row=db.scalar(policy_query(user['tenant_id'],sku_id,system).with_for_update().execution_options(populate_existing=True))
    if body.enabled or (row and row.enabled):allowed(user,'automation.write')
    if row:
        claim(db,row,body.version)
        row.fact_source=fact_source
        for key,value in body.model_dump(exclude={'version'}).items():setattr(row,key,value)
    else:
        if body.version!=0:raise HTTPException(409,'Настройка ещё не создана; нужна версия 0')
        row=PriceEconomicsPolicy(tenant_id=user['tenant_id'],sku_id=sku_id,system=system,fact_source=fact_source,**body.model_dump(exclude={'version'}));db.add(row)
    db.flush();log(db,user,'price_economics.policy_updated',{'sku_id':sku_id,'system':system,'version':row.version,'enabled':row.enabled,**({'fact_source':fact_source} if fact_source else {})})
    return row


def integer(value,scale,maximum):
    if isinstance(value,(float,bool)):raise HTTPException(422,'Нужна точная десятичная величина')
    try:value=Decimal(value)
    except (TypeError,ValueError,ArithmeticError):raise HTTPException(422,'Некорректная величина') from None
    if not value.is_finite():raise HTTPException(422,'Нужна конечная величина')
    scaled=value*scale
    if value<0 or scaled!=scaled.to_integral_value() or scaled>maximum:raise HTTPException(422,'Величина вне точного допустимого диапазона')
    return int(scaled)


def amount(cents):return f'{cents//100}.{cents%100:02d}'


class RateOrigin(BaseModel):
    kind: Literal['policy', 'sku', 'category', 'marketplace', 'cost_version', 'registered_cost']
    label: str
    since: date | None = None
    until: date | None = None
    reference: str | None = None


class RateValue(BaseModel):
    value: Decimal
    source: RateOrigin


class ResolvedRates(BaseModel):
    sku_id: str
    code: str
    name: str
    provider: Provider
    source: RateOrigin | None = None
    fees_pct: RateValue | None = None
    logistics_per_unit: RateValue | None = None
    ad_pct: RateValue | None = None
    storage_per_unit: RateValue | None = None
    cost: RateValue | None = None
    reason: str | None = None
    freeze_token: str | None = None


def current_cost(costs, sku, day):
    value, known, baseline = costs.basis(sku, day)
    if value is None or value <= 0:
        return None
    if known:
        row = known[-1]
        if row.currency != 'RUB':
            return None
        next_date = next((version.effective_on for version in costs.rows[sku.id] if version.effective_on > day), None)
        origin = RateOrigin(kind='cost_version', label=f'Себестоимость, версия {row.version}',
                            since=row.effective_on, until=next_date - timedelta(days=1) if next_date else None,
                            reference=row.id)
    else:
        first = costs.rows.get(sku.id)
        origin = RateOrigin(kind='registered_cost', label='Себестоимость из реестра',
                            until=first[0].effective_on - timedelta(days=1) if first and baseline is not None else None)
    precision = max(2, -value.normalize().as_tuple().exponent)
    return RateValue(value=Decimal(format(value, f'.{precision}f')), source=origin)


class RateContext:
    """Request-local source data shared by a page or a batch of SKU calculations."""

    def __init__(self, db, tenant, at, skus=(), *, lock=False):
        self.db, self.tenant = db, tenant
        self.zone = db.scalar(select(BusinessCalendar.timezone).where(BusinessCalendar.tenant_id == tenant)) or 'Europe/Moscow'
        try:
            self.day = utc(at).astimezone(ZoneInfo(self.zone)).date()
        except ZoneInfoNotFoundError:
            raise HTTPException(422, 'Проверьте часовой пояс рабочего календаря') from None
        self.fact_window = sku_economics_facts.window(db, tenant, self.day)
        self.facts = {}
        self.costs_loaded = set()
        if skus:
            self.load(skus, lock=lock)

    def load(self, skus, *, lock=False):
        identities = [sku.id for sku in skus]
        self.costs_loaded = set(identities)
        self.costs = DatedCosts(self.db, self.tenant, identities, for_returns=False)
        query = select(PriceEconomicsPolicy).where(PriceEconomicsPolicy.tenant_id == self.tenant,
                                                 PriceEconomicsPolicy.sku_id.in_(identities))
        self.policies = {(row.sku_id, row.system): row for row in self.db.scalars(
            (query.order_by(PriceEconomicsPolicy.sku_id, PriceEconomicsPolicy.system).with_for_update()
             if lock else query).execution_options(populate_existing=True))}

    def rate_facts(self, provider):
        if provider not in self.facts:
            since, until = self.fact_window
            self.facts[provider] = (since, until, sku_economics_facts.for_price_rates(self.db, self.tenant, provider, since, until))
        return self.facts[provider]


def resolve_rates(context, sku, provider):
    """Effective manual policy, sufficiently sampled SKU, category, marketplace."""
    result = ResolvedRates(sku_id=sku.id, code=sku.code, name=sku.name, provider=provider,
                           cost=current_cost(context.costs, sku, context.day))
    if sku.status == 'archived':
        result.reason = REASONS['sku_archived']
        return result
    policy = context.policies.get((sku.id, provider))
    if policy and policy.enabled and policy.effective_from <= context.day and (
        policy.effective_until is None or context.day <= policy.effective_until
    ):
        result.source = RateOrigin(kind='policy', label='Политика', since=policy.effective_from,
                                   until=policy.effective_until, reference=f'{policy.id}:{policy.version}')
        refs = {'fees_pct': policy.fee_source_ref, 'logistics_per_unit': policy.logistics_source_ref,
                'ad_pct': policy.ad_source_ref}
        for key in RATE_FIELDS:
            value = getattr(policy, key)
            if value is not None:
                origin = result.source.model_copy(update={'reference': refs.get(key) or result.source.reference})
                setattr(result, key, RateValue(value=value, source=origin))
    else:
        since, until, (skus, categories, total) = context.rate_facts(provider)
        date_label = f'{since:%d.%m}–{until:%d.%m}'
        candidates = (
            ('sku', f'Факты SKU {date_label}', skus.get(sku.id)),
            ('category', f'Среднее категории «{sku.category}»', categories.get(sku.category) if sku.category else None),
            ('marketplace', 'Среднее площадки', total),
        )
        for kind, label, group in candidates:
            if group is None or (kind == 'sku' and group.buyouts < calc_settings.get(context.db, context.tenant, 'unit.min_sku_buyouts')):
                continue
            rates = group.rates()
            if not {'commission', 'logistics', 'ads'} <= rates.keys():
                continue
            result.source = RateOrigin(kind=kind, label=label, since=since, until=until)
            for key, metric in RATE_FIELDS.items():
                if metric in rates:
                    setattr(result, key, RateValue(value=rates[metric], source=result.source))
            break
    if result.cost is None:
        result.reason = REASONS['missing_cost']
    elif result.source is None:
        result.reason = REASONS['missing_economics_policy']
    elif result.source.kind in FACT_KINDS:
        result.freeze_token = digest({'day': context.day.isoformat(), 'policy_version': policy.version if policy else 0,
                                      'rates': result.model_dump(mode='json', exclude={'freeze_token', 'name', 'code'})})
    return result


def rates_access(user, *, write=False):
    allowed(user, 'price_economics.write' if write else 'price_economics.read')
    if write:
        if not effective_roles(user) & {'head', 'admin'}:
            raise HTTPException(403, 'Фиксировать ставки может руководитель или администратор')
        allowed(user, 'finance.write')
        allowed(user, 'automation.write')


def rates_page(db, user, *, sku_id=None, provider=None, missing=False, after='', search='', limit=30):
    rates_access(user)
    tenant = user['tenant_id']
    query = select(SKU).where(SKU.tenant_id == tenant)
    providers = (provider,) if provider else ('wb', 'ozon', 'ym')
    context = RateContext(db, tenant, now())
    if sku_id:
        sku = db.scalar(query.where(SKU.id == sku_id))
        if sku is None:
            raise HTTPException(404, 'Товар не найден в вашей организации')
        context.load([sku])
        return [resolve_rates(context, sku, key) for key in providers], None, context.fact_window

    query = query.where(SKU.status != 'archived').order_by(SKU.id)
    if search:
        query = query.where(SKU.name.icontains(search, autoescape=True) | SKU.code.icontains(search, autoescape=True))
    items, shown = [], 0
    while skus := list(db.scalars(query.where(SKU.id > after).limit(limit + 1))):
        context.load(skus)
        for sku in skus:
            rows = [resolve_rates(context, sku, key) for key in providers]
            if missing:
                rows = [row for row in rows if row.reason]
            if rows:
                if shown == limit:
                    return items, after, context.fact_window
                items.extend(rows)
                shown += 1
            after = sku.id
        if len(skus) <= limit:
            break
    return items, None, context.fact_window


def can_freeze(user):
    return bool(effective_roles(user) & {'head', 'admin'} and
                {'price_economics.write', 'finance.write', 'automation.write'} <= permissions(user))


def freeze_rates(db, user, items):
    rates_access(user, write=True)
    tenant = user['tenant_id']
    ids = {item.sku_id for item in items}
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    skus = {sku.id: sku for sku in db.scalars(select(SKU).where(
        SKU.tenant_id == tenant, SKU.id.in_(ids)).order_by(SKU.id).with_for_update().execution_options(populate_existing=True))}
    if skus.keys() != ids:
        raise HTTPException(404, 'Товар не найден в вашей организации')
    context = RateContext(db, tenant, now(), list(skus.values()), lock=True)
    prepared = []
    for item in sorted(items, key=lambda item: (item.sku_id, item.provider)):
        rates = resolve_rates(context, skus[item.sku_id], item.provider)
        if rates.freeze_token != item.freeze_token:
            raise HTTPException(409, 'Ставки или себестоимость изменились. Обновите данные и повторите выбор')
        existing = context.policies.get((item.sku_id, item.provider))
        reference = source_label(rates.source)
        body = PolicyInput(version=existing.version if existing else 0, enabled=True, effective_from=context.day,
            fees_pct=rates.fees_pct.value, logistics_per_unit=rates.logistics_per_unit.value, ad_pct=rates.ad_pct.value,
            storage_per_unit=rates.storage_per_unit.value if rates.storage_per_unit else None, fee_source_ref=reference,
            logistics_source_ref=reference, ad_source_ref=reference, cost_source_ref=rates.cost.source.label)
        prepared.append((item, rates, body))
    saved = []
    for item, rates, body in prepared:
        row = set_policy(db, user, item.sku_id, item.provider, body, fact_source=rates.source.model_dump(mode='json'))
        context.policies[item.sku_id, item.provider] = row
        saved.append(resolve_rates(context, skus[item.sku_id], item.provider))
    db.commit()
    return saved


def resolved_inputs(rates, *, factor=1):
    if rates.reason:
        return None
    return (integer(rates.cost.value, COST_SCALE, MAX_CENTS * COST_PER_CENT) * factor,
            integer(rates.logistics_per_unit.value, 100, MAX_CENTS),
            integer(rates.fees_pct.value, RATE_SCALE, 100 * RATE_SCALE),
            integer(rates.ad_pct.value, RATE_SCALE, 100 * RATE_SCALE),
            integer(rates.storage_per_unit.value, 100, MAX_CENTS) if rates.storage_per_unit else 0)


def source_label(source):
    if source is None:
        return None
    label = 'Факты SKU' if source.kind == 'sku' else source.label
    if source.since and source.until:
        return f'{label} · {source.since:%d.%m.%Y}–{source.until:%d.%m.%Y}'
    if source.since:
        return f'{label} · с {source.since:%d.%m.%Y}'
    if source.until:
        return f'{label} · до {source.until:%d.%m.%Y}'
    return label


def economics_inputs(sku, policy, business_date):
    if sku['status']=='archived':return 'sku_archived',None
    if sku['cost'] is None:return 'missing_cost',None
    if policy is None:return 'missing_economics_policy',None
    if business_date<date.fromisoformat(policy['effective_from']):return 'rates_not_effective_yet',None
    if policy['effective_until'] and business_date>date.fromisoformat(policy['effective_until']):return 'rates_expired',None
    return None, (
        integer(sku['cost'],COST_SCALE,MAX_CENTS*COST_PER_CENT), integer(policy['logistics_per_unit'],100,MAX_CENTS),
        integer(policy['fees_pct'],RATE_SCALE,100*RATE_SCALE), integer(policy['ad_pct'],RATE_SCALE,100*RATE_SCALE),
        integer(policy.get('storage_per_unit', 0),100,MAX_CENTS))


def margin_price(inputs, margin_pct):
    cost, logistics, fees, ads, storage = inputs
    margin = integer(margin_pct, RATE_SCALE, 100*RATE_SCALE)
    denominator = 100*RATE_SCALE-fees-ads-margin
    if denominator <= 0:
        return 'nonpositive_margin_denominator', None
    numerator = (cost + (logistics + storage) * COST_PER_CENT) * 100 * RATE_SCALE
    denominator *= COST_PER_CENT
    required = (numerator+denominator-1)//denominator
    if required > MAX_CENTS:
        return 'required_price_money_overflow', None
    return None, required


def margin_at_price(inputs, price):
    cost, logistics, fees, ads, storage = inputs
    cents = integer(price, 100, MAX_CENTS)
    revenue = Decimal(cents) / 100
    profit = revenue * (1 - Decimal(fees + ads) / (100 * RATE_SCALE)) - Decimal(cost) / COST_SCALE - Decimal(logistics + storage) / 100
    return profit, profit * 100 / revenue


def calculate(snapshot,business_date,target_price=None):
    sku=snapshot['sku'];policy=snapshot['economics_policy'];thresholds=snapshot['product_thresholds']
    base={'currency':'RUB','unit_basis':'per_sold_unit','external_writes':0,'verification':'manual_rates_and_registered_cost_not_externally_verified',
        'formula':'(cost + logistics_per_unit) / (1 - (fees_pct + ad_pct + min_margin_pct) / 100)',
        'rounding':'minimum_price_up_to_whole_kopeck_integer_ratio','margin_basis':'profit_over_selling_price_before_unconfigured_taxes_storage_returns','business_date':business_date.isoformat()}
    def blocked(reason,**facts):return {**base,'state':'blocked','reason':reason,'recommended_price':None,**facts}
    reason,inputs=economics_inputs(sku,policy,business_date)
    if reason:return blocked(reason)
    if thresholds is None:return blocked('missing_product_thresholds')
    _,logistics,_,_,storage=inputs
    if storage:
        base.update(formula='(cost + logistics_per_unit + storage_per_unit) / (1 - (fees_pct + ad_pct + min_margin_pct) / 100)',
                    margin_basis='profit_over_selling_price_before_unconfigured_taxes_and_returns', storage_per_unit=amount(storage))
    reason,required=margin_price(inputs,thresholds['min_margin_pct'])
    if reason:return blocked(reason)
    floor=integer(thresholds['price_floor'],100,MAX_CENTS);ceiling=integer(thresholds['price_ceiling'],100,MAX_CENTS)
    if floor>ceiling or floor==0:return blocked('invalid_product_corridor')
    if required>ceiling:return blocked('minimum_margin_price_above_ceiling',minimum_margin_price=amount(required),price_ceiling=amount(ceiling))
    recommended=max(floor,required)
    if target_price is not None:
        requested=integer(target_price,100,MAX_CENTS)
        if not floor<=requested<=ceiling:return blocked('requested_price_outside_corridor',minimum_margin_price=amount(required))
        if requested<required:return blocked('requested_price_below_minimum_margin',minimum_margin_price=amount(required))
        recommended=requested
    current=integer(sku['price'],100,MAX_CENTS)
    step=integer(thresholds['max_price_step_pct'],RATE_SCALE,100*RATE_SCALE)
    approval_required=current==0 or abs(recommended-current)*100*RATE_SCALE>current*step
    state='unchanged' if current==recommended else ('approval_required' if approval_required else 'recommendation')
    return {**base,'state':state,'reason':'price_unchanged' if state=='unchanged' else ('change_exceeds_step' if approval_required else 'margin_floor_inside_corridor'),
        'minimum_margin_price':amount(required),'recommended_price':amount(recommended),'registered_cost':sku['cost'],'logistics_per_unit':amount(logistics),
        'fees_pct':policy['fees_pct'],'ad_pct':policy['ad_pct'],'min_margin_pct':thresholds['min_margin_pct'],
        'price_floor':amount(floor),'price_ceiling':amount(ceiling),'current_price':amount(current),'step_limit_pct':thresholds['max_price_step_pct'],
        'price_selection':'manual_requested' if target_price is not None else 'minimum_feasible','approval_required':approval_required,'review_required':True,'economics_verified_externally':False}


def source(db,user,sku_id,system,lock=False,*,instant=None):
    allowed(user,'finance.read')
    platform(system)
    tenant=user['tenant_id']
    if lock and db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    sq=select(SKU).options(load_only(SKU.id,SKU.code,SKU.name,SKU.price,SKU.cost,SKU.version,SKU.status,SKU.updated_at,raiseload=True)).where(SKU.tenant_id==tenant,SKU.id==sku_id).execution_options(populate_existing=True)
    sku=db.scalar(sq.with_for_update() if lock else sq)
    if sku is None:raise HTTPException(404,'Товар не найден в вашей организации')
    pq=policy_query(tenant,sku_id,system).execution_options(populate_existing=True)
    policy=db.scalar(pq.with_for_update() if lock else pq)
    tq=select(ProductPolicy).options(load_only(ProductPolicy.id,ProductPolicy.price_floor,ProductPolicy.price_ceiling,ProductPolicy.min_margin_pct,ProductPolicy.max_price_step_pct,ProductPolicy.updated_at,raiseload=True)).where(ProductPolicy.tenant_id==tenant,ProductPolicy.sku_id==sku_id).execution_options(populate_existing=True)
    thresholds=db.scalar(tq.with_for_update() if lock else tq)
    cq=select(BusinessCalendar.timezone).where(BusinessCalendar.tenant_id==tenant)
    zone=db.scalar(cq.with_for_update() if lock else cq) or 'Europe/Moscow'
    try:
        day = utc(instant or now()).astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError:
        raise HTTPException(422, 'Проверьте часовой пояс рабочего календаря') from None
    cost = current_cost(DatedCosts(db, tenant, [sku_id], for_returns=False), sku, day)
    return {'business_timezone':zone,'sku':{'id':sku.id,'code':sku.code,'name':sku.name,'price':format(sku.price,'.2f'),'cost':format(cost.value,'f') if cost else None,'version':sku.version,'status':sku.status,'updated_at':utc(sku.updated_at).isoformat()},
        'system':system,'economics_policy':policy_data(policy) if policy else None,
        **({'cost_source': cost.source.model_dump(mode='json')} if cost and cost.source.kind == 'cost_version' else {}),
        'product_thresholds':{**{key:format(getattr(thresholds,key),'.2f') for key in ('price_floor','price_ceiling','min_margin_pct','max_price_step_pct')},'id':thresholds.id,'updated_at':utc(thresholds.updated_at).isoformat(),'source':'manual_product_policy_actual_values_no_invented_version'} if thresholds else None}


def preview(db,user,sku_id,system,instant=None,lock=False,target_price=None):
    instant=utc(instant or now())
    snapshot=source(db,user,sku_id,system,lock,instant=instant)
    zone=snapshot['business_timezone']
    try:day=instant.astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError:raise HTTPException(422,'Проверьте часовой пояс рабочего календаря') from None
    snapshot['requested_price']=amount(integer(target_price,100,MAX_CENTS)) if target_price is not None else None
    result=calculate(snapshot,day,target_price);source_hash=digest(snapshot)
    return {'source_snapshot':snapshot,'source_hash':source_hash,'result':result,'business_date':day.isoformat(),'timezone':zone,
        'preview_hash':digest({'source_hash':source_hash,'business_date':day.isoformat(),'timezone':zone,'result':result}),
        'dry_run':True,'external_writes':0,'as_of':instant.isoformat()}


def record(db,user,sku_id,system,body,instant=None):
    allowed(user,'finance.write')
    if db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE price_economics_policies SET id=id WHERE 0=1'))
    value=preview(db,user,sku_id,system,instant,True,body.target_price);policy=value['source_snapshot']['economics_policy']
    if policy is None or not policy['enabled']:raise HTTPException(409,'Сначала явно включите внутреннюю проверку экономики SKU/площадки')
    if policy['version']!=body.policy_version or value['preview_hash']!=body.preview_hash:raise HTTPException(409,'Экономика или источники изменились; повторите предпросмотр')
    day=date.fromisoformat(value['business_date'])
    prior=db.scalar(select(PriceRecommendationEvidence).where(PriceRecommendationEvidence.tenant_id==user['tenant_id'],PriceRecommendationEvidence.sku_id==sku_id,
        PriceRecommendationEvidence.system==system,PriceRecommendationEvidence.business_date==day,PriceRecommendationEvidence.policy_version==policy['version'],PriceRecommendationEvidence.source_hash==value['source_hash']))
    if prior:return prior,True
    row=PriceRecommendationEvidence(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,system=system,policy_version=policy['version'],business_date=day,
        source_hash=value['source_hash'],preview_hash=value['preview_hash'],source_snapshot=value['source_snapshot'],result=value['result'],state=value['result']['state'],actor=user['id'])
    db.add(row);db.flush();log(db,user,'price_economics.recommendation_recorded',{'evidence_id':row.id,'sku_id':sku_id,'system':system,'state':row.state,'source_hash':row.source_hash})
    emit(db,user['tenant_id'],'price_economics.recommendation_recorded',{'evidence_id':row.id,'sku_id':sku_id,'system':system})
    return row,False


def present(db,user,row):
    allowed(user,'finance.read')
    if row.tenant_id!=user['tenant_id']:raise HTTPException(404,'Расчёт не найден в вашей организации')
    try:
        value=preview(db,user,row.sku_id,row.system,target_price=row.source_snapshot.get('requested_price'))
        policy=value['source_snapshot']['economics_policy']
        source_current=bool(policy and policy['enabled'] and policy['version']==row.policy_version and value['source_hash']==row.source_hash and value['preview_hash']==row.preview_hash and value['business_date']==row.business_date.isoformat())
    except HTTPException as error:
        if error.status_code!=404:raise
        source_current=False
    return {'id':row.id,'sku_id':row.sku_id,'system':row.system,'business_date':row.business_date,'policy_version':row.policy_version,'source_snapshot':row.source_snapshot,
        'result':row.result,'preview_hash':row.preview_hash,'source_hash':row.source_hash,'source_current':source_current,'actor':row.actor,'created_at':row.created_at,'external_writes':0}
