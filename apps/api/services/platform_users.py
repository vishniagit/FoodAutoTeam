"""Personal platform identities reuse the existing local account lifecycle."""
from sqlalchemy import delete, select, update
from fastapi import HTTPException
from ..local_account_models import LocalAccount
from ..models import OIDCSession, now
from ..workspace_models import Employee
from . import local_auth, team_setup
from .audit import log
from .team_assignment import lock_team


def present(db, account):
    employee = db.scalar(select(Employee).where(Employee.tenant_id == account.tenant_id, Employee.subject == 'local:' + account.id))
    return {'id': account.id, 'subject': 'local:' + account.id, 'name': employee.name if employee else account.login,
            'login': account.login, 'roles': account.roles, 'active': account.active,
            'password_set': account.password_hash is not None, 'version': account.version}


def owned(db, user, identity, version):
    lock_team(db, user['tenant_id'])
    row = db.scalar(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id'], LocalAccount.id == identity).with_for_update())
    if row is None:
        raise HTTPException(404, 'Личный вход не найден')
    if row.version != version:
        raise HTTPException(409, 'Учётная запись изменилась; обновите список')
    return row


def revoke(db, row):
    db.execute(delete(OIDCSession).where(OIDCSession.tenant_id == row.tenant_id, OIDCSession.subject == 'local:' + row.id))


def invite(db, user, row):
    invitation = team_setup.invitation(row)
    log(db, user, 'platform.user.invited', {'id': row.id, 'version': row.version})
    db.flush()
    result = {'user': present(db, row), 'setup_path': invitation['setup_path'], 'expires_at': row.setup_expires_at}
    db.commit()
    return result


def create(db, user, body):
    lock_team(db, user['tenant_id'])
    from .role_policies import validate_assignment, bases_for_codes
    validate_assignment(db, user['tenant_id'], body.roles)
    login = local_auth.normalize_login(body.login)
    if db.scalar(select(LocalAccount.id).where(LocalAccount.login == login)):
        raise HTTPException(409, 'Логин уже занят')
    row = LocalAccount(tenant_id=user['tenant_id'], login=login, roles=sorted(set(body.roles)), active=True, version=1)
    db.add(row)
    db.flush()
    db.add(Employee(tenant_id=user['tenant_id'], name=body.name, subject='local:' + row.id, roles=row.roles, active=True))
    log(db, user, 'platform.user.created', {'id': row.id, 'roles': row.roles})
    return invite(db, user, row)


def edit(db, user, identity, body):
    row = owned(db, user, identity, body.version)
    from .role_policies import validate_assignment, bases_for_codes
    validate_assignment(db, user['tenant_id'], body.roles)
    if 'local:' + row.id == user['id'] and (not body.active or not bases_for_codes(db, user['tenant_id'], body.roles) & {'head', 'admin'}):
        raise HTTPException(422, 'Нельзя отключить собственный управляющий вход')
    from .role_policies import protect_membership
    protect_membership(db, user, 'local:' + row.id, body.roles, body.active)
    before = {'roles': row.roles, 'active': row.active}
    row.roles = sorted(set(body.roles))
    row.active = body.active
    row.version += 1
    db.execute(update(Employee).where(Employee.tenant_id == row.tenant_id, Employee.subject == 'local:' + row.id)
               .values(roles=row.roles, active=row.active, version=Employee.version + 1, updated_at=now()))
    revoke(db, row)
    log(db, user, 'platform.user.updated', {'id': row.id, 'before': before, 'after': {'roles': row.roles, 'active': row.active}})
    db.flush()
    result = present(db, row)
    db.commit()
    return result


def reset(db, user, identity, version):
    row = owned(db, user, identity, version)
    if not row.active:
        raise HTTPException(409, 'Сначала включите личный вход')
    if 'local:' + row.id == user['id']:
        raise HTTPException(422, 'Для своего входа используйте смену пароля')
    row.password_hash = None
    revoke(db, row)
    log(db, user, 'platform.user.password_reset', {'id': row.id})
    return invite(db, user, row)


def change_password(db, user, old_password, password, previous_cookie, ip="unknown"):
    if not user['id'].startswith('local:'):
        raise HTTPException(409, 'Пароль внешнего входа меняется у провайдера')
    row = db.scalar(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id'], LocalAccount.id == user['id'][6:]))
    from . import platform_auth
    keys = platform_auth.buckets(row.login if row else user['id'], ip)
    platform_auth.lock_buckets(db, *keys)
    platform_auth.check_bucket(db, platform_auth.Attempt.login_hash, keys[0], platform_auth.LOGIN_LIMIT)
    if not keys[2]:
        platform_auth.check_bucket(db, platform_auth.Attempt.ip_hash, keys[1], platform_auth.IP_LIMIT)
    lock_team(db, user['tenant_id'])
    if row is not None:
        db.refresh(row, with_for_update=True)
    if row is None or not row.active or not local_auth.verify_password(old_password, row.password_hash):
        platform_auth.record_failure(db, *keys)
        raise HTTPException(400, 'Текущий пароль неверен')
    row.password_hash = local_auth.hash_password(password)
    row.setup_token_hash = row.setup_expires_at = None
    row.version += 1
    revoke(db, row)
    log(db, user, 'auth.local.password_changed', {})
    token = local_auth.issue_session(db, row, previous_cookie)
    db.commit()
    return token
