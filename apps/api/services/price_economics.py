"""Exact manual rate economics. No price changes, competitor or tariff API calls."""
from datetime import date
from decimal import Decimal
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
from ..security import permissions
from .audit import log
from .operations import claim,emit
from .pagination import utc
from .sku_matrix import digest

MAX_CENTS=999999999999999999
RATE_SCALE=10000
SYSTEMS={'wb','ozon'}
FIELDS=('version','enabled','fees_pct','ad_pct','logistics_per_unit','fee_source_ref','ad_source_ref','logistics_source_ref','cost_source_ref','effective_from','effective_until')


class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: StrictInt=Field(ge=0,le=2147483647)
    enabled: StrictBool=False
    fees_pct: Decimal=Field(ge=0,le=100,max_digits=8,decimal_places=4)
    ad_pct: Decimal=Field(ge=0,le=100,max_digits=8,decimal_places=4)
    logistics_per_unit: Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    fee_source_ref: str=Field(min_length=3,max_length=500)
    ad_source_ref: str=Field(min_length=3,max_length=500)
    logistics_source_ref: str=Field(min_length=3,max_length=500)
    cost_source_ref: str=Field(min_length=3,max_length=500)
    effective_from: date
    effective_until: date | None=None

    @field_validator('fees_pct','ad_pct','logistics_per_unit',mode='before')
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
    if system not in SYSTEMS:raise HTTPException(422,'Выберите WB или Ozon')


def policy_query(tenant,sku,system):return select(PriceEconomicsPolicy).where(PriceEconomicsPolicy.tenant_id==tenant,PriceEconomicsPolicy.sku_id==sku,PriceEconomicsPolicy.system==system)


def policy_data(row):
    result={key:getattr(row,key) for key in FIELDS}
    for key in ('fees_pct','ad_pct'):result[key]=format(result[key],'.4f')
    result['logistics_per_unit']=format(result['logistics_per_unit'],'.2f')
    for key in ('effective_from','effective_until'):result[key]=result[key].isoformat() if result[key] else None
    return {**result,'system':row.system,'currency':'RUB','verification':'manual_unverified','cost_basis':'registered_SKU_cost_not_ERP_or_lot'}


def set_policy(db,user,sku_id,system,body):
    allowed(user,'finance.write');platform(system)
    if db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update()):raise HTTPException(404,'Товар не найден')
    row=db.scalar(policy_query(user['tenant_id'],sku_id,system).with_for_update().execution_options(populate_existing=True))
    if body.enabled or (row and row.enabled):allowed(user,'automation.write')
    if row:
        claim(db,row,body.version)
        for key,value in body.model_dump(exclude={'version'}).items():setattr(row,key,value)
    else:
        if body.version!=0:raise HTTPException(409,'Настройка ещё не создана; нужна версия 0')
        row=PriceEconomicsPolicy(tenant_id=user['tenant_id'],sku_id=sku_id,system=system,**body.model_dump(exclude={'version'}));db.add(row)
    db.flush();log(db,user,'price_economics.policy_updated',{'sku_id':sku_id,'system':system,'version':row.version,'enabled':row.enabled})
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


def economics_inputs(sku, policy, business_date):
    if sku['status']=='archived':return 'sku_archived',None
    if policy is None:return 'missing_economics_policy',None
    if business_date<date.fromisoformat(policy['effective_from']):return 'rates_not_effective_yet',None
    if policy['effective_until'] and business_date>date.fromisoformat(policy['effective_until']):return 'rates_expired',None
    return None, (
        integer(sku['cost'],100,MAX_CENTS), integer(policy['logistics_per_unit'],100,MAX_CENTS),
        integer(policy['fees_pct'],RATE_SCALE,100*RATE_SCALE), integer(policy['ad_pct'],RATE_SCALE,100*RATE_SCALE))


def margin_price(inputs, margin_pct):
    cost, logistics, fees, ads = inputs
    margin = integer(margin_pct, RATE_SCALE, 100*RATE_SCALE)
    denominator = 100*RATE_SCALE-fees-ads-margin
    if denominator <= 0:
        return 'nonpositive_margin_denominator', None
    numerator = (cost+logistics)*100*RATE_SCALE
    required = (numerator+denominator-1)//denominator
    if required > MAX_CENTS:
        return 'required_price_money_overflow', None
    return None, required


def margin_at_price(inputs, price):
    cost, logistics, fees, ads = inputs
    cents = integer(price, 100, MAX_CENTS)
    profit = Decimal(cents)*(1-Decimal(fees+ads)/(100*RATE_SCALE))-cost-logistics
    return profit/100, profit*100/cents


def calculate(snapshot,business_date,target_price=None):
    sku=snapshot['sku'];policy=snapshot['economics_policy'];thresholds=snapshot['product_thresholds']
    base={'currency':'RUB','unit_basis':'per_sold_unit','external_writes':0,'verification':'manual_rates_and_registered_cost_not_externally_verified',
        'formula':'(cost + logistics_per_unit) / (1 - (fees_pct + ad_pct + min_margin_pct) / 100)',
        'rounding':'minimum_price_up_to_whole_kopeck_integer_ratio','margin_basis':'profit_over_selling_price_before_unconfigured_taxes_storage_returns','business_date':business_date.isoformat()}
    def blocked(reason,**facts):return {**base,'state':'blocked','reason':reason,'recommended_price':None,**facts}
    reason,inputs=economics_inputs(sku,policy,business_date)
    if reason:return blocked(reason)
    if thresholds is None:return blocked('missing_product_thresholds')
    cost,logistics,_,_=inputs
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
        'minimum_margin_price':amount(required),'recommended_price':amount(recommended),'registered_cost':amount(cost),'logistics_per_unit':amount(logistics),
        'fees_pct':policy['fees_pct'],'ad_pct':policy['ad_pct'],'min_margin_pct':thresholds['min_margin_pct'],
        'price_floor':amount(floor),'price_ceiling':amount(ceiling),'current_price':amount(current),'step_limit_pct':thresholds['max_price_step_pct'],
        'price_selection':'manual_requested' if target_price is not None else 'minimum_feasible','approval_required':approval_required,'review_required':True,'economics_verified_externally':False}


def source(db,user,sku_id,system,lock=False,*,allow_marketplace=False):
    allowed(user,'finance.read')
    if not allow_marketplace or system != 'ym':platform(system)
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
    return {'business_timezone':zone,'sku':{'id':sku.id,'code':sku.code,'name':sku.name,'price':format(sku.price,'.2f'),'cost':format(sku.cost,'.2f'),'version':sku.version,'status':sku.status,'updated_at':utc(sku.updated_at).isoformat()},
        'system':system,'economics_policy':policy_data(policy) if policy else None,
        'product_thresholds':{**{key:format(getattr(thresholds,key),'.2f') for key in ('price_floor','price_ceiling','min_margin_pct','max_price_step_pct')},'id':thresholds.id,'updated_at':utc(thresholds.updated_at).isoformat(),'source':'manual_product_policy_actual_values_no_invented_version'} if thresholds else None}


def preview(db,user,sku_id,system,instant=None,lock=False,target_price=None):
    instant=utc(instant or now())
    snapshot=source(db,user,sku_id,system,lock)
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
