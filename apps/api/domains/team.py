from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from ..models import Task, OIDCSession
from ..workspace_models import Employee
from ..security import ROLES, db_session, require
from ..services.audit import log
from ..services.operations import claim, owned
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


class EmployeeEdit(EmployeeInput):
    version: int = Field(ge=1)
    active: bool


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
