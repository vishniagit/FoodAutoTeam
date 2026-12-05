import hashlib
import os
from datetime import datetime, timezone
from functools import lru_cache
import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy import select
from .models import DemoSession, OIDCSession
from .services.request_limits_http import enforce_actor_limit

ROLES = {'head': 'Руководитель', 'product_manager': 'Продакт-менеджер', 'analyst': 'Аналитик', 'buyer': 'Закупщик', 'logistician': 'Логист', 'designer': 'Дизайнер', 'marketplace_manager': 'Менеджер маркетплейсов', 'finance': 'Финансист', 'admin': 'Администратор', 'viewer': 'Наблюдатель'}
PERMISSIONS = {r: {'tasks.read', 'catalog.read', 'team.read'} for r in ROLES}
for r in ('head', 'admin'):
    PERMISSIONS[r] |= {'tasks.write', 'tasks.approve', 'catalog.write', 'finance.read', 'automation.write', 'audit.read'}
for r in ('product_manager', 'buyer', 'logistician', 'designer', 'marketplace_manager', 'finance', 'analyst'):
    PERMISSIONS[r].add('tasks.write')
PERMISSIONS['product_manager'].add('catalog.write')
PERMISSIONS['finance'].add('finance.read')
PERMISSIONS['analyst'].add('finance.read')
for r in ROLES:
    PERMISSIONS[r] |= {'approvals.read', 'notifications.read'}
for r in ROLES.keys() - {'viewer'}:
    PERMISSIONS[r] |= {'approvals.create', 'approvals.decide'}
for r in ('head', 'admin'):
    PERMISSIONS[r] |= {'approvals.configure', 'team.write', 'attention.write'}

DOMAIN_ROLES = {
    'mp_actions': {'marketplace_manager', 'designer'},
    'suppliers': {'buyer', 'product_manager'},
    'samples': {'buyer', 'product_manager'},
    'procurement': {'buyer', 'logistician'},
    'content': {'designer', 'product_manager'},
    'crm': {'product_manager', 'marketplace_manager'},
    'design': {'designer', 'product_manager'},
    'ideas': {'product_manager', 'analyst'},
    'reviews': {'marketplace_manager', 'product_manager', 'buyer'},
    'compliance': {'product_manager', 'logistician'},
    'integrations': set(),
    'site': set(),
    'finance': {'finance'},
    'sales': {'marketplace_manager', 'product_manager'},
    'marketing': {'marketplace_manager'},
    'tables': set(ROLES) - {'viewer'},
    'reports': set(ROLES) - {'viewer'},
}
for domain, writers in DOMAIN_ROLES.items():
    for role in ROLES:
        if role in writers | {'head', 'admin'}:
            PERMISSIONS[role].add(domain + '.write')
        readers = writers | {'head', 'admin'} | ({'viewer'} if domain in {'content', 'reviews', 'compliance', 'integrations', 'sales', 'tables', 'reports'} else set())
        if role in readers or (domain in {'suppliers', 'procurement'} and role == 'finance'):
            PERMISSIONS[role].add(domain + '.read')
PERMISSIONS['marketplace_manager'].add('site.read')
for role in ('head', 'admin', 'marketplace_manager'):
    PERMISSIONS[role].add('system_health.read')
for role in ROLES:
    PERMISSIONS[role] |= {'quality.read', 'integrations.read'}
    if role != 'viewer':
        PERMISSIONS[role].add('integrations.request')
for role in ('head', 'admin', 'buyer'):
    PERMISSIONS[role].add('procurement.order.write')
PERMISSIONS['product_manager'].add('marketing.read')
# Procurement reads the source idea and the published supplier shortlist.
for role in ("head", "admin", "buyer"):
    PERMISSIONS[role].add("supplier_research.read")
PERMISSIONS['finance'].add('supplier_research.read')
for role in ('head', 'admin', 'buyer'):
    PERMISSIONS[role].add('supplier_research.manage')
# Owner 20.11: launch estimate amounts in «Почему так» are a role permission; head/admin have every right.
for role in ('head', 'admin', 'buyer'):
    PERMISSIONS[role].add('launch_budget.amounts.read')
for role in ('head', 'admin', 'finance'):
    PERMISSIONS[role].add('supplier_research.finance')

for role in ('head', 'admin', 'finance', 'analyst', 'marketplace_manager', 'product_manager'):
    PERMISSIONS[role].add('marketplace_reports.read')
for role in ('head', 'admin', 'finance', 'analyst', 'marketplace_manager', 'product_manager', 'buyer', 'logistician'):
    PERMISSIONS[role].add('autopilot.read')
for role in ROLES.keys() - {'viewer'}:
    PERMISSIONS[role].add('development.read')
for role in ('head', 'admin', 'finance', 'marketplace_manager'):
    PERMISSIONS[role].add('marketplace_reports.sync')

for role in ('head', 'admin'):
    PERMISSIONS[role].add('ads_search.minus.write')
    PERMISSIONS[role].add('ads_bid.write')
    PERMISSIONS[role].add('calc_settings.write')

# Voting and chair powers also require appointment on the specific meeting.
for role in ROLES:
    PERMISSIONS[role] |= {'committee.read', 'committee.vote', 'committee.finalize'}
for role in ('head', 'admin'):
    PERMISSIONS[role] |= {'committee.manage', 'committee.filter'}
PERMISSIONS['product_manager'].add('committee.filter')
PERMISSIONS['analyst'].add('committee.market_review')
PERMISSIONS['finance'].add('committee.finance_review')


def demo_enabled():
    return os.getenv('PLATFORM_MODE', 'false').lower() != 'true' and os.getenv('DEMO_MODE', 'false').lower() == 'true'


def web_origins():
    return [origin.strip() for origin in os.getenv('WEB_ORIGIN', 'http://127.0.0.1:3000').split(',') if origin.strip()]

def db_session(request: Request):
    with Session(request.app.state.engine) as session:
        yield session

@lru_cache
def jwks_client(url):
    return jwt.PyJWKClient(url)

def verified_claims(token, audience):
    issuer = os.getenv('OIDC_ISSUER')
    if not issuer or not audience:
        raise HTTPException(503, 'OIDC не настроен')
    try:
        key = jwks_client(issuer.rstrip('/') + '/protocol/openid-connect/certs').get_signing_key_from_jwt(token)
        return jwt.decode(token, key.key, algorithms=['RS256'], audience=audience, issuer=issuer, options={'require': ['exp', 'sub', 'iat']})
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, 'Недействительный токен')

def claims_actor(claims):
    if not isinstance(claims.get('sub'), str) or not claims['sub'] or claims['sub'].startswith('local:'):
        raise HTTPException(403, 'Недопустимый идентификатор внешнего входа')
    roles = {r for r in claims.get('realm_access', {}).get('roles', []) if isinstance(r, str) and (r in ROLES or r.startswith('custom_'))}
    tenant = claims.get('tenant_id')
    if not roles or not isinstance(tenant, str) or not tenant:
        raise HTTPException(403, 'Не назначена организация или роли')
    return {'id': claims['sub'], 'roles': sorted(roles), 'tenant_id': tenant, 'demo': False}

def enabled_actor(db, user):
    if user['id'].startswith('local:'):
        from .local_account_models import LocalAccount
        local = db.scalar(select(LocalAccount).where(LocalAccount.id == user['id'][6:], LocalAccount.tenant_id == user['tenant_id']).execution_options(populate_existing=True))
        if local is None or not local.active or not local.password_hash:
            raise HTTPException(403, 'Личная учётная запись деактивирована')
        if not local.roles:
            raise HTTPException(403, 'Личной учётной записи не назначены роли')
        # Roles are read on every request, including already issued sessions.
        user = {**user, 'roles': list(local.roles)}
    from .workspace_models import Employee
    employee = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id']).execution_options(populate_existing=True))
    if employee and not employee.active:
        raise HTTPException(403, 'Сотрудник деактивирован')
    return user


def request_actor(request, db, verified_user):
    """Fresh policy after authenticated identity; client context is never accepted."""
    from .services.access_scope_guard import resolve_for_verified_request, bind_effective_actor
    verified_user = enabled_actor(db, verified_user)
    context = resolve_for_verified_request(db, verified_user, request)
    return enforce_actor_limit(request, bind_effective_actor(verified_user, context))


def actor(request: Request, db=Depends(db_session)):
    from .services.external_tokens import authenticate, credential
    external = credential(request)
    if external is not None:
        return authenticate(db, request, external)
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        origin = request.headers.get('origin')
        trusted = web_origins()
        if origin and origin not in trusted:
            raise HTTPException(403, 'Недопустимый источник запроса')
        if request.cookies.get('slim_session') and not origin:
            raise HTTPException(403, 'Для cookie-запроса требуется Origin')
    auth = request.headers.get('authorization', '')
    if auth.startswith('Bearer '):
        return request_actor(request, db, claims_actor(verified_claims(auth[7:], os.getenv('OIDC_AUDIENCE'))))
    token = request.cookies.get('slim_session', '')
    session = db.get(OIDCSession, hashlib.sha256(token.encode()).hexdigest())
    if session and session.expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc):
        return request_actor(request, db, {'id': session.subject, 'roles': session.roles, 'tenant_id': session.tenant_id, 'demo': False})
    if demo_enabled():
        token = request.cookies.get('slim_session', '')
        s = db.get(DemoSession, hashlib.sha256(token.encode()).hexdigest())
        if s and s.expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc):
            return request_actor(request, db, {'id': 'demo:' + s.role, 'roles': [s.role], 'tenant_id': 'demo', 'demo': True})
    raise HTTPException(401, 'Требуется вход')

def effective_roles(user):
    """Base roles for role gates; keep original codes in identity and storage.

    Only a sealed per-request context can resolve a custom role. Internal
    declared profiles continue using the built-in permission constants.
    """
    roles = frozenset(user.get('roles', ()))
    context = user.get('_access_context')
    if context is None:
        return roles & ROLES.keys()
    from .services.access_policy import trusted, subject_hash
    try:
        context = trusted(context)
        if context.tenant_id != user['tenant_id'] or context.subject_hash != subject_hash(user['id']) or not roles <= context.roles:
            raise ValueError('Context identity mismatch')
        bases = dict(context.role_bases)
        return frozenset(bases.get(role, role) for role in roles)
    except (TypeError, ValueError, KeyError):
        raise HTTPException(403, 'Проверенный контекст доступа недоступен') from None


def permissions(user):
    seeded = set().union(*(PERMISSIONS.get(r, set()) for r in effective_roles(user)))
    context = user.get('_access_context')
    if context is None:
        return seeded  # Internal declared profiles and direct service callers.
    from .services.access_policy import trusted, subject_hash
    try:
        context = trusted(context)
        roles = frozenset(user['roles'])
        if context.tenant_id != user['tenant_id'] or context.subject_hash != subject_hash(user['id']) or not roles <= context.roles:
            raise ValueError('Context identity mismatch')
    except (TypeError, ValueError, KeyError):
        raise HTTPException(403, 'Проверенный контекст доступа недоступен') from None
    # Personal services may intersect trusted session roles with Employee roles;
    # that narrowing must preserve denies and cannot restore a revoked right.
    grants = set(context.permissions) if roles == context.roles else seeded & set(context.permissions)
    if '_read_token_permissions' in user:
        grants &= user['_read_token_permissions']
    return grants

def require(permission):
    def dependency(user=Depends(actor)):
        if permission not in permissions(user):
            raise HTTPException(403, 'Недостаточно прав')
        return user
    return dependency


# MS2: price limits are set by the head and administrator.
for _role in ('head', 'admin'):
    PERMISSIONS[_role].add('price_floors.write')

DOMAIN_ROLES['price_economics'] = {'marketplace_manager', 'finance', 'analyst'}
for _role in DOMAIN_ROLES['price_economics'] | {'head', 'admin'}:
    PERMISSIONS[_role].add('price_economics.read')
for _role in ('head', 'admin'):
    PERMISSIONS[_role].add('price_economics.write')
