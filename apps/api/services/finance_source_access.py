"""Private worker delegation: never a request flag, identity impersonation or a grant."""
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from fastapi import HTTPException
from sqlalchemy import select
from ..finance_source_models import FinancialLinkedSource
from ..opex_models import CashPayrollGrant
from ..workspace_models import Employee
from ..security import enabled_actor, permissions
from .access_policy_runtime import resolve
from .access_scope_guard import bind_effective_actor
from .calculation_center import whole_workspace

SERVICE_ID = 'system:finance-source-sync'
_scope = ContextVar('finance_source_private_scope', default=None)


SERVICE_GRANT_REF = 'owner decision 15.11.2026: Claude-connected service sync'


def service_grant(db, tenant):
    return db.scalar(select(CashPayrollGrant.id).where(CashPayrollGrant.tenant_id == tenant,
        CashPayrollGrant.subject_hash == sha256(SERVICE_ID.encode()).hexdigest()))


def service_owned(source):
    # Only the offline command scripts/finance_source_connect.py writes this flag;
    # configure() copies a fixed key list and refuses system identities.
    return source.owner_subject == SERVICE_ID and source.configuration.get('service_owned') is True


def source_owner(db, source):
    if service_owned(source):
        if not service_grant(db, source.tenant_id):
            raise HTTPException(403, 'Служебной синхронизации отозван финансовый допуск')
        return {'id': SERVICE_ID, 'tenant_id': source.tenant_id, 'roles': ['finance'], 'demo': False}
    if source.owner_subject.startswith(('demo:', 'system:')):
        raise HTTPException(403, 'Для автоматизации нужен активный личный владелец источника')
    user = enabled_actor(db, {'id': source.owner_subject, 'tenant_id': source.tenant_id,
                             'roles': list(source.owner_roles), 'demo': False})
    employee = db.scalar(select(Employee).where(Employee.tenant_id == source.tenant_id, Employee.subject == source.owner_subject))
    if not source.owner_subject.startswith('local:') and employee is None:
        raise HTTPException(403, 'Не найден личный профиль владельца источника')
    if employee is not None:
        user = {**user, 'roles': sorted(set(user['roles']) & set(employee.roles))}
    user = bind_effective_actor(user, resolve(db, user))
    whole_workspace(user)
    if 'finance.write' not in permissions(user):
        raise HTTPException(403, 'Владелец источника больше не может изменять финансовые данные')
    if source.configuration.get('private', True) and not db.scalar(select(CashPayrollGrant.id).where(
        CashPayrollGrant.tenant_id == source.tenant_id,
        CashPayrollGrant.subject_hash == sha256(source.owner_subject.encode()).hexdigest())):
        raise HTTPException(403, 'Для банковского источника нужен личный финансовый допуск владельца')
    return user


@contextmanager
def worker_scope(source, *, applying=False):
    token = _scope.set((source.id, source.tenant_id, source.version, applying))
    try:
        yield {'id': SERVICE_ID, 'tenant_id': source.tenant_id, 'roles': ['finance'], 'demo': False}
    finally:
        _scope.reset(token)


def payroll_delegate_allowed(db, user):
    scope = _scope.get()
    if not scope or user.get('id') != SERVICE_ID or user.get('tenant_id') != scope[1]:
        return False
    source = db.scalar(select(FinancialLinkedSource).where(FinancialLinkedSource.id == scope[0],
        FinancialLinkedSource.tenant_id == scope[1], FinancialLinkedSource.version == scope[2]))
    if source is None or scope[3] and (not source.enabled or source.initial_accepted_at is None):
        return False
    try:
        source_owner(db, source)
        return bool(source.configuration.get('private', True))
    except HTTPException:
        return False
