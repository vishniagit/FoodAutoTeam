"""Personal invitations are returned once to the signed-in owner, never audited."""
from ..security import effective_roles
from datetime import timedelta
from hashlib import sha256
import secrets
from fastapi import HTTPException
from sqlalchemy import select
from ..local_account_models import LocalAccount
from ..models import now
from ..workspace_models import Employee
from .local_auth import normalize_login


def personal_admin(user):
    return not user.get('demo', False) and not user['id'].startswith('demo:') and 'admin' in effective_roles(user)


def require_owner(user):
    if not personal_admin(user): raise HTTPException(403, 'Управлять личными входами может личный администратор')


def local_account(db, tenant, subject):
    if not subject or not subject.startswith('local:'): return None
    row = db.scalar(select(LocalAccount).where(LocalAccount.id == subject[6:], LocalAccount.tenant_id == tenant).with_for_update())
    if row is None: raise HTTPException(422, 'Личная учётная запись не найдена в организации')
    return row


def validate_local_edit(db, user, *, previous, subject, roles, active):
    if previous and previous.startswith('local:') and previous != subject:
        raise HTTPException(422, 'Личный вход нельзя перепривязать: измените роли или отключите сотрудника')
    if not subject or not subject.startswith('local:'): return None
    require_owner(user)
    from .role_policies import validate_assignment, bases_for_codes
    validate_assignment(db, user['tenant_id'], roles)
    from .role_policies import protect_membership
    protect_membership(db, user, subject, roles, active)
    row = local_account(db, user['tenant_id'], subject)
    if subject == user['id'] and (not active or 'admin' not in bases_for_codes(db, user['tenant_id'], roles)):
        raise HTTPException(422, 'Сохраните собственную роль администратора и активный вход')
    return row


def update_local(account, roles, active):
    if account is not None and (sorted(account.roles) != sorted(roles) or account.active != active):
        account.roles = sorted(roles); account.active = active; account.version += 1


def invitation(account):
    token = secrets.token_urlsafe(32)
    account.setup_token_hash = sha256(token.encode()).hexdigest()
    account.setup_expires_at = now() + timedelta(hours=72)
    account.version += 1
    return {'setup_path': '/login#setup=' + token + '&login=' + account.login, 'login': account.login,
            'expires_at': account.setup_expires_at.isoformat(), 'account_version': account.version}


def create_member(db, user, *, identity, name, login, roles):
    require_owner(user)
    from .role_policies import validate_assignment, bases_for_codes
    validate_assignment(db, user['tenant_id'], roles)
    try: login = normalize_login(login)
    except ValueError as error: raise HTTPException(422, str(error)) from None
    if db.scalar(select(LocalAccount.id).where(LocalAccount.login == login)):
        raise HTTPException(409, 'Логин уже занят. Обновите команду или выберите другой')
    if db.get(LocalAccount, identity): raise HTTPException(409, 'Запрос уже выполнен. Обновите команду')
    account = LocalAccount(id=identity, tenant_id=user['tenant_id'], login=login, roles=sorted(roles), active=True, version=1)
    db.add(account); db.flush()
    employee = Employee(tenant_id=user['tenant_id'], name=name, roles=sorted(roles), subject='local:' + account.id, active=True)
    db.add(employee); db.flush()
    return account, employee, invitation(account)
