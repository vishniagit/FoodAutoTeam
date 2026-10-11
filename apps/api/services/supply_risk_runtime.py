"""Freeze current nonfinancial sources around the pure supply-delay calculator.

Mutation lock chain is target Order -> SKU -> BusinessCalendar. Other incoming
orders are read only; all order_action writers lock their SKU before mutation.
No supplier lock, forecast decision write, inventory write or external call.
"""
from dataclasses import asdict, replace
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import load_only
from ..models import SKU, now
from ..calendar_models import BusinessCalendar
from ..workspace_models import PurchaseOrder, Receipt, SalesDay, Supplier
from ..supply_risk_models import SupplyRiskEvidence
from ..security import permissions
from .audit import log
from .pagination import utc
from . import seasonal_forecast, seasonal_planning
from .supply_risk import AvailableStock, DelayScenario, DemandDay, ForecastSnapshot, Incoming, assess_delay

MAX_RECEIPTS = 5000


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def primitive(value):
    if isinstance(value, Decimal): return format(value, 'f')
    if isinstance(value, date): return value.isoformat()
    if isinstance(value, dict): return {key: primitive(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)): return [primitive(item) for item in value]
    return value


def allowed(user, permission):
    if permission not in permissions(user): raise HTTPException(403, 'Недостаточно прав')


def calendar(db, tenant, lock=False):
    query = select(BusinessCalendar).where(BusinessCalendar.tenant_id == tenant)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None and lock and db.get_bind().dialect.name == 'postgresql':
        # Missing rows cannot be FOR UPDATE locked: prevent default-zone races
        # with first configuration INSERT, then reread after the table lock.
        db.execute(text('LOCK TABLE business_calendars IN SHARE MODE'))
        row = db.scalar(query.execution_options(populate_existing=True))
    zone = row.timezone if row else 'Europe/Moscow'
    try: today = utc(now()).astimezone(ZoneInfo(zone)).date()
    except ZoneInfoNotFoundError: raise HTTPException(422, 'Проверьте часовой пояс рабочего календаря') from None
    return {'timezone': zone, 'version': row.version if row else 0, 'business_date': today.isoformat()}


def locked_order(db, user, identity):
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE purchase_orders SET id=id WHERE 0=1'))
    row = db.scalar(select(PurchaseOrder).options(load_only(PurchaseOrder.id, PurchaseOrder.tenant_id, PurchaseOrder.sku_id, PurchaseOrder.supplier_id, PurchaseOrder.version, PurchaseOrder.expected_on, PurchaseOrder.quantity, PurchaseOrder.status, raiseload=True)).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.id == identity).with_for_update().execution_options(populate_existing=True))
    if row is None: raise HTTPException(404, 'Заказ не найден')
    db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == row.sku_id)
        .with_for_update().execution_options(populate_existing=True))
    return row


def calculate(db, user, identity, expected_on, horizon_days=84, version=None, previous_on=None, lock=False, allow_unsupported_date=False):
    allowed(user, 'procurement.read')
    tenant = user['tenant_id']
    order = locked_order(db, user, identity) if lock else db.scalar(select(PurchaseOrder).options(load_only(PurchaseOrder.id, PurchaseOrder.tenant_id, PurchaseOrder.sku_id, PurchaseOrder.supplier_id, PurchaseOrder.version, PurchaseOrder.expected_on, PurchaseOrder.quantity, PurchaseOrder.status, raiseload=True)).where(PurchaseOrder.tenant_id == tenant, PurchaseOrder.id == identity))
    if order is None: raise HTTPException(404, 'Заказ не найден')
    if version is not None and order.version != version: raise HTTPException(409, 'Заказ изменился; обновите источник')
    if order.status in ('received', 'cancelled'): raise HTTPException(422, 'Заказ уже закрыт')
    sku = db.scalar(select(SKU).options(load_only(SKU.id, SKU.tenant_id, SKU.code, SKU.name, SKU.status, SKU.stock, SKU.version, raiseload=True))
        .where(SKU.tenant_id == tenant, SKU.id == order.sku_id).execution_options(populate_existing=True))
    if sku is None: raise HTTPException(404, 'Товар не найден')
    clock = calendar(db, tenant, lock)
    today = date.fromisoformat(clock['business_date'])
    previous = previous_on or order.expected_on
    if expected_on <= previous: raise HTTPException(422, 'Для расчёта переноса нужна более поздняя дата')
    if not allow_unsupported_date and not 2000 <= expected_on.year <= 2100: raise HTTPException(422, 'Дата должна быть в пределах 2000–2100')
    orders = db.execute(select(PurchaseOrder.id, PurchaseOrder.version, PurchaseOrder.expected_on, PurchaseOrder.quantity, PurchaseOrder.status)
        .where(PurchaseOrder.tenant_id == tenant, PurchaseOrder.sku_id == sku.id,
            PurchaseOrder.status.in_(['approved', 'in_transit'])).order_by(PurchaseOrder.id).limit(501)).all()
    receipts = db.execute(select(Receipt.id, Receipt.order_id, Receipt.received, Receipt.remaining, Receipt.quarantined, Receipt.expires_on)
        .join(PurchaseOrder, (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id))
        .where(Receipt.tenant_id == tenant, PurchaseOrder.sku_id == sku.id).order_by(Receipt.id).limit(MAX_RECEIPTS+1)).all()
    blockers = []
    if len(orders) > 500: blockers.append('incoming_source_limit_exceeded')
    if len(receipts) > MAX_RECEIPTS: blockers.append('receipt_source_limit_exceeded')
    receipt_count_scanned = len(receipts)
    receipt_complete = len(receipts) <= MAX_RECEIPTS
    receipts = receipts[:MAX_RECEIPTS]
    accepted = {}
    for row in receipts: accepted[row.order_id] = accepted.get(row.order_id, 0) + row.received
    remaining = max(0, order.quantity - accepted.get(order.id, 0))
    if order.status not in ('approved', 'in_transit'): blockers.append('target_order_not_confirmed')
    if remaining == 0: blockers.append('target_order_no_remaining_units')
    if remaining > 10000000: blockers.append('unsupported_target_quantity')
    if not 2000 <= previous.year <= 2100 or not 2000 <= expected_on.year <= 2100: blockers.append('unsupported_source_date')
    unavailable = sum(row.remaining for row in receipts if row.remaining > 0 and (row.quarantined or row.expires_on <= today))
    tracked = sum(max(0, row.remaining) for row in receipts)
    available = max(0, sku.stock-unavailable)
    if available > 10000000: blockers.append('unsupported_available_stock_quantity')
    stock = AvailableStock(Decimal(available) if receipt_complete and available <= 10000000 else None, today, 'registered_SKU_and_receipts', tracked <= sku.stock)
    start = date(today.year-2, 1, 1)
    raw_rows = db.execute(select(SalesDay.id, SalesDay.day, SalesDay.channel, SalesDay.account, SalesDay.units, SalesDay.stock)
        .where(SalesDay.tenant_id == tenant, SalesDay.sku_id == sku.id, SalesDay.day >= start, SalesDay.day < today)
        .order_by(SalesDay.day, SalesDay.channel, SalesDay.account, SalesDay.id).limit(50001)).all()
    raw = [[row.day.isoformat(), row.channel, row.account, row.units, row.stock] for row in raw_rows]
    raw, source_blocker = seasonal_planning.bound_source(raw)
    if source_blocker: blockers.append(source_blocker)
    try: observations, coverage = seasonal_planning.aggregate(raw, today)
    except ValueError:
        observations, coverage = [], {}
        blockers.append('invalid_aggregate_demand_source')
    report = seasonal_forecast.forecast(observations, today)
    report['training'].update(recorded_stockout_dates=coverage.get('recorded_oos_training_dates', 0),
        censored_dates=report['training']['recorded_stockout_dates'], incomplete_account_dates=coverage.get('incomplete_account_training_dates', 0),
        censor_overlap_dates=coverage.get('training_censor_overlap_dates', 0))
    demand = []
    for row in report['daily_forecast']:
        value = Decimal(row['units'])
        if not value.is_finite() or value < 0 or value > 10000000:
            value = None
            if 'forecast_demand_limit_exceeded' not in blockers: blockers.append('forecast_demand_limit_exceeded')
        demand.append(DemandDay(date.fromisoformat(row['day']), value))
    incoming = []
    for row in orders[:500]:
        units = max(0, row.quantity-accepted.get(row.id, 0))
        if not 2000 <= row.expected_on.year <= 2100:
            if 'unsupported_source_date' not in blockers: blockers.append('unsupported_source_date')
        elif units > 10000000:
            if 'unsupported_incoming_quantity' not in blockers: blockers.append('unsupported_incoming_quantity')
        else: incoming.append(Incoming(row.id, row.expected_on, Decimal(units), True))
    pure_previous = previous if 2000 <= previous.year <= 2100 else today
    pure_expected = expected_on if 2000 <= expected_on.year <= 2100 and expected_on > pure_previous else pure_previous + timedelta(days=1)
    pure = assess_delay(DelayScenario(order.id, Decimal(remaining) if remaining <= 10000000 else Decimal(0), pure_previous, pure_expected, today, horizon_days, stock,
        ForecastSnapshot(today, tuple(demand), 'current_calculated_seasonal_daily', 'current_seasonal_source', report['reliable'], not bool(blockers)), tuple(incoming)))
    if blockers:
        pure = replace(pure, state='insufficient_data', reasons=tuple(dict.fromkeys((*pure.reasons, *blockers))), baseline=None, delayed=None, additional_unmet_units=None)
    result = primitive(asdict(pure))
    snapshot = {'order': {'id': order.id, 'version': order.version, 'sku_id': order.sku_id, 'status': order.status,
        'quantity': order.quantity, 'remaining_units': remaining if receipt_complete else None, 'current_expected_on': order.expected_on.isoformat()},
        'sku': {'id': sku.id, 'code': sku.code, 'name': sku.name, 'version': sku.version, 'status': sku.status, 'registered_stock': sku.stock},
        'calendar': clock, 'previous_on': previous.isoformat(), 'expected_on': expected_on.isoformat(), 'horizon_days': horizon_days,
        'inventory': {'available': str(stock.units) if stock.units is not None else None, 'tracked': tracked if receipt_complete else None, 'unavailable': unavailable if receipt_complete else None, 'consistent': stock.consistent if receipt_complete else None,
            'receipt_source_count': receipt_count_scanned, 'receipt_source_hash': digest(primitive([list(row) for row in receipts]))},
        'incoming': [{'order_id': row.id, 'version': row.version, 'expected_on': row.expected_on.isoformat(), 'quantity': row.quantity,
            'remaining_units': max(0, row.quantity-accepted.get(row.id, 0)) if receipt_complete else None, 'status': row.status} for row in orders[:500]],
        'source_complete': not bool(blockers), 'source_blockers': blockers, 'incoming_source_count_scanned': len(orders), 'incoming_truncated': len(orders)>500, 'receipts_truncated': 'receipt_source_limit_exceeded' in blockers,
        'forecast': {'algorithm': report['algorithm_version'], 'reliable': report['reliable'], 'daily_forecast': report['daily_forecast'],
            'training': report['training'], 'profile': report['profile'], 'coverage': coverage,
            'raw_source_count': len(raw_rows), 'raw_source_hash': digest(primitive([list(row) for row in raw_rows]))},
        'verification': 'registered_stock_and_current_calculated_demand_not_external_verification'}
    source_hash = digest(snapshot)
    supplier_name = db.scalar(select(Supplier.name).where(Supplier.tenant_id == tenant, Supplier.id == order.supplier_id))
    minimal_order = {'id': order.id, 'version': order.version, 'sku_id': sku.id, 'sku_code': sku.code, 'sku_name': sku.name,
        'supplier_name': supplier_name, 'expected_on': order.expected_on.isoformat(), 'status': order.status, 'remaining_units': remaining if receipt_complete else None}
    return {'order': minimal_order, 'order_id': order.id, 'order_version': order.version, 'business_date': clock['business_date'], 'business_timezone': clock['timezone'],
        'previous_on': previous.isoformat(), 'expected_on': expected_on.isoformat(), 'horizon_days': horizon_days,
        'source_hash': source_hash, 'preview_hash': digest({'source_hash': source_hash, 'result': result}),
        'source_snapshot': snapshot, 'result': result, 'state': result['state'], 'read_only': True, 'external_writes': 0}


def save(db, user, preview, origin):
    query = select(SupplyRiskEvidence).where(SupplyRiskEvidence.tenant_id == user['tenant_id'], SupplyRiskEvidence.order_id == preview['order_id'],
        SupplyRiskEvidence.order_version == preview['order_version'], SupplyRiskEvidence.business_date == date.fromisoformat(preview['business_date']),
        SupplyRiskEvidence.source_hash == preview['source_hash'])
    existing = db.scalar(query)
    if existing: return existing, True
    row = SupplyRiskEvidence(id=str(uuid4()), tenant_id=user['tenant_id'], order_id=preview['order_id'],
        sku_id=preview['source_snapshot']['order']['sku_id'], order_version=preview['order_version'], business_date=date.fromisoformat(preview['business_date']),
        previous_on=date.fromisoformat(preview['previous_on']), expected_on=date.fromisoformat(preview['expected_on']), horizon_days=preview['horizon_days'],
        source_hash=preview['source_hash'], preview_hash=preview['preview_hash'], source_snapshot=preview['source_snapshot'], result=preview['result'],
        state=preview['state'], origin=origin, actor=user['id'])
    db.add(row); db.flush()
    log(db, user, 'supply_risk.recorded', {'id': row.id, 'order_id': row.order_id, 'order_version': row.order_version, 'state': row.state, 'origin': origin})
    return row, False


def record(db, user, identity, body):
    allowed(user, 'procurement.write')
    preview = calculate(db, user, identity, body.expected_on, body.horizon_days, body.version, lock=True)
    if preview['business_date'] != body.business_date.isoformat() or preview['preview_hash'] != body.preview_hash:
        raise HTTPException(409, 'Дата или источники изменились; выполните новый предпросмотр')
    row, unchanged = save(db, user, preview, 'manual')
    if calendar(db, user['tenant_id'])['business_date'] != preview['business_date']:
        raise HTTPException(409, 'Начался новый рабочий день; выполните новый предпросмотр')
    return row, unchanged


def auto_reschedule(db, user, order, previous):
    preview = calculate(db, user, order.id, order.expected_on, 84, order.version, previous, lock=True, allow_unsupported_date=True)
    row, _ = save(db, user, preview, 'reschedule')
    if calendar(db, user['tenant_id'])['business_date'] != preview['business_date']:
        raise HTTPException(409, 'Начался новый рабочий день; повторите перенос')
    return {'id': row.id, 'state': row.state, 'business_date': row.business_date.isoformat()}


def present(db, user, row):
    current = False
    try:
        fresh = calculate(db, user, row.order_id, row.expected_on, row.horizon_days, previous_on=row.previous_on)
        current = fresh['source_hash'] == row.source_hash and fresh['source_snapshot']['source_complete']
    except HTTPException:
        pass
    return {key: getattr(row, key) for key in ('id', 'order_id', 'sku_id', 'order_version', 'business_date', 'previous_on', 'expected_on',
        'horizon_days', 'source_hash', 'preview_hash', 'source_snapshot', 'result', 'state', 'origin', 'created_at')} | {
        'business_timezone': row.source_snapshot['calendar']['timezone'], 'current_sources': current, 'immutable': True, 'external_writes': 0}
