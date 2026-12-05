"""Re-resolve the authority of an identity used outside its interactive session."""
from fastapi import HTTPException
from sqlalchemy import select

from ..security import enabled_actor
from ..workspace_models import Employee


def current(db, tenant, subject, granted_roles, *, limit_local_roles=False):
    user = enabled_actor(db, {'tenant_id': tenant, 'id': subject, 'roles': granted_roles, 'demo': False})
    if subject.startswith('local:') and not limit_local_roles:
        return user
    roles = user['roles']
    if not subject.startswith('local:'):
        roles = db.scalar(select(Employee.roles).where(
            Employee.tenant_id == tenant, Employee.subject == subject, Employee.active.is_(True)))
        if not roles:
            raise HTTPException(403, 'Для внешнего доступа привяжите активный профиль сотрудника')
    user['roles'] = sorted(set(roles) & set(granted_roles))
    if not user['roles']:
        raise HTTPException(403, 'Для внешнего доступа нужна действующая роль из исходного набора')
    return user
