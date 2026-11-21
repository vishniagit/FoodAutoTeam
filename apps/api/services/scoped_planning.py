"""Opt-in scoped source capture and reproducible procurement recommendation."""
from datetime import date
from decimal import Decimal, ROUND_CEILING
import json
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import load_only
from ..calendar_models import BusinessCalendar
from ..workspace_models import PurchaseOrder, Receipt, SalesDay
from . import calc_settings, scoped_forecast as model, seasonal_planning
from .operations import forecast as baseline

MAX_INVENTORY_ROWS = 5000


def registered_parameters(db,tenant,sku_id,supplier_id,today,fallback,overrides):
    """Resolve current statements; explicit scenario overrides are not purchase approval."""
    from .procurement_conditions import Context
    view=Context(db,tenant,today)
    basis=view.resolve(sku_id,supplier_id) if supplier_id is not None else None
    row=view.parameters.get(sku_id)
    if row is not None and (row.supplier_id!=supplier_id or row.effective_on>today or not row.source_ref.strip()):row=None
    result={**fallback,**{key:basis[key] if basis else None for key in ('lead_days','moq','pack_size')}}
    if row:
        result.update(safety_days=row.safety_days,shelf_life_days=row.shelf_life_days,parameter_version=row.version,parameter_source_ref=row.source_ref)
    for key in ('lead_days', 'safety_days'):
        if result[key] is None:
            result[key] = calc_settings.get(db, tenant, f'supply.{key}')
    training_days = calc_settings.get(db, tenant, 'supply.forecast_days')
    if training_days != seasonal_planning.model.TRAINING_DAYS:
        result['training_days'] = training_days
    manual=[]
    for key in ('lead_days','moq','pack_size'):
        if overrides.get(key) is not None:result[key]=overrides[key];manual.append(key)
    result['missing_parameters']=[key for key in ('lead_days','moq','pack_size','safety_days','shelf_life_days') if result[key] is None]
    if basis and basis['state'] in {'conflict','review','blocked'}:result['missing_parameters'].append('conditions_review')
    result['scenario_overrides']=manual
    result['conditions_fingerprint']=basis['fingerprint'] if basis else None
    result['conditions_reason']=basis['reason'] if basis and not basis['ready'] else None
    result['purchasing_conditions_confirmed']=bool(basis and basis['ready'] and not manual)
    return result


def calendar_zone(db, tenant, lock=False):
    query = select(BusinessCalendar).options(load_only(BusinessCalendar.id,BusinessCalendar.timezone,BusinessCalendar.version,raiseload=True)).where(BusinessCalendar.tenant_id == tenant)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None and lock and db.get_bind().dialect.name == 'postgresql':
        db.execute(text('LOCK TABLE business_calendars IN SHARE MODE'))
        row = db.scalar(query.execution_options(populate_existing=True))
    return row.timezone if row else 'Europe/Moscow'


def read_source(db, tenant, sku_id, scope, today, zone, mode):
    from datetime import timedelta
    start = max(date(2000, 1, 1), date(today.year-2, 1, 1) if mode == 'seasonal' else today-timedelta(days=365))
    query = select(SalesDay.day, SalesDay.channel, SalesDay.account, SalesDay.units, SalesDay.stock).where(
        SalesDay.tenant_id == tenant, SalesDay.sku_id == sku_id, SalesDay.day >= start, SalesDay.day < today)
    if scope.channel is not None: query = query.where(SalesDay.channel == scope.channel)
    if scope.manual_account_label is not None: query = query.where(SalesDay.account == scope.manual_account_label)
    rows = db.execute(query.order_by(SalesDay.day, SalesDay.channel, SalesDay.account).limit(model.MAX_ROWS+1))
    return model.capture((model.RawObservation(row.day, row.channel, row.account, row.units, row.stock) for row in rows), scope, today, zone, start)


def global_inventory(db, tenant, sku, today):
    if type(sku.stock) is not int or not 0 <= sku.stock <= 10_000_000:
        raise HTTPException(422,'Зарегистрированный остаток SKU вне поддерживаемого диапазона')
    orders = db.execute(select(PurchaseOrder.id, PurchaseOrder.quantity).where(PurchaseOrder.tenant_id == tenant,
        PurchaseOrder.sku_id == sku.id, PurchaseOrder.status.in_(['approved', 'in_transit'])).order_by(PurchaseOrder.id).limit(MAX_INVENTORY_ROWS+1)).all()
    receipts = db.execute(select(Receipt.order_id, Receipt.received, Receipt.remaining, Receipt.quarantined, Receipt.expires_on)
        .join(PurchaseOrder, (Receipt.order_id == PurchaseOrder.id) & (PurchaseOrder.tenant_id == Receipt.tenant_id))
        .where(Receipt.tenant_id == tenant, PurchaseOrder.tenant_id == tenant, PurchaseOrder.sku_id == sku.id)
        .order_by(Receipt.id).limit(MAX_INVENTORY_ROWS+1)).all()
    blocker = 'inventory_source_limit_exceeded' if len(orders) > MAX_INVENTORY_ROWS or len(receipts) > MAX_INVENTORY_ROWS else None
    if any(type(row.quantity) is not int or not 0 <= row.quantity <= 10_000_000 for row in orders) or any(
        any(type(value) is not int or not 0 <= value <= 10_000_000 for value in (row.received, row.remaining)) for row in receipts):
        blocker = 'invalid_inventory_source'
    if blocker:
        return {'physical': sku.stock, 'available': 0, 'consistent': False, 'tracked': None,
            'unavailable': None, 'quarantined': None, 'expired': None, 'source_blocker': blocker}, 0
    tracked = [row for row in receipts if row.remaining > 0]
    excluded = sum(row.remaining for row in tracked if row.quarantined or row.expires_on <= today)
    accepted = {}
    for row in receipts: accepted[row.order_id] = accepted.get(row.order_id, 0)+row.received
    transit = sum(max(0, row.quantity-accepted.get(row.id, 0)) for row in orders)
    balance = {'physical': sku.stock, 'available': max(0, sku.stock-excluded), 'unavailable': excluded,
        'tracked': sum(row.remaining for row in tracked), 'quarantined': sum(row.remaining for row in tracked if row.quarantined),
        'expired': sum(row.remaining for row in tracked if row.expires_on <= today),
        'consistent': sum(row.remaining for row in tracked) <= sku.stock, 'source_blocker': None,
        'note': 'Зарегистрированный общий запас SKU; распределение по площадке/кабинету не подтверждено.'}
    if transit > 10_000_000: balance['source_blocker'] = 'inventory_quantity_limit_exceeded'; balance['consistent'] = False
    return balance, transit


def decode_source(saved):
    return model.CapturedSource(model.Scope(**saved['scope']), date.fromisoformat(saved['as_of']), saved['timezone'],
        date.fromisoformat(saved['from']), tuple(model.RawObservation(date.fromisoformat(row[0]), *row[1:]) for row in saved['raw']), saved['blocker'])


def compute(source, scenario, parameters, stock, balance, transit, supplier_blocked):
    profile = seasonal_planning.manual_profile(scenario.get('manual_monthly_profile'))
    inventory = model.GlobalInventory(Decimal(stock), Decimal(balance['available']) if not balance.get('source_blocker') else None,
        Decimal(transit) if not balance.get('source_blocker') else None, source.as_of, bool(balance['consistent']))
    core = model.forecast(source, scenario['forecast_mode'], season=Decimal(scenario['season']),
        manual_daily=Decimal(scenario['manual_daily']) if scenario.get('manual_daily') is not None else None,
        correction_reason=scenario['correction_reason'], manual_profile=profile, inventory=inventory,
        training_days=parameters.get('training_days', seasonal_planning.model.TRAINING_DAYS))
    source = decode_source(core['source'])
    observations, _ = model._aggregate(source.raw, source.as_of, parameters.get('training_days', seasonal_planning.model.TRAINING_DAYS))
    daily = Decimal(core['forecast']['daily']) if core['forecast']['daily'] is not None else None
    manual = core['forecast']['manual_daily_applied']
    seasonal = scenario['forecast_mode'] == 'seasonal'
    horizon = parameters['lead_days']+parameters['safety_days'] if parameters['safety_days'] is not None and parameters['lead_days'] is not None else None
    half = Decimal(parameters['shelf_life_days'])/2 if parameters['shelf_life_days'] is not None else None
    supported = horizon is not None and (not seasonal or manual or horizon <= 84)
    values = [Decimal(row['units']) for row in core['forecast']['daily_forecast']]
    demand = (sum(values[:horizon], Decimal(0)) if seasonal and not manual else daily*horizon) if daily is not None and supported else None
    shelf_days = min(Decimal(84), half) if seasonal and not manual and half is not None else half
    if daily is not None and shelf_days is not None:
        full = int(shelf_days)
        shelf_demand = (sum(values[:full], Decimal(0)) + (values[full]*(shelf_days-full) if full < len(values) else 0)) if seasonal and not manual else daily*shelf_days
        capacity = max(Decimal(0), shelf_demand-stock-transit)
    else: shelf_demand = capacity = None
    basis = {'basis': 'scoped_seasonal_calendar_daily_sum' if seasonal and not manual else 'scoped_flat_daily',
        'horizon_days': horizon, 'horizon_supported': supported, 'demand_units': str(demand) if demand is not None else None,
        'average_daily': str(demand/horizon) if demand is not None and horizon else None,
        'shelf_half_days': str(half) if half is not None else None, 'shelf_forecast_days': str(shelf_days) if shelf_days is not None else None,
        'shelf_horizon_capped': seasonal and not manual and half is not None and half > 84,
        'shelf_demand_units': str(shelf_demand) if shelf_demand is not None else None}
    def blocked(code, reason): return {'quantity': 0, 'blocked': True, 'reason_code': code, 'reason': reason}
    if parameters.get('missing_parameters'): recommendation = {**blocked('missing_procurement_parameters',parameters.get('conditions_reason') or 'Заполните подтверждённые параметры закупки SKU'),'quantity':None}
    elif source.blocker: recommendation = blocked(source.blocker, 'История неполная или превышает предел; частичный расчёт не используется')
    elif balance.get('source_blocker'): recommendation = blocked(balance['source_blocker'], 'Источник общего запаса превышает предел или содержит неподдерживаемые сведения')
    elif parameters['shelf_life_days'] is None: recommendation = blocked('missing_product_policy', 'Заполните срок годности и страховой запас SKU')
    elif not balance['consistent']: recommendation = blocked('inconsistent_inventory', 'Нужна сверка зарегистрированного общего запаса SKU')
    elif not core['forecast']['reliable']: recommendation = blocked('insufficient_training_coverage', 'Нужно не менее14 полных наблюдаемых дней без дефицита')
    elif supplier_blocked: recommendation = blocked('supplier_blocked', 'Поставщик заблокирован')
    elif not supported: recommendation = blocked('unsupported_forecast_horizon', 'Сезонный срок поставки и страховой запас превышают84 дня')
    else:
        target = max(Decimal(0), demand-balance['available']-transit)
        quantity = int((max(target, Decimal(parameters['moq']))/parameters['pack_size']).to_integral_value(rounding=ROUND_CEILING))*parameters['pack_size'] if target > 0 else 0
        recommendation = {'quantity': quantity, 'blocked': False, 'reason': 'Спрос выбранного scope минус зарегистрированный общий запас SKU; распределение запаса не подтверждено' if quantity else 'Общий запас SKU достаточен для данного сценария'}
        if quantity > 10_000_000: recommendation = blocked('quantity_limit_exceeded', 'Рекомендация превышает поддерживаемое количество')
        elif quantity > capacity: recommendation = blocked('physical_shelf_capacity_exceeded', 'Общий запас и MOQ превышают консервативный спрос до истечения срока годности')
    predicted = {**core['forecast'], 'baseline_daily': baseline(observations)['daily'],
        'observed_days': core['forecast'].get('observed_days', core['forecast'].get('training', {}).get('observed_stocked_dates', 0)),
        'manual': scenario.get('manual_daily') is not None, 'season': scenario['season'], 'procurement_basis': basis}
    if seasonal:
        report = {**core['forecast'], 'training': {**core['forecast']['training'],
            'censored_training_dates': core['forecast']['training']['recorded_stockout_dates'],
            'recorded_stockout_dates': core['coverage']['recorded_oos_training_dates'],
            'incomplete_account_training_dates': core['coverage']['incomplete_account_training_dates'],
            'training_censor_overlap_dates': core['coverage']['training_censor_overlap_dates']}}
        predicted['seasonal_report'] = report
    return {'algorithm_version': core['algorithm_version'], 'as_of': source.as_of.isoformat(), 'forecast': predicted,
        'backtest': core['backtest'], 'history': [{'day': row.day.isoformat(), 'units': row.units, 'included': bool(row.stock)} for row in observations],
        'history_days': len(observations), 'excluded_stockout_days': core['coverage']['recorded_oos_dates'],
        'excluded_censored_days': core['coverage']['censored_dates'], 'demand_scope': core['source']['scope'],
        'inventory_scope': core['inventory']['scope'], 'scoped_source': core['source'],
        'scoped_report': {'state': core['state'], 'coverage': core['coverage'], 'inventory': core['inventory']},
        'shelf_capacity': str(capacity) if capacity is not None else None, 'recommendation': recommendation,
        'coverage_note': 'Ручные зарегистрированные метки кабинетов; внешняя полнота не подтверждена. Запас/товары в пути общие по SKU, не распределены по выбранному спросу.'}


def bounded_compute(source, *args):
    result = compute(source, *args)
    if len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')) > model.MAX_BYTES-8192:
        result = compute(model.CapturedSource(source.scope, source.as_of, source.timezone, source.starts_on, (), 'source_bytes_limit_exceeded'), *args)
    return result
