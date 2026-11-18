"""Standalone preparation router; scheduled role profiles are not personal actors."""
from ..security import effective_roles
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, Request
from sqlalchemy import select, and_, or_
from ..automatic_capture_models import CapturePolicy as Policy, CaptureEvidence as Evidence, CaptureConfiguration as Configuration
from ..security import db_session, require, permissions
from ..models import now
from ..services import automatic_capture as service
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc

router = APIRouter(prefix='/automatic-capture', tags=['automatic-capture-preparation'])
Identity = Annotated[str, Path(min_length=1, max_length=100)]


@router.get('/policies-page')
def policies(response: Response, limit: int = Query(25, ge=1, le=100),
             cursor: str | None = Query(None, max_length=2048), user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    scope = fingerprint('automatic-capture-policies', user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), {})
    try:
        bookmark = decode(cursor, scope) if cursor else None
    except CursorError as error:
        raise HTTPException(422, str(error)) from None
    at = bookmark.as_of if bookmark else utc(now())
    query = select(Policy.id, Policy.kind, Policy.profile_role, Policy.version, Policy.enabled, Policy.created_at,
                   Policy.last_attempt_at).where(Policy.tenant_id == user['tenant_id'], Policy.created_at <= at)
    manager = bool(effective_roles(user) & {'head', 'admin'})
    if not manager:
        query = query.where(Policy.kind == 'role_dashboard', Policy.profile_role.in_(effective_roles(user)))
    if 'finance.read' not in permissions(user):
        query = query.where(Policy.requires_finance.is_(False), Policy.kind != 'monthly_adoption')
    if bookmark:
        query = query.where(or_(Policy.created_at < bookmark.created_at,
            and_(Policy.created_at == bookmark.created_at, Policy.id < bookmark.identity)))
    rows = db.execute(query.order_by(Policy.created_at.desc(), Policy.id.desc()).limit(limit + 1)).mappings().all()
    more = len(rows) > limit
    rows = rows[:limit]
    token = encode(Cursor(utc(rows[-1]['created_at']), rows[-1]['id'], at, scope)) if more else None
    return {'items': [dict(row) for row in rows], 'has_more': more, 'next_cursor': token, 'limit': limit, 'as_of': at, 'cursor_signed': False}


@router.get('/options')
def options(response: Response, user=Depends(require('automation.write')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    if not effective_roles(user) & {'head', 'admin'}:
        raise HTTPException(403, 'Manager configuration only')
    profiles = [service.profile(role) for role in service.ROLES
                if service.PERMISSIONS[role] <= permissions(user)]
    try:
        calendar = service.calendar(db, user['tenant_id'])
    except HTTPException:
        calendar = None
    return {'profiles': profiles, 'calendar': calendar, 'default_enabled': False,
            'kinds': ['monthly_adoption', 'role_dashboard'], 'personal_impersonation': False, 'external_writes': 0}


@router.post('/policies', status_code=201)
def create(body: service.Settings, request: Request, response: Response, user=Depends(require('automation.write'))):
    response.headers['Cache-Control'] = 'no-store'
    return service.save(request.app.state.engine, user, body)


@router.put('/policies/{identity}')
def update(identity: Identity, body: service.Settings, request: Request, response: Response, user=Depends(require('automation.write'))):
    response.headers['Cache-Control'] = 'no-store'
    return service.save(request.app.state.engine, user, body, identity)


@router.get('/policies/{identity}')
def current(identity: Identity, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.present_policy(service.own_policy(db, user, identity))


@router.get('/policies/{identity}/history-page')
def history(identity: Identity, response: Response, limit: int = Query(25, ge=1, le=100),
            cursor: str | None = Query(None, max_length=2048), user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    service.own_policy(db, user, identity)
    scope = fingerprint('automatic-capture', user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), {'policy': identity})
    try:
        bookmark = decode(cursor, scope) if cursor else None
    except CursorError as error:
        raise HTTPException(422, str(error)) from None
    at = bookmark.as_of if bookmark else utc(now())
    query = select(Evidence.id, Evidence.policy_id, Evidence.kind, Evidence.profile_role, Evidence.business_period,
                   Evidence.policy_version, Evidence.created_at).where(Evidence.tenant_id == user['tenant_id'],
                   Evidence.policy_id == identity, Evidence.created_at <= at)
    if bookmark:
        query = query.where(or_(Evidence.created_at < bookmark.created_at,
            and_(Evidence.created_at == bookmark.created_at, Evidence.id < bookmark.identity)))
    rows = db.execute(query.order_by(Evidence.created_at.desc(), Evidence.id.desc()).limit(limit + 1)).mappings().all()
    more = len(rows) > limit
    rows = rows[:limit]
    token = encode(Cursor(utc(rows[-1]['created_at']), rows[-1]['id'], at, scope)) if more else None
    return {'items': [dict(row) for row in rows], 'has_more': more, 'next_cursor': token, 'limit': limit,
            'as_of': at, 'cursor_signed': False, 'scope': 'declared_role_profile_not_personal'}


@router.get('/history/{identity}')
def exact(identity: Identity, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.evidence_exact(db, user, identity)


@router.post('/policies/{identity}/preview')
def preview(identity: Identity, request: Request, response: Response, user=Depends(require('tasks.read'))):
    response.headers['Cache-Control'] = 'no-store'
    return service.preview(request.app.state.engine, user, identity)


@router.get('/policies/{identity}/configuration-history-page')
def configuration_history(identity: Identity, response: Response, limit: int = Query(25, ge=1, le=100),
                          cursor: str | None = Query(None, max_length=2048), user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    service.own_policy(db, user, identity)
    scope = fingerprint('automatic-capture-configuration', user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), {'policy': identity})
    try:
        bookmark = decode(cursor, scope) if cursor else None
    except CursorError as error:
        raise HTTPException(422, str(error)) from None
    at = bookmark.as_of if bookmark else utc(now())
    query = select(Configuration.id, Configuration.policy_id, Configuration.version, Configuration.created_at).where(
        Configuration.tenant_id == user['tenant_id'], Configuration.policy_id == identity, Configuration.created_at <= at)
    if bookmark:
        query = query.where(or_(Configuration.created_at < bookmark.created_at,
            and_(Configuration.created_at == bookmark.created_at, Configuration.id < bookmark.identity)))
    rows = db.execute(query.order_by(Configuration.created_at.desc(), Configuration.id.desc()).limit(limit + 1)).mappings().all()
    more = len(rows) > limit
    rows = rows[:limit]
    token = encode(Cursor(utc(rows[-1]['created_at']), rows[-1]['id'], at, scope)) if more else None
    return {'items': [dict(row) for row in rows], 'has_more': more, 'next_cursor': token, 'limit': limit, 'as_of': at, 'cursor_signed': False}


@router.get('/policies/{identity}/configuration-history/{evidence_id}')
def configuration_detail(identity: Identity, evidence_id: Annotated[str, Path(min_length=1, max_length=100)], response: Response,
                         user=Depends(require('automation.write')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.configuration_exact(db, user, identity, evidence_id)
