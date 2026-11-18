from ..security import effective_roles
from fastapi import HTTPException
from sqlalchemy import select
from ..workspace_models import Employee
from .operations import owned
from .role_policies import bases_for_codes


_UNSET = object()

def can_work(db, task, user, *, employee=_UNSET):
    if effective_roles(user) & {'head', 'admin'}: return True
    if task.role not in effective_roles(user): return False
    if not task.assignee_id: return True
    if employee is _UNSET:
        employee = db.scalar(select(Employee).where(Employee.id == task.assignee_id, Employee.tenant_id == user['tenant_id']))
    return bool(employee and employee.tenant_id == user['tenant_id'] and employee.active
                and task.role in bases_for_codes(db, employee.tenant_id, employee.roles) and employee.subject == user['id'])


def assignee(db, identity, role, tenant):
    employee = owned(db, Employee, identity, tenant)
    if not employee.active: raise HTTPException(422, 'Сотрудник деактивирован')
    if role not in bases_for_codes(db, tenant, employee.roles): raise HTTPException(422, 'Роль задачи отсутствует у сотрудника')
    return employee
