"""Read-only procurement scenarios. No order, audit or stock mutations."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Literal
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

from ..models import SKU, now
from ..calendar_models import BusinessCalendar
from ..security import db_session, require
from ..workspace_models import ProductPolicy, PurchaseOrder, Receipt, SalesDay, Supplier
from ..services.inventory import stock_summary
from ..services import calc_settings, seasonal_planning
from ..services import scoped_forecast, scoped_planning
from ..services import scoped_demand_options
from .paged_lists import clean_search
from ..services.pagination import utc
from ..services.operations import forecast, money, owned, recommend_quantity

router = APIRouter(prefix='/planning', tags=['planning'])


class MonthlyProfile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    factors:list[Decimal]=Field(min_length=12,max_length=12)
    source:str=Field(min_length=3,max_length=500)
    version:StrictInt=Field(ge=1,le=2147483647)
    effective_from:date
    effective_until:date
    @field_validator('factors',mode='before')
    @classmethod
    def exact_factors(cls,values):
        if not isinstance(values,list) or any(isinstance(value,(float,bool)) for value in values):raise ValueError('Нужны 12 точных десятичных коэффициентов')
        return values
    @model_validator(mode='after')
    def valid(self):
        from ..services.seasonal_forecast import validate_manual
        self.source=self.source.strip()
        validate_manual(seasonal_planning.manual_profile(self.model_dump(mode='json')))
        return self


class DemandScope(BaseModel):
    model_config=ConfigDict(extra='forbid')
    channel:Literal['WB','Ozon']|None=None
    manual_account_label:str|None=Field(default=None,min_length=1,max_length=100)
    @model_validator(mode='after')
    def valid(self):
        scoped_forecast.validate_scope(scoped_forecast.Scope(self.channel,self.manual_account_label))
        return self


class Scenario(BaseModel):
    sku_id: str = Field(min_length=1, max_length=100)
    sku_version:StrictInt|None=Field(default=None,ge=1,le=2147483647)
    forecast_mode:Literal['baseline','seasonal']='baseline'
    manual_monthly_profile:MonthlyProfile|None=None
    demand_scope:DemandScope|None=None
    supplier_id: str | None = Field(default=None, max_length=100)
    season: Decimal = Field(default=Decimal('1'), ge=Decimal('0.1'), le=Decimal('5'), max_digits=5, decimal_places=3)
    manual_daily: Decimal | None = Field(default=None, ge=0, le=1000000, max_digits=12, decimal_places=3)
    correction_reason: str = Field(default='', max_length=1000)
    lead_days: int | None = Field(default=None, ge=1, le=365)
    moq: int | None = Field(default=None, ge=1, le=1000000)
    pack_size: int | None = Field(default=None, ge=1, le=1000000)
    in_transit: int | None = Field(default=None, ge=0, le=10000000)

    @model_validator(mode='after')
    def correction_requires_reason(self):
        if self.manual_daily is not None and len(self.correction_reason.strip()) < 3:
            raise ValueError('Для ручной корректировки укажите причину')
        if self.forecast_mode=='seasonal' and self.season!=1:raise ValueError('В сезонном режиме скалярный коэффициент должен быть 1')
        if self.forecast_mode=='baseline' and self.manual_monthly_profile is not None:raise ValueError('Месячный профиль относится только к сезонному режиму')
        return self


@router.get('/options')
def options(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return [{'id': s.id, 'name': s.name, 'lead_days': s.lead_days, 'moq': s.moq, 'pack_size': s.pack_size, 'status': s.status}
            for s in db.scalars(select(Supplier).where(Supplier.tenant_id == user['tenant_id']).order_by(Supplier.name))]


@router.get('/demand-options')
def demand_options(response:Response,sku_id:str=Query(min_length=1,max_length=100),
        forecast_mode:Literal['baseline','seasonal']='baseline',channel:Literal['WB','Ozon']|None=None,
        q:str|None=Query(None,min_length=1,max_length=120),limit:int=Query(25,ge=1,le=100),
        cursor:str|None=Query(None,max_length=2048),user=Depends(require('procurement.read')),db=Depends(db_session)):
    exists=db.scalar(select(SKU.id).where(SKU.id==sku_id,SKU.tenant_id==user['tenant_id']))
    if exists is None:raise HTTPException(404,'Товар не найден')
    q=clean_search(q);zone=scoped_planning.calendar_zone(db,user['tenant_id']);instant=utc(now())
    try:today=instant.astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError:raise HTTPException(422,'Проверьте часовой пояс рабочего календаря') from None
    response.headers['Cache-Control']='no-store'
    return scoped_demand_options.options(db,user,sku_id,forecast_mode,channel,q,limit,cursor,instant,zone,today)


def aggregate(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row.day].append(row)
    # Partial channel stockouts censor total demand: exclude the entire day.
    return [SimpleNamespace(day=day, units=sum(r.units for r in group), stock=int(all(r.stock > 0 for r in group)))
            for day, group in sorted(groups.items())]


def backtest(days, training_days=seasonal_planning.model.TRAINING_DAYS):
    observed = [d for d in days if d.stock > 0]
    if len(observed) < 28:
        return {'available': False, 'reason': 'Нужно 28 доступных дней: 14 для обучения и 14 для проверки', 'sample_count': 0, 'mape_sample_count': 0, 'mae': None, 'mape_pct': None, 'rows': []}
    errors, relative, result = [], [], []
    for actual in observed[-14:]:
        # Strictly earlier dates only; no future sales, season factor or correction.
        training = [d for d in days if d.day < actual.day]
        prediction = forecast(training, training_days=training_days)
        if not prediction['reliable']:
            return {'available': False, 'reason': 'Недостаточно доступных дней в обучающем окне: нужно минимум 14 для каждой проверяемой даты',
                    'sample_count': 0, 'mape_sample_count': 0, 'mae': None, 'mape_pct': None, 'rows': []}
        predicted = Decimal(prediction['daily'])
        error = abs(predicted - Decimal(actual.units))
        errors.append(error)
        if actual.units > 0:
            relative.append(error / Decimal(actual.units) * 100)
        result.append({'day': actual.day.isoformat(), 'actual': actual.units, 'predicted': str(predicted)})
    return {'available': True, 'reason': 'Скользящая проверка базовой модели; сценарий и ручная правка не применяются',
            'sample_count': len(errors), 'mape_sample_count': len(relative), 'mae': str(money(sum(errors) / len(errors))),
            'mape_pct': str(money(sum(relative) / len(relative))) if relative else None, 'rows': result}


@router.post('/preview')
def preview(body: Scenario, user=Depends(require('procurement.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    if body.demand_scope is not None:
        return scoped_preview(body,user,db)
    sku = owned(db, SKU, body.sku_id, tenant)
    if body.sku_version is not None and sku.version!=body.sku_version:raise HTTPException(409,'Товар изменился; обновите выбранный SKU')
    supplier = owned(db, Supplier, body.supplier_id, tenant) if body.supplier_id else None
    default_lead = calc_settings.get(db, tenant, 'supply.lead_days')
    training_days = calc_settings.get(db, tenant, 'supply.forecast_days')
    if not supplier and (body.moq is None or body.pack_size is None or body.lead_days is None and default_lead is None):
        raise HTTPException(422, 'Выберите поставщика или укажите срок, MOQ и размер упаковки')
    seasonal=body.forecast_mode=='seasonal'
    if seasonal:
        zone=db.scalar(select(BusinessCalendar.timezone).where(BusinessCalendar.tenant_id==tenant)) or 'Europe/Moscow'
        try:today=utc(now()).astimezone(ZoneInfo(zone)).date()
        except ZoneInfoNotFoundError:raise HTTPException(422,'Проверьте часовой пояс рабочего календаря') from None
    else:today=now().date()
    if not seasonal:
        history = list(db.scalars(select(SalesDay).where(SalesDay.tenant_id == tenant, SalesDay.sku_id == sku.id,
                                                       SalesDay.day <= today, SalesDay.day >= today - timedelta(days=365)).order_by(SalesDay.day)))
        days = aggregate(history)
        prediction = forecast(days, season=body.season, training_days=training_days)
        baseline = forecast(days, training_days=training_days)
        daily = body.manual_daily if body.manual_daily is not None else Decimal(prediction['daily'])
    orders = list(db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant, PurchaseOrder.sku_id == sku.id,
                                                        PurchaseOrder.status.in_(['approved', 'in_transit']))))
    receipts = list(db.scalars(select(Receipt).where(Receipt.tenant_id == tenant, Receipt.order_id.in_([o.id for o in orders])))) if orders else []
    actual_transit = sum(max(0, o.quantity - sum(r.received for r in receipts if r.order_id == o.id)) for o in orders)
    transit = body.in_transit if body.in_transit is not None else actual_transit
    policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == sku.id))
    purchasing_parameters = scoped_planning.registered_parameters(db,tenant,sku.id,body.supplier_id,today,
        {'safety_days':policy.safety_days if policy else None,'shelf_life_days':policy.shelf_life_days if policy else None},body.model_dump())
    lead,moq,pack=(purchasing_parameters[key] for key in ('lead_days','moq','pack_size'))
    balance = stock_summary(db, tenant, sku, today=today if seasonal else None)
    if seasonal:
        start=date(today.year-2,1,1)
        records=db.execute(select(SalesDay.day,SalesDay.channel,SalesDay.account,SalesDay.units,SalesDay.stock).where(
            SalesDay.tenant_id==tenant,SalesDay.sku_id==sku.id,SalesDay.day>=start,SalesDay.day<today
        ).order_by(SalesDay.day,SalesDay.channel,SalesDay.account).limit(50001)).all()
        raw=[[row.day.isoformat(),row.channel,row.account,row.units,row.stock] for row in records]
        raw,blocker=seasonal_planning.bound_source(raw)
        metadata={'as_of':today.isoformat(),'business_timezone':zone,'cutoff':'strictly_before_business_date','from':start.isoformat(),
            'raw_rows_scanned':len(records),'truncated':len(records)>50000,'source_too_large':blocker=='source_bytes_limit_exceeded','blocker':blocker,
            'raw_columns':['day','channel','manual_account_label','units','registered_stock'],'max_raw_bytes':seasonal_planning.MAX_RAW_BYTES}
        try:seasonal_planning.aggregate(raw,today)
        except ValueError:
            raw=[];metadata['blocker']='aggregate_units_limit_exceeded'
        parameters=purchasing_parameters
        result=seasonal_planning.compute(raw,metadata,today,body.model_dump(mode='json'),parameters,sku.stock,balance['available'],transit,balance['consistent'],bool(supplier and supplier.status=='blocked'))
        return {**result,'sku_id':sku.id,'as_of':today.isoformat(),'read_only':True,'stock':sku.stock,'stock_balance':balance,
            'available_stock':balance['available'],'in_transit':transit,'actual_in_transit':actual_transit,'parameters':parameters,
            'coverage_note':'Отсутствующие даты и неполный набор записанных меток кабинетов исключаются из спроса. Полнота внешних кабинетов не подтверждена.'}
    shelf_capacity = max(Decimal(0), daily * purchasing_parameters['shelf_life_days'] * Decimal('0.5') - sku.stock - transit) if purchasing_parameters['shelf_life_days'] is not None else None
    if purchasing_parameters.get('missing_parameters'):
        recommendation = {'quantity': None, 'blocked': True, 'reason': purchasing_parameters.get('conditions_reason') or 'Заполните подтверждённые параметры закупки SKU'}
    elif not policy:
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Заполните срок годности и страховой запас в настройках SKU'}
    elif not balance['consistent']:
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Партийный запас превышает физический: нужна сверка'}
    elif not prediction['reliable']:
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Нужно не менее 14 наблюдаемых дней без дефицита; ручная правка не заменяет историю'}
    elif supplier and supplier.status == 'blocked':
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Поставщик заблокирован'}
    else:
        recommendation = recommend_quantity(daily, balance['available'], transit, lead, purchasing_parameters['safety_days'], moq, pack, purchasing_parameters['shelf_life_days'])
        if recommendation['quantity'] > shelf_capacity:
            recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Физический запас и MOQ превышают вместимость по сроку годности'}
    return {'sku_id': sku.id, 'as_of': today.isoformat(), 'read_only': True,
            'forecast': {**prediction, 'baseline_daily': baseline['daily'], 'daily': str(money(daily)),
                         'weeks': [str(money(daily * 7))] * 12, 'manual': body.manual_daily is not None, 'correction_reason': body.correction_reason.strip(), 'season': str(body.season)},
            'history': [{'day': d.day.isoformat(), 'units': d.units, 'included': bool(d.stock)} for d in days],
            'history_days': len(days), 'excluded_stockout_days': sum(d.stock == 0 for d in days),
            'coverage_note': 'Отсутствующие даты не считаются нулями. День исключается, если в любом записанном канале/кабинете нет запаса. Полнота всех кабинетов не подтверждена.',
            'stock': sku.stock, 'stock_balance': balance, 'available_stock': balance['available'], 'in_transit': transit, 'actual_in_transit': actual_transit,
            'parameters': purchasing_parameters,
            'shelf_capacity': str(money(shelf_capacity)) if shelf_capacity is not None else None,
            'recommendation': recommendation, 'backtest': backtest(days, training_days)}


def scoped_preview(body,user,db):
    # Readonly preview does not acquire source write locks. Save locks sources
    # before calling this same calculation; no current external truth is claimed.
    sku=db.scalar(select(SKU).options(load_only(SKU.id,SKU.tenant_id,SKU.stock,SKU.version,SKU.status,raiseload=True)).where(SKU.tenant_id==user['tenant_id'],SKU.id==body.sku_id))
    if sku is None:raise HTTPException(404,'Товар не найден')
    if body.sku_version is not None and sku.version!=body.sku_version:raise HTTPException(409,'Товар изменился; обновите выбранный SKU')
    supplier=db.scalar(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.id==body.supplier_id)) if body.supplier_id else None
    if body.supplier_id and supplier is None:raise HTTPException(404,'Поставщик не найден')
    default_lead = calc_settings.get(db, user['tenant_id'], 'supply.lead_days')
    if supplier is None and (body.moq is None or body.pack_size is None or body.lead_days is None and default_lead is None):
        raise HTTPException(422,'Выберите поставщика или укажите срок, MOQ и кратность')
    zone=scoped_planning.calendar_zone(db,user['tenant_id'])
    try:today=utc(now()).astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError:raise HTTPException(422,'Проверьте часовой пояс рабочего календаря') from None
    scope=scoped_forecast.Scope(**body.demand_scope.model_dump())
    source=scoped_planning.read_source(db,user['tenant_id'],sku.id,scope,today,zone,body.forecast_mode)
    balance,actual_transit=scoped_planning.global_inventory(db,user['tenant_id'],sku,today)
    transit=body.in_transit if body.in_transit is not None else actual_transit
    policy=db.scalar(select(ProductPolicy).options(load_only(ProductPolicy.safety_days,ProductPolicy.shelf_life_days,raiseload=True)).where(ProductPolicy.tenant_id==user['tenant_id'],ProductPolicy.sku_id==sku.id))
    parameters={'safety_days':policy.safety_days if policy else None,'shelf_life_days':policy.shelf_life_days if policy else None}
    parameters=scoped_planning.registered_parameters(db,user['tenant_id'],sku.id,body.supplier_id,today,parameters,body.model_dump())
    result=scoped_planning.bounded_compute(source,body.model_dump(mode='json'),parameters,sku.stock,balance,transit,bool(supplier and supplier.status=='blocked'))
    return {**result,'sku_id':sku.id,'read_only':True,'stock':sku.stock,'stock_balance':balance,
        'available_stock':balance['available'] if not balance.get('source_blocker') else None,
        'in_transit':transit if not balance.get('source_blocker') else None,
        'actual_in_transit':actual_transit if not balance.get('source_blocker') else None,
        'scoped_transit_basis':transit,'parameters':parameters}
