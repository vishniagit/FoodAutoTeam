"""Manage local cookie sessions. Identity-provider and bearer tokens are independent."""
from ..security import effective_roles
import hashlib
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, delete
from ..models import DemoSession, OIDCSession, now
from ..security import actor, db_session, demo_enabled
from ..services.audit import log

router = APIRouter(prefix='/sessions', tags=['sessions'])


def administrator(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def current_hash(request):
    # A bearer-authenticated request does not use the accompanying cookie identity.
    if request.headers.get('authorization', '').startswith('Bearer '): return None
    token = request.cookies.get('slim_session')
    return hashlib.sha256(token.encode()).hexdigest() if token else None


def conditions(model, user, tenant_scope=False):
    if model is OIDCSession:
        result = [OIDCSession.tenant_id == user['tenant_id'], OIDCSession.expires_at > now()]
        if not tenant_scope:
            if user['demo']: return None
            result.append(OIDCSession.subject == user['id'])
        return result
    if user['tenant_id'] != 'demo' or not demo_enabled(): return None
    if tenant_scope: return [DemoSession.expires_at > now()]
    if not user['demo'] or not user['id'].startswith('demo:'): return None
    return [DemoSession.role == user['id'][5:], DemoSession.expires_at > now()]


def sessions(db, user, scope='own'):
    result = []
    for kind, model in [('oidc', OIDCSession), ('demo', DemoSession)]:
        filters = conditions(model, user, scope == 'tenant')
        if filters is not None:
            result.extend((kind, row) for row in db.scalars(select(model).where(*filters).order_by(model.expires_at)))
    return result


@router.get('')
def list_sessions(request: Request, response: Response, scope: Literal['own', 'tenant'] = 'own',
                  user=Depends(actor), db=Depends(db_session)):
    if scope == 'tenant' and not administrator(user): raise HTTPException(403, 'Сессии команды доступны руководителю')
    active = current_hash(request)
    response.headers['Cache-Control'] = 'no-store'
    return {'scope': scope, 'can_manage_tenant': administrator(user),
        'sessions': [{'id': row.public_id, 'kind': kind, 'subject': row.subject if kind == 'oidc' else 'demo:'+row.role,
            'roles': row.roles if kind == 'oidc' else [row.role], 'expires_at': row.expires_at,
            'is_current': row.token_hash == active} for kind, row in sessions(db, user, scope)],
        'limitations': {'devices_and_login_times_recorded': False, 'provider_sessions_revoked': False,
            'bearer_tokens_revoked': False, 'demo_identity_is_role': True}}


@router.post('/{kind}/{identity}/revoke')
def revoke(kind: Literal['demo', 'oidc'], identity: str, request: Request, response: Response,
           user=Depends(actor), db=Depends(db_session)):
    model = OIDCSession if kind == 'oidc' else DemoSession
    filters = conditions(model, user, administrator(user))
    row = db.scalar(select(model).where(model.public_id == identity, *filters).with_for_update()) if filters is not None else None
    if row is None: raise HTTPException(404, 'Активная сессия не найдена')
    is_current = row.token_hash == current_hash(request)
    # Delete the exact row under the same tenant/subject scope used above.
    deleted = db.execute(delete(model).where(model.public_id == identity, *filters),
                         execution_options={'synchronize_session': False})
    if deleted.rowcount != 1: raise HTTPException(409, 'Сессия уже отозвана')
    log(db, user, 'session.revoked', {'session_id': identity, 'kind': kind,
        'subject': row.subject if kind == 'oidc' else 'demo:'+row.role, 'current': is_current})
    db.commit()
    if is_current: response.delete_cookie('slim_session')
    return {'revoked': True, 'current_revoked': is_current, 'provider_session_revoked': False}


class RevokeOwn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    include_current: bool = True


@router.post('/revoke-own')
def revoke_own(body: RevokeOwn, request: Request, response: Response, user=Depends(actor), db=Depends(db_session)):
    active = current_hash(request)
    count, current_revoked = 0, False
    identities = []
    for kind, model in [('oidc', OIDCSession), ('demo', DemoSession)]:
        filters = conditions(model, user)
        if filters is None: continue
        if not body.include_current and active is not None: filters.append(model.token_hash != active)
        rows = list(db.scalars(select(model).where(*filters).with_for_update()))
        for row in rows:
            current_revoked = current_revoked or row.token_hash == active
            identities.append({'id': row.public_id, 'kind': kind})
        if rows:
            deleted = db.execute(delete(model).where(*filters, model.public_id.in_([row.public_id for row in rows])),
                                 execution_options={'synchronize_session': False})
            count += deleted.rowcount
    log(db, user, 'session.own_revoked', {'count': count, 'include_current': body.include_current, 'sessions': identities})
    db.commit()
    if current_revoked: response.delete_cookie('slim_session')
    return {'revoked_count': count, 'current_revoked': current_revoked, 'provider_session_revoked': False}
