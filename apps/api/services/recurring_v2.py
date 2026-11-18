"""Recurring tasks: a schedule (every day, a weekday or a day of the month) and
the worker step that sets the next task. One open task per schedule: while the
last one is open, the next is not added on top of it."""
from ..security import effective_roles
from datetime import datetime, time, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session
from ..models import SKU, Task, now
from ..security import ROLES, permissions
from ..workspace_v2_models import WorkspaceTaskSchedule as Schedule
from .task_transitions import record_created
from .tasks_v2 import ZONE, ACTIVE
from .audit import log

SOURCE = 'recurring'
WEEKDAYS = ('понедельник', 'вторник', 'среду', 'четверг', 'пятницу', 'субботу', 'воскресенье')


def today():
    return now().astimezone(ZONE).date()


def on_or_after(s, day, config=None):
    """First occurrence, including a shifted nominal date before `day`."""
    import calendar
    from ..domains.business_calendar import presentation
    from .calendar_presets import working_day
    config = config or presentation(None)
    def move(candidate):
        for _ in range(367):
            if working_day(config, candidate): return candidate
            candidate += timedelta(days=1)
        raise HTTPException(422, 'В календаре нет рабочего дня в течение года')
    if s.every == 'workday': return move(day)
    if s.every == 'day': return move(day) if getattr(s, 'move_to_workday', False) else day
    if s.every == 'interval':
        anchor = s.anchor_on or s.next_on or day
        interval = s.interval_days or 1
        candidate = day + timedelta(days=(interval - (day-anchor).days % interval) % interval)
        return move(candidate) if s.move_to_workday else candidate
    # A nominal weekend may have been shifted into the requested range.
    start = day - timedelta(days=31) if getattr(s, 'move_to_workday', False) else day
    for offset in range(400):
        candidate = start + timedelta(days=offset)
        if s.every == 'week':
            if candidate.weekday() not in (getattr(s, 'weekdays', None) or [s.weekday]): continue
        else:
            last = calendar.monthrange(candidate.year, candidate.month)[1]
            target = candidate.replace(day=last if s.monthday in (0, -1) else min(s.monthday, last))
            if s.monthday == -1:
                while not working_day(config, target): target -= timedelta(days=1)
            if candidate != target: continue
        shifted = move(candidate) if getattr(s, 'move_to_workday', False) else candidate
        if shifted >= day: return shifted
    raise HTTPException(422, 'Следующий повтор вне горизонта года')


def next_from_last(db, s, day, config):
    from .sla import utc
    last = db.scalar(select(Task).where(Task.tenant_id == s.tenant_id, Task.id == s.last_task_id)) if s.last_task_id else None
    if last:
        day = max(day, utc(last.created_at).astimezone(ZONE).date() + timedelta(days=1))
    return on_or_after(s, day, config)


def described(s):
    if s.every == 'workday': return 'каждый рабочий день'
    if s.every == 'day': return 'каждый день'
    if s.every == 'interval': return f'каждые {s.interval_days} дн.'
    if s.every == 'week' and getattr(s, 'weekdays', None): return 'еженедельно: '+', '.join(WEEKDAYS[d] for d in s.weekdays)
    if s.every == 'week': return ('каждое ' if s.weekday == 6 else 'каждую ' if s.weekday in (2, 4, 5) else 'каждый ')+WEEKDAYS[s.weekday]
    if s.monthday == 0: return 'последний день месяца'
    if s.monthday == -1: return 'последний рабочий день месяца'
    return f'каждый месяц, {s.monthday}-го числа'


def ref(s):
    # Starting with the product id lets the queue show the product.
    return (s.sku_id+':' if s.sku_id else '')+s.id


def deadline(day, due_days):
    return datetime.combine(day+timedelta(days=due_days), time(18), tzinfo=ZONE).astimezone(timezone.utc)


def tick(engine, instant=None):
    """Set the task of every schedule due today. A claim on the schedule version
    keeps two workers from setting the same task."""
    created = skipped = 0
    with Session(engine) as db:
        day = (instant or now()).astimezone(ZONE).date()
        for s in list(db.scalars(select(Schedule).where(Schedule.active.is_(True), Schedule.next_on <= day))):
            from ..domains.business_calendar import calendar_for, calculate_deadline
            config = calendar_for(db, s.tenant_id)
            occurrence = next_from_last(db, s, day, config)
            if occurrence != day:
                following = occurrence
                claimed = db.execute(update(Schedule).where(Schedule.id==s.id, Schedule.version==s.version).values(version=s.version+1,next_on=following), execution_options={'synchronize_session':False}).rowcount
                if claimed:log(db, {'id':'system:recurring','tenant_id':s.tenant_id}, 'task_schedule.calendar_shifted', {'id':s.id,'next_on':following.isoformat()})
                db.commit();continue
            following = on_or_after(s, day+timedelta(days=1), config)
            claimed = db.execute(update(Schedule).where(Schedule.id == s.id, Schedule.version == s.version)
                                 .values(version=s.version+1, next_on=following), execution_options={'synchronize_session': False}).rowcount
            if not claimed: db.rollback(); continue
            open_task = db.scalar(select(Task.id).where(Task.tenant_id == s.tenant_id, or_(Task.schedule_id == s.id, (Task.source == SOURCE) & (Task.object_ref == ref(s))), Task.status.in_(ACTIVE)))
            if not open_task:
                open_task = db.scalar(select(Task.id).where(Task.tenant_id == s.tenant_id, Task.schedule_id == s.id, Task.schedule_on == day))
            if open_task:
                skipped += 1
            else:
                task = Task(tenant_id=s.tenant_id, title=s.title, role=s.role, priority=s.priority, source=SOURCE, object_ref=ref(s), due_at=deadline(day, s.due_days),
                            schedule_id=s.id, schedule_on=day, assignee_id=s.assignee_id,
                            checklist=[{'key': f'step_{i+1}', 'label': label, 'done': False} for i, label in enumerate(s.checklist or [])])
                if config:
                    zone = ZONE if config['timezone']=='Europe/Moscow' else timezone.utc
                    started = (datetime.combine(day, time(), tzinfo=zone)+timedelta(minutes=config['start_minute'])).astimezone(timezone.utc)
                    # Zero means the launch day; one means the next working day.
                    minutes = (s.due_days+1) * (config['end_minute'] - config['start_minute'])
                    task.due_at = calculate_deadline(config, started, minutes)['due_at']
                    task.sla_snapshot = {**{k:v for k,v in (task.sla_snapshot or {}).items() if k == 'platform'}, 'basis':'business_minutes','work_minutes':minutes,'calendar':config,'started_at':started.isoformat(),'due_at':task.due_at.isoformat()}
                task.created_at = instant or now()
                db.add(task)
                record_created(db, task, mode='rule', source_kind='schedule.recurring')
                db.execute(update(Schedule).where(Schedule.id == s.id).values(last_task_id=task.id), execution_options={'synchronize_session': False})
                created += 1
            log(db, {'id':'system:recurring','tenant_id':s.tenant_id}, 'task_schedule.ticked', {'id':s.id,'next_on':following.isoformat(),'created_task':task.id if not open_task else None})
            db.commit()
    return {'created': created, 'skipped': skipped}


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def view(s, tasks, skus):
    task = tasks.get(ref(s))
    return {'id': s.id, 'title': s.title, 'role': s.role, 'role_name': ROLES.get(s.role, s.role), 'priority': s.priority, 'every': s.every,
            'weekdays': s.weekdays, 'interval_days': s.interval_days, 'anchor_on': s.anchor_on.isoformat() if s.anchor_on else None, 'assignee_id': s.assignee_id,
            'weekday': s.weekday, 'monthday': s.monthday, 'move_to_workday': s.move_to_workday, 'due_days': s.due_days, 'active': s.active, 'next_on': s.next_on.isoformat() if s.active else None,
            'described': described(s), 'version': s.version, 'steps': list(s.checklist or []), 'product': {'id': s.sku_id, 'name': skus[s.sku_id]} if s.sku_id in skus else None,
            'open_task': {'id': task.id, 'status': task.status, 'due_at': task.due_at.isoformat()} if task else None}


def listing(db, user, sku_id=None):
    query = select(Schedule).where(Schedule.tenant_id == user['tenant_id']).order_by(Schedule.active.desc(), Schedule.title)
    if sku_id: query = query.where(Schedule.sku_id == sku_id)
    if not manager(user):
        query = query.where(or_(Schedule.role.in_(effective_roles(user)), Schedule.author == user['id']) if 'catalog.write' in permissions(user) else Schedule.role.in_(effective_roles(user)))
    rows = list(db.scalars(query))
    tasks = {t.object_ref: t for t in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == SOURCE, Task.status.in_(ACTIVE)))}
    ids = {s.sku_id for s in rows if s.sku_id}
    skus = dict(db.execute(select(SKU.id, SKU.name).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids))).all()) if ids else {}
    return {'items': [view(s, tasks, skus) for s in rows], 'can_write': 'tasks.write' in permissions(user)}


def check(db, user, body):
    if body.role not in ROLES: raise HTTPException(422, 'Неверная роль')
    # As for a one-off task about a product: catalog people set it for any role.
    product_people = bool(body.sku_id) and 'catalog.write' in permissions(user)
    if not manager(user) and not product_people and body.role not in effective_roles(user): raise HTTPException(403, 'Можно ставить задачи только для своей роли')
    if body.every == 'week' and body.weekday is None and not body.weekdays: raise HTTPException(422, 'Выберите день недели')
    if body.every == 'month' and body.monthday is None: raise HTTPException(422, 'Выберите число месяца')
    if body.sku_id and not db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == body.sku_id)): raise HTTPException(404, 'Товар не найден')
    if body.assignee_id:
        from .task_access import assignee
        person = assignee(db, body.assignee_id, body.role, user['tenant_id'])
        if not manager(user) and person.subject != user['id']: raise HTTPException(403, 'Можно назначить серию только себе')


def fields(body):
    return {'title': body.title.strip(), 'role': body.role, 'priority': body.priority, 'every': body.every,
            'weekday': body.weekday if body.every == 'week' else None, 'monthday': body.monthday if body.every == 'month' else None,
            'move_to_workday': body.move_to_workday, 'due_days': body.due_days, 'sku_id': body.sku_id or None, 'active': body.active,
            'checklist': [step.strip() for step in body.steps if step.strip()],
            'weekdays': sorted(set(body.weekdays)) if body.every == 'week' else [],
            'interval_days': body.interval_days, 'anchor_on': body.anchor_on or today(), 'assignee_id': body.assignee_id}


def create(db, user, body):
    check(db, user, body)
    s = Schedule(tenant_id=user['tenant_id'], author=user['id'], **fields(body))
    from ..domains.business_calendar import calendar_for
    s.next_on = next_from_last(db, s, today(), calendar_for(db,user['tenant_id']))
    db.add(s); db.flush()
    log(db, user, 'task_schedule.created', {'id': s.id, 'title': s.title, 'every': described(s)})
    return s


def edit(db, user, schedule_id, body):
    s = db.scalar(select(Schedule).where(Schedule.tenant_id == user['tenant_id'], Schedule.id == schedule_id).with_for_update())
    if not s or (not manager(user) and s.role not in effective_roles(user) and not (s.author == user['id'] and 'catalog.write' in permissions(user))): raise HTTPException(404, 'Расписание не найдено')
    check(db, user, body)
    if s.version != body.version: raise HTTPException(409, 'Расписание изменилось. Обновите страницу')
    before = {'title': s.title, 'every': described(s), 'active': s.active}
    for k, v in fields(body).items(): setattr(s, k, v)
    s.version += 1
    if s.active:
        from ..domains.business_calendar import calendar_for
        s.next_on = next_from_last(db, s, today(), calendar_for(db,user['tenant_id']))
    log(db, user, 'task_schedule.updated', {'id': s.id, 'before': before, 'after': {'title': s.title, 'every': described(s), 'active': s.active}})
    return s
