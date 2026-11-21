from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from sqlalchemy import select, update
from fastapi import HTTPException
from ..models import Task, SKU, now
from ..workspace_models import OutboxEvent
from .task_transitions import change_status, record_created

CENT = Decimal('0.01')


def money(value):
    return Decimal(value).quantize(CENT)


def owned(db, model, identity, tenant):
    row = db.scalar(select(model).where(model.id == identity, model.tenant_id == tenant).with_for_update())
    if not row:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    return row


def claim(db, row, version):
    model = type(row)
    changed = db.execute(update(model).where(model.id == row.id, model.tenant_id == row.tenant_id, model.version == version).values(version=model.version + 1), execution_options={'synchronize_session': False})
    if not changed.rowcount:
        raise HTTPException(409, 'Объект изменился. Обновите страницу')
    db.refresh(row)


def emit(db, tenant, event_type, payload):
    db.add(OutboxEvent(tenant_id=tenant, event_type=event_type, payload=payload))


def exception_task(db, tenant, kind, ref, title, role, priority='high', days=1):
    existing = db.scalar(select(Task).where(Task.tenant_id == tenant, Task.source == kind, Task.object_ref == ref, Task.status.not_in(['done', 'cancelled'])))
    if existing:
        return existing
    from .sla import deadline_for_task, workday_minutes
    try:
        deadline, snapshot = deadline_for_task(db, tenant, now(), days*workday_minutes(db,tenant))
    except ValueError as error:
        raise HTTPException(422, 'Проверьте рабочий календарь: ' + str(error))
    task = Task(tenant_id=tenant, source=kind, object_ref=ref, title=title[:200], role=role, priority=priority, due_at=deadline, sla_snapshot=snapshot)
    db.add(task)
    record_created(db,task,mode="domain_condition",source_kind="condition."+kind)
    return task


def resolve_task(db, tenant, kind, ref):
    for task in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.source == kind, Task.object_ref == ref, Task.status.not_in(['done', 'cancelled'])).with_for_update().execution_options(populate_existing=True)):
        change_status(db,task,task.version,'done',mode='domain_condition',source_kind='condition.'+kind)


def sku_required_systems(sku):
    return {'onec'} | {system for channel, system in [('WB', 'wb'), ('Ozon', 'ozon'), ('Яндекс Маркет', 'ym')] if channel in sku.channels}


def unit_economics(price, cost, fees_pct, logistics=Decimal(0), ad_pct=Decimal(0)):
    profit = money(price - cost - logistics - price * (fees_pct + ad_pct) / 100)
    return {'profit': str(profit), 'margin_pct': str(money(profit / price * 100)), 'break_even_ad_pct': str(money((price - cost - logistics) / price * 100 - fees_pct))}


def forecast(days, weeks=12, season=Decimal(1), *, training_days=56):
    # Days out of stock are missing demand observations, not zero sales.
    observed = [d for d in sorted(days, key=lambda d: d.day)[-training_days:] if d.stock > 0]
    if not observed:
        return {'daily': '0.00', 'weeks': [], 'reliable': False, 'observed_days': 0}
    weighted = sum(Decimal(d.units) * (i + 1) for i, d in enumerate(observed))
    daily = weighted / sum(range(1, len(observed) + 1)) * season
    return {'daily': str(money(daily)), 'weeks': [str(money(daily * 7))] * weeks, 'reliable': len(observed) >= 14, 'observed_days': len(observed)}


def recommend_quantity(daily, stock, in_transit, lead, safety, moq, pack, shelf):
    demand = Decimal(daily)
    target = max(Decimal(0), demand * (lead + safety) - stock - in_transit)
    if target == 0:
        return {'quantity': 0, 'reason': 'Запас достаточен', 'blocked': False}
    quantity = int((max(target, Decimal(moq)) / pack).to_integral_value(rounding=ROUND_CEILING)) * pack
    expiry_capacity = max(Decimal(0), demand * Decimal(shelf) * Decimal('0.5') - stock - in_transit)
    if quantity > expiry_capacity:
        return {'quantity': 0, 'reason': 'MOQ или упаковка превышает спрос до истечения срока годности', 'blocked': True}
    return {'quantity': quantity, 'reason': 'Прогноз × срок поставки и страховой запас − запас и товары в пути', 'blocked': False}
