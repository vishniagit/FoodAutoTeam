"""SQL workload facts; terminal timestamps come from registered transitions."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import and_, case, func, literal, or_, select
from ..models import Audit, Task
from ..norm_models import TaskTimeNorm
from ..workspace_models import Employee
from .task_visibility import task_predicates
from .pagination import utc

ACTIVE = ('open', 'in_progress', 'waiting')


def facts(db, user, as_of):
    tenant = user['tenant_id']
    visible = select(Task.id).where(*task_predicates(user), Task.created_at <= as_of)
    # Include malformed/unsupported last transitions too: they invalidate an
    # earlier plausible close rather than disappearing from the chronology.
    events = select(Audit.detail['id'].as_string().label('task_id'),
        Audit.created_at.label('event_at'), Audit.detail['from'].as_string().label('previous'),
        Audit.detail['to'].as_string().label('following')).where(
        Audit.tenant_id == tenant, Audit.action == 'task.status_changed',
        Audit.created_at <= as_of, Audit.detail['id'].as_string().in_(visible)).cte('workload_events')
    latest = select(events.c.task_id, func.max(events.c.event_at).label('event_at')).group_by(events.c.task_id).cte('latest_transition')
    terminal = select(events.c.task_id, latest.c.event_at,
        func.count().label('event_count'), func.min(events.c.previous).label('previous'),
        func.min(events.c.following).label('following')).join(latest,
        and_(events.c.task_id == latest.c.task_id, events.c.event_at == latest.c.event_at))
    terminal = terminal.group_by(events.c.task_id, latest.c.event_at).cte('terminal_transition')
    valid = and_(terminal.c.event_count == 1, terminal.c.following == Task.status,
        terminal.c.event_at >= Task.created_at,
        or_(and_(Task.status == 'done', terminal.c.previous.in_(('in_progress', 'waiting'))),
            and_(Task.status == 'cancelled', terminal.c.previous.in_(ACTIVE))))
    closed_at = case((valid, terminal.c.event_at), else_=None)
    task_type = func.coalesce(Task.type_code, Task.source)
    return (select(Task.id, Task.title, Task.role, Task.source, Task.status, Task.due_at,
        Task.created_at, closed_at.label('closed_at'),
        Employee.id.label('employee_id'), Employee.name.label('employee_name'),
        Employee.active.label('active_employee'),
        case((and_(Task.status.in_(ACTIVE), TaskTimeNorm.enabled.is_(True)), TaskTimeNorm.minutes), else_=None).label('norm_minutes'),
        case((Task.sla_snapshot['basis'].as_string() == 'business_minutes', 1), else_=0).label('business_sla'))
        .outerjoin(terminal, terminal.c.task_id == Task.id)
        .outerjoin(Employee, and_(Employee.id == Task.assignee_id, Employee.tenant_id == tenant))
        .outerjoin(TaskTimeNorm, and_(TaskTimeNorm.tenant_id == tenant, TaskTimeNorm.code == task_type))
        .where(*task_predicates(user), Task.created_at <= as_of).subquery('workload_facts'))


def columns(db, rows, as_of, days):
    start = as_of - timedelta(days=days)
    active = rows.c.status.in_(ACTIVE)
    done = and_(rows.c.status == 'done', rows.c.closed_at >= start, rows.c.closed_at <= as_of)
    cancelled = and_(rows.c.status == 'cancelled', rows.c.closed_at >= start, rows.c.closed_at <= as_of)
    def count(condition, name):
        return func.coalesce(func.sum(case((condition, 1), else_=0)), 0).label(name)
    elapsed = ((func.julianday(rows.c.closed_at) - func.julianday(rows.c.created_at)) * 24
        if db.bind.dialect.name == 'sqlite' else func.extract('epoch', rows.c.closed_at-rows.c.created_at) / 3600)
    return [count(active, 'active'), *(count(rows.c.status == status, status) for status in ACTIVE),
        count(and_(active, rows.c.due_at < as_of), 'overdue'), count(done, 'done_in_period'),
        count(cancelled, 'cancelled_in_period'),
        count(and_(rows.c.status.in_(('done', 'cancelled')), rows.c.closed_at.is_(None)), 'closed_without_event_basis'),
        func.avg(case((done, elapsed), else_=None)).label('observed_close_hours'),
        func.coalesce(func.sum(rows.c.norm_minutes), 0).label('planned_minutes'),
        count(rows.c.norm_minutes.is_not(None), 'tasks_with_norm'),
        func.coalesce(func.sum(rows.c.business_sla), 0).label('business_sla_tasks')]


def present_metrics(row):
    result = {key: int(row[key]) for key in ('active', *ACTIVE, 'overdue', 'done_in_period',
        'cancelled_in_period', 'closed_without_event_basis', 'tasks_with_norm', 'business_sla_tasks')}
    result['observed_close_hours'] = round(float(row['observed_close_hours']), 2) if row['observed_close_hours'] is not None else None
    result['effort'] = {'planned_minutes': format(Decimal(str(row['planned_minutes'])), '.2f'),
        'tasks_with_norm': result.pop('tasks_with_norm'), 'basis': 'current_configured_norms', 'saved_labour_hours': None}
    result['effort']['tasks_without_norm'] = result['active'] - result['effort']['tasks_with_norm']
    return result


def group_fields(rows, group):
    if group == 'role': return rows.c.role.label('key'), rows.c.role.label('label'), literal(None).label('active_employee')
    if group == 'type': return rows.c.source.label('key'), rows.c.source.label('label'), literal(None).label('active_employee')
    return (case((rows.c.employee_id.is_(None), literal('0:')), else_=literal('1:') + rows.c.employee_id).label('key'),
        func.coalesce(rows.c.employee_name, 'Очередь роли / без исполнителя').label('label'), rows.c.active_employee)


def overdue_row(row, as_of):
    return {'id': row['id'], 'title': row['title'], 'role': row['role'], 'source': row['source'],
        'status': row['status'], 'due_at': utc(row['due_at']).isoformat(), 'assignee_name': row['employee_name'],
        'overdue_hours': round((as_of-utc(row['due_at'])).total_seconds()/3600, 2)}
