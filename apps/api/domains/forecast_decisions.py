from ..security import effective_roles
from copy import deepcopy
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, text
from ..forecast_models import ForecastDecision
from ..models import SKU, now
from ..workspace_models import Supplier
from ..security import db_session, permissions, require
from ..services.audit import log
from ..services import seasonal_planning
from ..services import scoped_forecast, scoped_planning
from ..services.seasonal_forecast import ALGORITHM
from ..services.operations import claim, owned, forecast, recommend_quantity, money
from .planning import Scenario, preview, backtest

router = APIRouter(prefix='/forecast-decisions', tags=['forecast-decisions'])


class Create(Scenario):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=3, max_length=200)

    @field_validator('title')
    @classmethod
    def title_not_blank(cls, value):
        if len(value.strip()) < 3: raise ValueError('Укажите название сценария')
        return value.strip()


class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    action: Literal['approve', 'reject', 'defer']
    quantity: int | None = Field(default=None, ge=1, le=10000000)
    reason: str = Field(default='', max_length=2000)


def replay(row):
    if row.algorithm_version in scoped_forecast.ALGORITHMS.values():
        saved=row.result_snapshot
        result=scoped_planning.bounded_compute(scoped_planning.decode_source(saved['scoped_source']),row.input_snapshot['scenario'],
            saved['parameters'],saved['stock'],saved['stock_balance'],saved['scoped_transit_basis'],bool(row.input_snapshot['supplier'] and row.input_snapshot['supplier']['status']=='blocked'))
        keys=('algorithm_version','as_of','forecast','recommendation','backtest','shelf_capacity','history','history_days',
            'excluded_stockout_days','excluded_censored_days','demand_scope','inventory_scope','scoped_source','scoped_report','coverage_note')
        return {**{key:result[key] for key in keys},'matches':all(result[key]==saved[key] for key in keys),
            'scope':'Frozen scoped demand and global SKU inventory; no current database sources or platform stock allocation'}
    if row.algorithm_version==ALGORITHM:
        saved=row.result_snapshot
        source=saved['seasonal_source']
        result=seasonal_planning.compute(source['raw'],source,date.fromisoformat(saved['as_of']),row.input_snapshot['scenario'],saved['parameters'],
            saved['stock'],saved['available_stock'],saved['in_transit'],saved['stock_balance']['consistent'],bool(row.input_snapshot['supplier'] and row.input_snapshot['supplier']['status']=='blocked'))
        keys=('forecast','recommendation','backtest','shelf_capacity','history','history_days','excluded_stockout_days','excluded_censored_days','seasonal_source')
        return {**{key:result[key] for key in keys},'matches':all(result[key]==saved[key] for key in keys),
            'scope':'Повтор сезонного прогноза и заказа только по сохранённым исходным наблюдениям, календарной дате, профилю и ограничениям'}
    if row.algorithm_version != 'weighted56-v1': raise HTTPException(409, 'Версия алгоритма не поддерживается')
    saved = row.result_snapshot
    days = [SimpleNamespace(day=date.fromisoformat(d['day']), units=d['units'], stock=int(d['included'])) for d in saved['history']]
    inputs, params = row.input_snapshot['scenario'], saved['parameters']
    training_days = params.get('training_days', seasonal_planning.model.TRAINING_DAYS)
    predicted = forecast(days, season=Decimal(inputs['season']), training_days=training_days)
    daily = Decimal(inputs['manual_daily']) if inputs['manual_daily'] is not None else Decimal(predicted['daily'])
    # All blockers are reconstructed from facts frozen at calculation time.
    if params.get('missing_parameters'):
        recommendation = {'quantity': None, 'blocked': True, 'reason': params.get('conditions_reason') or 'Заполните подтверждённые параметры закупки SKU'}
    elif params['shelf_life_days'] is None:
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Заполните срок годности и страховой запас в настройках SKU'}
    elif not saved['stock_balance']['consistent']:
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Партийный запас превышает физический: нужна сверка'}
    elif not predicted['reliable']:
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Нужно не менее 14 наблюдаемых дней без дефицита; ручная правка не заменяет историю'}
    elif row.input_snapshot['supplier'] and row.input_snapshot['supplier']['status'] == 'blocked':
        recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Поставщик заблокирован'}
    else:
        recommendation = recommend_quantity(daily, saved['available_stock'], saved['in_transit'],
            params['lead_days'], params['safety_days'], params['moq'], params['pack_size'], params['shelf_life_days'])
        shelf_capacity = max(Decimal(0), daily * params['shelf_life_days'] * Decimal('0.5') - saved['stock'] - saved['in_transit'])
        if recommendation['quantity'] > shelf_capacity:
            recommendation = {'quantity': 0, 'blocked': True, 'reason': 'Физический запас и MOQ превышают вместимость по сроку годности'}
    forecast_result = {**predicted, 'baseline_daily': forecast(days, training_days=training_days)['daily'], 'daily': str(money(daily)),
        'weeks': [str(money(daily * 7))] * 12, 'manual': inputs['manual_daily'] is not None,
        'correction_reason': inputs['correction_reason'].strip(), 'season': inputs['season']}
    testing = backtest(days, training_days)
    return {'forecast': forecast_result, 'recommendation': recommendation, 'backtest': testing,
            'matches': forecast_result == saved['forecast'] and
                       recommendation == saved['recommendation'] and testing == saved['backtest'],
            'scope': 'Повтор вычисления базовой модели и рекомендации по сохранённой истории; исходные ограничения зафиксированы в снимке'}


def serialize(row, user):
    inputs = deepcopy(row.input_snapshot)
    if not ('finance.read' in permissions(user) or 'buyer' in effective_roles(user)): inputs['sku'].pop('cost', None)
    return {**{key: getattr(row, key) for key in ('id', 'sku_id', 'supplier_id', 'title', 'algorithm_version',
        'result_snapshot', 'status', 'selected_quantity', 'reason', 'decided_by', 'history', 'version', 'created_at')},
        'input_snapshot': inputs, 'external_writes': False}


@router.get('')
def list_decisions(response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return [serialize(row, user) for row in db.scalars(select(ForecastDecision).where(
        ForecastDecision.tenant_id == user['tenant_id']).order_by(ForecastDecision.created_at.desc()))]


@router.post('', status_code=201)
def create(body: Create, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    # SQLite ignores FOR UPDATE, so serialize source writers before any source reads.
    if db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    # Take the same source locks before both calculation and snapshot serialization.
    scoped=body.demand_scope is not None
    supplier = owned(db, Supplier, body.supplier_id, user['tenant_id']) if scoped and body.supplier_id else None
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    db.refresh(sku)
    if not scoped:supplier = owned(db, Supplier, body.supplier_id, user['tenant_id']) if body.supplier_id else None
    if supplier is not None: db.refresh(supplier)
    if sku.status in ('paused', 'archived'): raise HTTPException(409, 'Товар отключён (пауза или выведен): выберите действующий SKU')
    if scoped:scoped_planning.calendar_zone(db,user['tenant_id'],lock=True)
    scenario = Scenario(**body.model_dump(exclude={'title'}))
    result = preview(scenario, user=user, db=db)
    excluded={'sku_version'} if scenario.sku_version is None else set()
    if not scoped:excluded.add('demand_scope')
    if scenario.forecast_mode=='baseline' and not scoped:excluded|={'forecast_mode','manual_monthly_profile'}
    snapshot = {'scenario': scenario.model_dump(mode='json',exclude=excluded),
        'sku': {key: str(getattr(sku, key)) if isinstance(getattr(sku, key), Decimal) else getattr(sku, key)
                for key in ('id', 'version', 'code', 'name', 'stock', 'status', 'cost')},
        'supplier': {key: getattr(supplier, key) for key in ('id', 'version', 'name', 'status', 'lead_days', 'moq', 'pack_size')} if supplier else None,
        'cost_basis': {'source': 'manual_sku_catalog', 'currency': 'RUB', 'sku_version': sku.version,
                       'note': 'Справочная себестоимость SKU; не цена заказа и не подтверждённая себестоимость партии'}}
    result['read_only'] = False
    span = (date.fromisoformat(result['as_of']) - date.fromisoformat(result['history'][0]['day'])).days+(0 if scoped else 1) if result['history'] else 0
    observed = [day['day'] for day in result['history'] if day['included']]
    result['confidence'] = {'observed_days': result['forecast']['observed_days'],
        'missing_dates_in_observed_span': max(0, span-result['history_days']),
        'last_observed_on': observed[-1] if observed else None,
        'days_since_last_observed': (date.fromisoformat(result['as_of'])-date.fromisoformat(observed[-1])).days if observed else None,
        'stockout_days': result['excluded_stockout_days'], 'backtest_available': result['backtest']['available'],
        'interval': None, 'probability': None,
        'note': 'Наблюдаемость и историческая ошибка; доверительный интервал и полнота кабинетов не оценены. Сезонный коэффициент задан вручную.'}
    if scenario.forecast_mode=='seasonal' or scoped:result['confidence']['censored_days']=result['excluded_censored_days']
    if scenario.forecast_mode=='seasonal':result['confidence']['note']='Наблюдаемость, покрытие месяцами и скользящая историческая ошибка; интервалы и полнота кабинетов не оценены. Сезонность оценочная или задана вручную.'
    if scoped:result['confidence']['note']='Спрос выбранных ручных меток и общий запас SKU; полнота внешних кабинетов и распределение запаса не подтверждены.'
    row = ForecastDecision(tenant_id=user['tenant_id'], sku_id=sku.id, supplier_id=body.supplier_id,
        title=body.title, input_snapshot=snapshot, result_snapshot=result,algorithm_version=scoped_forecast.ALGORITHMS[scenario.forecast_mode] if scoped else (ALGORITHM if scenario.forecast_mode=='seasonal' else 'weighted56-v1'))
    db.add(row); db.flush()
    log(db, user, 'forecast.saved', {'id': row.id, 'sku_id': sku.id, 'algorithm_version': row.algorithm_version})
    db.commit(); return serialize(row, user)


@router.get('/{identity}/replay')
def replay_scenario(identity: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return replay(owned(db, ForecastDecision, identity, user['tenant_id']))


@router.post('/{identity}/decision')
def decide(identity: str, body: Decision, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    row = owned(db, ForecastDecision, identity, user['tenant_id'])
    if row.status not in ('draft', 'deferred'): raise HTTPException(422, 'Решение по сценарию уже завершено')
    recommendation, params = row.result_snapshot['recommendation'], row.result_snapshot['parameters']
    quantity = body.quantity if body.quantity is not None else recommendation['quantity']
    reason = body.reason.strip()
    if (body.action != 'approve' or quantity != recommendation['quantity']) and len(reason) < 3:
        raise HTTPException(422, 'Укажите причину решения или корректировки количества')
    if body.action != 'approve' and body.quantity is not None: raise HTTPException(422, 'Количество указывается только при принятии')
    if body.action == 'approve':
        if recommendation['blocked'] or quantity <= 0: raise HTTPException(422, 'Сценарий заблокирован или не требует заказа; сохраните отсрочку или отклонение')
        if quantity < params['moq'] or quantity % params['pack_size']: raise HTTPException(422, 'Количество нарушает MOQ или кратность')
        if quantity > Decimal(row.result_snapshot['shelf_capacity']): raise HTTPException(422, 'Количество превышает ограничение срока годности')
    claim(db, row, body.version)
    row.status = {'approve': 'approved', 'reject': 'rejected', 'defer': 'deferred'}[body.action]
    row.selected_quantity, row.reason, row.decided_by = quantity if body.action == 'approve' else None, reason, user['id']
    row.history = [*row.history, {'version': row.version, 'action': body.action, 'quantity': row.selected_quantity,
        'reason': reason, 'actor': user['id'], 'at': now().isoformat()}]
    log(db, user, 'forecast.decision', {'id': row.id, 'version': row.version, 'action': body.action,
        'quantity': row.selected_quantity, 'reason': reason})
    db.commit(); return serialize(row, user)
