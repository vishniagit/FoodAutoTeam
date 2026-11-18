"""Bounded workload pages preserving the existing task visibility policy."""
from ..security import effective_roles
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, or_, select
from ..models import Task, now
from ..workspace_models import Employee
from ..services.task_visibility import task_predicates
from ..security import db_session, require, permissions
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.workload_reads import ACTIVE, columns, facts, group_fields, overdue_row, present_metrics

router = APIRouter(prefix='/workload', tags=['workload'])


def context(user, days, endpoint, cursor, response, group=None):
    if days not in (7, 30, 90): raise HTTPException(422, 'Период должен быть 7, 30 или 90 дней')
    response.headers['Cache-Control'] = 'no-store'
    fp = fingerprint(endpoint, user['tenant_id'], user['id'], user['roles'],
        sorted(permissions(user)), {'days': str(days), 'group': group})
    try: bookmark = decode(cursor, fp) if cursor else None
    except CursorError as exc: raise HTTPException(422, str(exc)) from None
    return (bookmark.as_of if bookmark else utc(now())), fp, bookmark


def pagination(items, limit, as_of, fp, timestamp, identity):
    has_more = len(items) > limit
    items = items[:limit]
    try:
        next_cursor = encode(Cursor(timestamp(items[-1]), identity(items[-1]), as_of, fp)) if has_more else None
    except CursorError: raise HTTPException(422, 'Некорректные основания страницы; проверьте исходные данные') from None
    return items, has_more, next_cursor


@router.get('/summary')
def summary(response: Response, days: int = 30, user=Depends(require('tasks.read')),
            team_user=Depends(require('team.read')), db=Depends(db_session)):
    as_of, _, _ = context(user, days, 'workload-summary', None, response)
    rows = facts(db, user, as_of)
    metrics = present_metrics(db.execute(select(*columns(db, rows, as_of, days))).mappings().one())
    return {'as_of': as_of.isoformat(), 'period_start': (as_of-timedelta(days=days)).isoformat(), 'days': days,
        'scope': 'all_visible_tenant_tasks' if effective_roles(user) & {'head', 'admin', 'viewer'} else 'own_roles',
        'summary': metrics, 'limitations': {'closed_window': 'latest_unambiguous_registered_status_event',
        'duration': 'calendar_hours_created_to_registered_close_not_labour', 'saved_labour_hours': None,
        'missing_event_dates': 'unknown_not_inferred_from_updated_at', 'snapshot': 'current_rows_not_repeatable_read'}}


@router.get('/groups-page')
def groups(response: Response, group: Literal['person', 'role', 'type'] = 'person', days: int = 30,
           limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
           user=Depends(require('tasks.read')), team_user=Depends(require('team.read')), db=Depends(db_session)):
    as_of, fp, bookmark = context(user, days, 'workload-groups', cursor, response, group)
    rows = facts(db, user, as_of)
    key, label, active_employee = group_fields(rows, group)
    grouped = select(key, label, active_employee, *columns(db, rows, as_of, days)).group_by(key, label, active_employee).subquery()
    query = select(grouped)
    if bookmark: query = query.where(grouped.c.key > bookmark.identity)
    data = list(db.execute(query.order_by(grouped.c.key).limit(limit+1)).mappings())
    data, has_more, next_cursor = pagination(data, limit, as_of, fp, lambda row: as_of, lambda row: row['key'])
    return {'items': [{'key': row['key'], 'label': row['label'], 'active_employee': row['active_employee'],
        **present_metrics(row)} for row in data], 'as_of': as_of.isoformat(), 'group': group, 'days': days,
        'has_more': has_more, 'next_cursor': next_cursor}


@router.get('/overdue-page')
def overdue(response: Response, days: int = 30, limit: int = Query(25, ge=1, le=100),
            cursor: str | None = Query(None, max_length=2048), user=Depends(require('tasks.read')),
            team_user=Depends(require('team.read')), db=Depends(db_session)):
    as_of, fp, bookmark = context(user, days, 'workload-overdue', cursor, response)
    query = select(Task.id, Task.title, Task.role, Task.source, Task.status, Task.due_at,
        Employee.name.label('employee_name')).outerjoin(Employee,
        and_(Employee.id == Task.assignee_id, Employee.tenant_id == user['tenant_id'])).where(
        *task_predicates(user), Task.created_at <= as_of, Task.status.in_(ACTIVE), Task.due_at < as_of)
    if bookmark: query = query.where(or_(Task.due_at > bookmark.created_at,
        and_(Task.due_at == bookmark.created_at, Task.id > bookmark.identity)))
    data = list(db.execute(query.order_by(Task.due_at, Task.id).limit(limit+1)).mappings())
    data, has_more, next_cursor = pagination(data, limit, as_of, fp, lambda row: utc(row['due_at']), lambda row: row['id'])
    return {'items': [overdue_row(row, as_of) for row in data], 'as_of': as_of.isoformat(),
        'has_more': has_more, 'next_cursor': next_cursor}
