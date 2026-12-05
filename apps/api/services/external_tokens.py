"""Read-only authentication limited to explicitly reviewed data routes."""
import math
import re
from datetime import timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal
from urllib.parse import parse_qsl, urlencode

from fastapi import HTTPException
from sqlalchemy import select, update
from starlette.responses import JSONResponse

from ..external_access_models import ReadToken
from ..models import now
from .audit import log
from .request_path import app_path

Scope = Literal['sales', 'finance', 'catalog', 'tasks', 'reports', 'tables']
SCOPES = {'sales': 'sales.read', 'finance': 'finance.read', 'catalog': 'catalog.read',
          'tasks': 'tasks.read', 'reports': 'reports.read', 'tables': 'tables.read'}
DATASETS = {'sales': 'sales', 'stock': 'catalog', 'pnl': 'finance', 'tasks': 'tasks',
            'table': 'tables', 'report': 'reports'}
EXPORT = re.compile(r'/v3/export/([a-z]+)\.(csv|json)')
TOKEN = re.compile(r'sk_ro_[A-Za-z0-9_-]{43}')
READ_ROUTES = {
    'sales': r'/v3/sales/(?:overview|abc|trends|geo|funnel|buyouts|seasonality)',
    'finance': r'/v3/(?:pnl|finance/channels)',
    'catalog': r'/v3/(?:products(?:/[A-Za-z0-9_-]+)?|supply/stock)',
    'tasks': r'/v3/tasks(?:/[A-Za-z0-9_-]+)?',
    'reports': r'/v3/reports(?:/(?!schedule-options$)[A-Za-z0-9_-]+)?',
    'tables': r'/v3/tables(?:/[A-Za-z0-9_-]+(?:/(?:columns|rows|views|export\.xlsx))?)?',
}


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def credential(request):
    return getattr(request.state, 'external_token_hash', None)


class ExternalCredentialBoundary:
    """Strip query credentials before Starlette, metrics and Uvicorn access logging."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = app_path(scope)
        # Also works on the outer platform ASGI scope, before /api is mounted.
        path = path.removeprefix('/api') if path.startswith('/api/v3/') else path
        headers = scope.get('headers', ())
        auth = [value.decode('latin1') for key, value in headers if key == b'authorization']
        bearer = [value[7:] for value in auth if value[:7].lower() == 'bearer ' and value[7:].startswith('sk_ro_')]
        keys = [value.decode('latin1') for key, value in headers
                if key == b'x-api-key' and value.startswith(b'sk_ro_') and not path.startswith('/public/v1/')]
        raw_query = scope.get('query_string', b'')
        query = parse_qsl(raw_query.decode('latin1'), keep_blank_values=True, encoding='latin1') if raw_query else []
        export = EXPORT.fullmatch(path)
        values = [value for key, value in query if key == 'token' and (export or value.startswith('sk_ro_'))]
        if values:
            scope['query_string'] = urlencode([
                (key, value) for key, value in query
                if key != 'token' or (not export and not value.startswith('sk_ro_'))
            ], encoding='latin1').encode('ascii')
            if not export or export[1] not in DATASETS:
                return await JSONResponse({'detail': 'Токен в адресе разрешён только для выгрузок'}, 403)(scope, receive, send)
        supplied = bearer + keys + values
        if supplied:
            if scope['method'] not in {'GET', 'HEAD'}:
                return await JSONResponse({'detail': 'API-токен разрешает только чтение'}, 403)(scope, receive, send)
            if len(supplied) != 1 or len(auth) > len(bearer) or not TOKEN.fullmatch(supplied[0]):
                return await JSONResponse({'detail': 'Недействительный API-токен'}, 401)(scope, receive, send)
            if not export and not any(re.fullmatch(pattern, path) for pattern in READ_ROUTES.values()):
                return await JSONResponse({'detail': 'API-токен не даёт доступ к этому разделу'}, 403)(scope, receive, send)
            scope.setdefault('state', {})['external_token_hash'] = sha256(supplied[0].encode()).hexdigest()
        await self.app(scope, receive, send)


def view(row):
    result = {key: getattr(row, key) for key in ('id', 'name', 'prefix', 'scopes')}
    for key in ('expires_at', 'last_used_at', 'revoked_at', 'created_at'):
        value = getattr(row, key)
        result[key] = utc(value) if value else None
    return result


def issue(db, user, name, scopes, days):
    from ..security import permissions
    if not {SCOPES[scope] for scope in scopes} <= permissions(user):
        raise HTTPException(403, 'У владельца нет прав на выбранные разделы')
    if user.get('demo'):
        raise HTTPException(403, 'Для выдачи токена войдите в личную учётную запись')
    from .external_identity import current
    from .access_policy_runtime import resolve
    identity = current(db, user['tenant_id'], user['id'], user['roles'])
    if not {SCOPES[scope] for scope in scopes} <= resolve(db, identity).permissions:
        raise HTTPException(403, 'У профиля владельца нет прав на выбранные разделы')
    # The six-character display prefix identifies a key without exposing its type prefix.
    secret = token_urlsafe(32)
    token = 'sk_ro_' + secret
    row = ReadToken(tenant_id=user['tenant_id'], name=name, prefix=secret[:6],
                    token_hash=sha256(token.encode()).hexdigest(), owner_id=user['id'],
                    owner_roles=user['roles'], scopes=scopes, expires_at=now() + timedelta(days=days))
    db.add(row)
    db.flush()
    log(db, user, 'api_token.created', {'id': row.id, 'scopes': scopes, 'expires_at': row.expires_at.isoformat()})
    result = view(row) | {'token': token}
    db.commit()
    return result


def authenticate(db, request, hashed):
    from ..security import permissions
    from .external_identity import current
    from .access_policy_runtime import resolve
    from .access_scope_guard import bind_effective_actor, enforce

    path = app_path(request.scope)
    export = EXPORT.fullmatch(path)
    scope = DATASETS.get(export[1]) if export else next(
        (key for key, pattern in READ_ROUTES.items() if re.fullmatch(pattern, path)), None)
    if db.get_bind().dialect.name == 'sqlite':
        # SQLite has no SELECT FOR UPDATE. Reserve its writer before reading the bucket.
        db.execute(update(ReadToken).where(ReadToken.token_hash == hashed).values(request_times=ReadToken.request_times, updated_at=ReadToken.updated_at))
    row = db.scalar(select(ReadToken).where(ReadToken.token_hash == hashed).with_for_update())
    at = now()
    if row is None:
        raise HTTPException(401, 'Недействительный API-токен')
    if row.revoked_at:
        raise HTTPException(401, 'API-токен отозван')
    if utc(row.expires_at) <= at:
        raise HTTPException(401, 'Срок API-токена истёк')

    recent = [ts for ts in row.request_times if ts > at.timestamp() - 60]
    if len(recent) >= 60:
        wait = max(1, math.ceil(recent[0] + 60 - at.timestamp()))
        raise HTTPException(429, 'Лимит API-токена: 60 запросов в минуту', headers={'Retry-After': str(wait)})
    identity, tenant, owner, roles, scopes = row.id, row.tenant_id, row.owner_id, row.owner_roles, row.scopes
    row.request_times = [*recent, at.timestamp()]
    if row.last_used_at is None or at - utc(row.last_used_at) >= timedelta(minutes=1):
        row.last_used_at = at
    db.commit()

    if scope not in scopes:
        raise HTTPException(403, 'API-токен не даёт доступ к этому разделу')
    user = current(db, tenant, owner, roles, limit_local_roles=True)
    context = resolve(db, user)
    enforce(context, request.method, path, request.query_params.multi_items())
    user = bind_effective_actor(user, context)
    user['_read_token_permissions'] = frozenset(SCOPES[key] for key in scopes)
    user['_read_token_id'] = identity
    if SCOPES[scope] not in permissions(user):
        raise HTTPException(403, 'У владельца больше нет доступа к разделу')
    request.state.verified_tenant = tenant
    return user
