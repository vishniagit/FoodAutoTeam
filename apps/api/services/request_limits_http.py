"""HTTP integration helpers for bounded local request limits.

The application installs the limiter during lifespan. Forwarded headers are
never used to choose an identity; deployment proxy policy remains explicit.
"""
from fastapi import HTTPException
from starlette.requests import Request
from typing import Mapping,TypeVar
from .request_limits import RequestLimiter,Decision
from .request_path import app_path

ActorT=TypeVar('ActorT',bound=Mapping[str,object])


def limiter_for(request:Request)->RequestLimiter:
    limiter=getattr(request.app.state,'request_limiter',None)
    if not isinstance(limiter,RequestLimiter):raise HTTPException(503,'Контроль нагрузки ещё не готов',headers={'Retry-After':'1'})
    return limiter


def peer_scope(path:str)->str:
    if path=='/health':return 'health'
    if path=='/auth' or path.startswith(('/auth/', '/v3/auth/')):return 'login'
    return 'public'


def enforce_peer_limit(request:Request)->Decision:
    try:
        decision=limiter_for(request).peer(peer_scope(app_path(request.scope)),request.client.host if request.client else None)
    except (ValueError,RuntimeError):
        raise HTTPException(503,'Контроль нагрузки временно недоступен',headers={'Retry-After':'1'}) from None
    if not decision.allowed:
        raise HTTPException(429,'Слишком много запросов; повторите позднее',headers={'Retry-After':str(decision.retry_after)})
    return decision


def enforce_actor_limit(request:Request,user:ActorT)->ActorT:
    # Call only after credential validation and employee activation checks.
    try:decision=limiter_for(request).authenticated(user)
    except ValueError:raise HTTPException(403,'Недопустимая идентификация пользователя') from None
    except RuntimeError:raise HTTPException(503,'Контроль нагрузки временно недоступен',headers={'Retry-After':'1'}) from None
    request.state.verified_tenant=user['tenant_id']
    if not decision.allowed:
        raise HTTPException(429,'Слишком много запросов пользователя; повторите позднее',headers={'Retry-After':str(decision.retry_after)})
    request.state.actor_rate_remaining=decision.remaining
    return user
