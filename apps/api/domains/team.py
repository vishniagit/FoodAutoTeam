from ..security import effective_roles
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, delete, func
from sqlalchemy.exc import IntegrityError
from ..models import Task, OIDCSession
from ..workspace_models import Employee
from ..security import ROLES, db_session, permissions, require
from ..services.audit import log
from ..services.operations import claim, owned
from ..services.task_access import assignee
from ..services.team_assignment import assign_open, lock_team
from ..services.team_setup import validate_local_edit, update_local

router = APIRouter(tags=['team'])


class EmployeeInput(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    subject: str | None = Field(default=None, min_length=1, max_length=200)
    roles: list[str] = Field(min_length=1, max_length=9)

    @field_validator('name', 'subject')
    @classmethod
    def trim(cls, value):
        if value is None: return value
        value = value.strip()
        if not value: raise ValueError('Поле не должно быть пустым')
        return value

    @field_validator('roles')
    @classmethod
    def valid_roles(cls, values):
        if len(set(values)) != len(values) or any((r not in ROLES and not r.startswith('custom_')) or r == 'viewer' for r in values):
            raise ValueError('Укажите уникальные рабочие роли')
        return values

    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        if len(value) < 2: raise ValueError('Имя должно содержать минимум два символа')
        return value


@router.get('/employees')
def employees(user=Depends(require('team.read')), db=Depends(db_session)):
    loads = dict(db.execute(select(Task.assignee_id, func.count(Task.id)).where(Task.tenant_id == user['tenant_id'], Task.assignee_id.is_not(None), Task.status.not_in(['done', 'cancelled'])).group_by(Task.assignee_id)).all())
    result = []
    for e in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id']).order_by(Employee.name)):
        item = {k: getattr(e, k) for k in ('id', 'name', 'roles', 'active', 'version')}
        item.update(open_tasks=loads.get(e.id, 0), is_self=e.subject == user['id'], linked=bool(e.subject))
        if 'team.write' in permissions(user): item['subject'] = e.subject
        result.append(item)
    return result


@router.post('/employees', status_code=201)
def employee_create(body: EmployeeInput, user=Depends(require('team.write')), db=Depends(db_session)):
    lock_team(db, user['tenant_id'])
    from ..services.role_policies import validate_assignment, bases_for_codes
    validate_assignment(db, user['tenant_id'], body.roles)
    account = validate_local_edit(db, user, previous=None, subject=body.subject, roles=body.roles, active=True)
    employee = Employee(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(employee)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Этот ID входа уже связан с сотрудником')
    log(db, user, 'employee.created', {'id': employee.id, 'name': employee.name, 'roles': employee.roles})
    update_local(account, body.roles, True)
    assigned = assign_open(db, user)
    db.commit()
    return {'id': employee.id, 'version': employee.version, 'assigned': assigned}


class EmployeeEdit(EmployeeInput):
    version: int = Field(ge=1)
    active: bool


@router.put('/employees/{employee_id}')
def employee_edit(employee_id: str, body: EmployeeEdit, user=Depends(require('team.write')), db=Depends(db_session)):
    lock_team(db, user['tenant_id'])
    from ..services.role_policies import validate_assignment, bases_for_codes
    validate_assignment(db, user['tenant_id'], body.roles)
    e = owned(db, Employee, employee_id, user['tenant_id'])
    account = validate_local_edit(db, user, previous=e.subject, subject=body.subject, roles=body.roles, active=body.active)
    if e.subject == user['id'] and (not body.active or body.subject != e.subject):
        raise HTTPException(422, 'Нельзя отключить или отвязать собственный рабочий профиль')
    from ..services.role_policies import protect_membership
    protect_membership(db, user, e.subject, body.roles, body.active and body.subject == e.subject)
    previous_subject = e.subject
    claim(db, e, body.version)
    for key, value in body.model_dump(exclude={'version'}).items(): setattr(e, key, value)
    # Release incompatible assignments, keeping tasks and the audit history.
    released = []
    for task in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'], Task.assignee_id == e.id, Task.status.not_in(['done', 'cancelled'])).with_for_update()):
        if not e.active or task.role not in bases_for_codes(db, e.tenant_id, e.roles) or body.subject != previous_subject:
            task.assignee_id = None
            task.version += 1
            released.append(task.id)
    if previous_subject and (not e.active or previous_subject != e.subject):
        db.execute(delete(OIDCSession).where(OIDCSession.tenant_id == user['tenant_id'], OIDCSession.subject == previous_subject))
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Этот ID входа уже связан с сотрудником')
    log(db, user, 'employee.updated', {'id': e.id, 'active': e.active, 'roles': e.roles, 'subject_before': previous_subject, 'subject_after': e.subject, 'released_tasks': released})
    update_local(account, body.roles, body.active)
    assigned = assign_open(db, user, exclude=(e.id,) if previous_subject and previous_subject != e.subject else ())
    db.commit()
    return {'version': e.version, 'released_tasks': len(released), 'assigned': assigned}


class Assignment(BaseModel):
    version: int = Field(ge=1)
    employee_id: str | None


@router.put('/tasks/{task_id}/assignment')
def assign(task_id: str, body: Assignment, user=Depends(require('tasks.write')), db=Depends(db_session)):
    # Employee -> task lock order matches deactivation.
    employee = owned(db, Employee, body.employee_id, user['tenant_id']) if body.employee_id else None
    task = owned(db, Task, task_id, user['tenant_id'])
    from ..services.task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX
    if task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX):
        raise HTTPException(409, 'Ответственный закреплён за вехой плана запуска')
    manager = 'team.write' in permissions(user)
    if not manager:
        if not employee or employee.subject != user['id'] or task.role not in effective_roles(user) or task.assignee_id not in (None, employee.id):
            raise HTTPException(403, 'Можно взять только свободную задачу своей роли на себя')
    if task.status in ('done', 'cancelled'): raise HTTPException(422, 'Закрытая задача не переназначается')
    if employee: assignee(db, employee.id, task.role, user['tenant_id'])
    claim(db, task, body.version)
    previous = task.assignee_id
    task.assignee_id = body.employee_id
    if previous != task.assignee_id:
        from ..services.personal_notifications import assigned
        assigned(db,task)
    log(db, user, 'task.assigned', {'id': task.id, 'before': previous, 'after': task.assignee_id})
    db.commit()
    return {'version': task.version, 'assignee_id': task.assignee_id}
