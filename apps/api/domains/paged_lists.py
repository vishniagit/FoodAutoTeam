"""Additive bounded lists. Legacy routes remain unchanged.

created_at upper bounds exclude ordinary later insertions; mutable statuses and
backdated inserts mean this is a bookmark, not a repeatable-read snapshot.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import load_only

from ..models import Audit, Notification, SKU, Task, now
from ..security import db_session, permissions, require, ROLES
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.task_visibility import query_visible_tasks
from ..services.task_presenter import task_dict
from ..services.search import contains_text
from ..workspace_models import Employee
from .catalog import product_dict,catalog_read_query
from ..services.access_scope_guard import context_for_actor,sku_predicates
from .notifications import visible_query

router = APIRouter(tags=['paged-lists'])


def clean_search(q):
    if q is None:
        return None
    q = q.strip()
    if not q:
        raise HTTPException(422, 'Search cannot be blank')
    return q


def present_tasks(records, db, user):
    identities = {row.assignee_id for row in records if row.assignee_id}
    employees = {row.id: row for row in db.scalars(select(Employee).where(
        Employee.tenant_id == user['tenant_id'], Employee.id.in_(identities)))} if identities else {}
    return [task_dict(row, db, user, employee=employees.get(row.assignee_id)) for row in records]


def page(db, user, endpoint, query, model, filters, limit, token, serializer, response):
    digest = fingerprint(endpoint, user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), filters)
    try:
        bookmark = decode(token, digest) if token is not None else None
    except CursorError as error:
        raise HTTPException(422, str(error)) from None
    at = bookmark.as_of if bookmark else utc(now())
    query = query.where(model.created_at <= at)
    if bookmark:
        query = query.where(or_(model.created_at < bookmark.created_at,
            and_(model.created_at == bookmark.created_at, model.id < bookmark.identity)))
    records = db.scalars(query.order_by(model.created_at.desc(), model.id.desc()).limit(limit + 1)).all()
    has_more = len(records) > limit
    records = records[:limit]
    next_cursor = None
    if has_more:
        last = records[-1]
        try:
            next_cursor = encode(Cursor(utc(last.created_at), last.id, at, digest))
        except CursorError:
            raise HTTPException(422, 'Cannot create pagination bookmark') from None
    response.headers['Cache-Control'] = 'no-store'
    return {'items': serializer(records), 'next_cursor': next_cursor,
            'has_more': has_more, 'limit': limit, 'as_of': at.isoformat(),
            'consistency': 'created_at_upper_bound_current_rows_not_snapshot', 'cursor_signed': False}


@router.get('/tasks-page')
def tasks_page(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
               status: Literal['open', 'in_progress', 'waiting', 'done', 'cancelled'] | None = None,
               q: str | None = Query(None, min_length=1, max_length=120),
               role: str | None = Query(None, min_length=1, max_length=40),
               source: str | None = Query(None, min_length=1, max_length=100, pattern=r'^[A-Za-z0-9_.:-]+$'),
               user=Depends(require('tasks.read')), db=Depends(db_session)):
    if role is not None and role not in ROLES:
        raise HTTPException(422, 'Unknown task role')
    q = clean_search(q)
    query = query_visible_tasks(user)
    if q is not None:
        query = query.where(Task.title.contains(q, autoescape=True))
    for column, value in [(Task.status, status), (Task.role, role), (Task.source, source)]:
        if value is not None:
            query = query.where(column == value)
    return page(db, user, 'tasks', query, Task, {'status': status, 'role': role, 'source': source, 'q': q},
                limit, cursor, lambda records: present_tasks(records, db, user), response)


@router.get('/audit-page')
def audit_page(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
               action: str | None = Query(None, min_length=1, max_length=120, pattern=r'^[A-Za-z0-9_.:-]+$'),
               user=Depends(require('audit.read')), db=Depends(db_session)):
    query = select(Audit).where(Audit.tenant_id == user['tenant_id'])
    if action is not None:
        query = query.where(Audit.action == action)
    return page(db, user, 'audit', query, Audit, {'action': action}, limit, cursor,
                lambda records: [{k: getattr(row, k) for k in ('id', 'actor', 'action', 'detail', 'created_at')} for row in records], response)


@router.get('/notifications-page')
def notifications_page(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
                       unread: bool | None = None, resolved: bool | None = None,
                       user=Depends(require('notifications.read')), db=Depends(db_session)):
    query = visible_query(user)
    for column, value in [(Notification.read_at, unread), (Notification.resolved_at, resolved)]:
        if value is not None:
            is_null = value if column is Notification.read_at else not value
            query = query.where(column.is_(None) if is_null else column.is_not(None))
    return page(db, user, 'notifications', query, Notification, {'unread': unread, 'resolved': resolved}, limit, cursor,
                lambda records: [{k: getattr(row, k) for k in ('id', 'kind', 'object_ref', 'role', 'title', 'event_count', 'read_at', 'resolved_at', 'created_at')} for row in records], response)


@router.get('/catalog-page')
def catalog_page(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
                 status: Literal['draft', 'active', 'archived'] | None = None,
                 q: str | None = Query(None, min_length=1, max_length=120),
                 category: str | None = Query(None, min_length=1, max_length=100),
                 user=Depends(require('catalog.read')), db=Depends(db_session)):
    q = clean_search(q)
    context=context_for_actor(user)
    query=catalog_read_query(db,user)
    if q is not None:
        query = query.where(contains_text(db, (SKU.name, SKU.code, SKU.brand), q))
    for column, value in [(SKU.status, status), (SKU.category, category)]:
        if value is not None:
            query = query.where(column == value)
    return page(db, user, 'catalog', query, SKU, {'status': status, 'category': category, 'q': q,'access_policy_hash':context.policy_hash}, limit, cursor,
                lambda records: [product_dict(row, user) for row in records], response)


@router.get('/catalog-options/{sku_id}')
def catalog_option(response: Response, sku_id: str = Path(min_length=1, max_length=100),
                   user=Depends(require('catalog.read')), db=Depends(db_session)):
    row = db.execute(select(SKU.id, SKU.code, SKU.name, SKU.version, SKU.status).where(
        *sku_predicates(db,context_for_actor(user)), SKU.id == sku_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, 'Товар не найден в вашей организации')
    response.headers['Cache-Control'] = 'no-store'
    return dict(row)
