"""Read-only task workload. Calendar elapsed times are observations, not labour hours."""
from ..security import effective_roles
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from ..models import now
from ..workspace_models import Employee
from ..norm_models import TaskTimeNorm
from .time_norms import planning
from ..security import db_session, require

router = APIRouter(prefix='/workload', tags=['workload'])
ACTIVE = {'open', 'in_progress', 'waiting'}


def utc(value: datetime):
    # SQLite returns naive datetimes; persisted timestamps are UTC.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def metrics(tasks, start, as_of, norms=None):
    active = [t for t in tasks if t.status in ACTIVE]
    closed = [t for t in tasks if t.status == 'done' and start <= utc(t.updated_at) <= as_of]
    cancelled = [t for t in tasks if t.status == 'cancelled' and start <= utc(t.updated_at) <= as_of]
    # Updated_at is the last mutation, not a dedicated completion timestamp.
    durations = [max(0, (utc(t.updated_at) - utc(t.created_at)).total_seconds()) / 3600 for t in closed]
    return {
        'effort': planning(tasks, norms or {}),
        'active': len(active),
        'open': sum(t.status == 'open' for t in active),
        'in_progress': sum(t.status == 'in_progress' for t in active),
        'waiting': sum(t.status == 'waiting' for t in active),
        'overdue': sum(bool(t.due_at and utc(t.due_at) < as_of) for t in active),
        'done_in_period': len(closed),
        'cancelled_in_period': len(cancelled),
        'observed_close_hours': round(sum(durations) / len(durations), 2) if durations else None,
    }


@router.get('')
def workload(response: Response, days: int = Query(default=30),
             user=Depends(require('tasks.read')), team_user=Depends(require('team.read')),
             db=Depends(db_session)):
    # Import lazily to reuse the exact /tasks policy without a main/router import cycle.
    from ..main import visible_tasks
    if days not in {7, 30, 90}:
        raise HTTPException(422, 'Период должен быть 7, 30 или 90 дней')
    as_of = utc(now())
    start = as_of - timedelta(days=days)
    tasks = visible_tasks(db, user)
    norms = {row.code: row for row in db.scalars(select(TaskTimeNorm).where(TaskTimeNorm.tenant_id == user['tenant_id']))}
    employees = {e.id: e for e in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id']))}
    role_groups, source_groups, person_groups = {}, {}, {}
    for task in tasks:
        role_groups.setdefault(task.role, []).append(task)
        source_groups.setdefault(task.source, []).append(task)
        # Broken or cross-tenant references never reveal IDs/names from another tenant.
        identity = task.assignee_id if task.assignee_id in employees else None
        person_groups.setdefault(identity, []).append(task)
    overdue = sorted((t for t in tasks if t.status in ACTIVE and t.due_at and utc(t.due_at) < as_of), key=lambda t: (utc(t.due_at), t.id))
    response.headers['Cache-Control'] = 'no-store'
    return {
        'as_of': as_of.isoformat(), 'period_start': start.isoformat(), 'days': days,
        'scope': 'all_visible_tenant_tasks' if effective_roles(user) & {'head', 'admin', 'viewer'} else 'own_roles',
        'summary': metrics(tasks, start, as_of, norms),
        'business_sla_tasks': sum(t.sla_snapshot.get('basis') == 'business_minutes' for t in tasks),
        'by_role': [{'role': key, **metrics(group, start, as_of, norms)} for key, group in sorted(role_groups.items())],
        'by_type': [{'source': key, **metrics(group, start, as_of, norms)} for key, group in sorted(source_groups.items())],
        'by_person': [{'employee_id': key, 'name': employees[key].name if key else 'Очередь роли / без исполнителя',
                       'active_employee': employees[key].active if key else None, **metrics(group, start, as_of, norms)}
                      for key, group in sorted(person_groups.items(), key=lambda item: (item[0] is None, employees[item[0]].name if item[0] else ''))],
        'overdue_tasks': [{'id': t.id, 'title': t.title, 'role': t.role, 'source': t.source, 'status': t.status,
                           'due_at': utc(t.due_at).isoformat(),
                           'assignee_name': employees[t.assignee_id].name if t.assignee_id in employees else None,
                           'overdue_hours': round((as_of - utc(t.due_at)).total_seconds() / 3600, 2)} for t in overdue],
        'limitations': {
            'active_window': 'all_current_backlog', 'closed_window': 'last_updated_at_in_period',
            'duration': 'updated_at_minus_created_at_calendar_hours_proxy',
            'work_calendar': False, 'deadline_calendar': 'frozen_task_deadlines_only', 'saved_labour_hours': None,
        },
    }
