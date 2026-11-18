"""A small team setup wizard, backed by the existing employee and task records."""
from ..security import effective_roles
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from ..local_account_models import LocalAccount
from ..models import Task
from ..workspace_models import Employee
from ..security import ROLES, db_session, require
from ..services import team_setup as service
from ..services.team_assignment import eligible, assign_open, lock_team
from ..services.operations import owned, claim
from ..services.audit import log

router = APIRouter(prefix='/v2/team/setup', tags=['team-setup'])


class Member(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=2, max_length=200)
    login: str = Field(min_length=3, max_length=80)
    roles: list[str] = Field(min_length=1, max_length=9)

    @field_validator('roles')
    @classmethod
    def roles_valid(cls, values):
        if len(set(values)) != len(values) or any((role not in ROLES and not role.startswith('custom_')) or role == 'viewer' for role in values):
            raise ValueError('Выберите уникальные рабочие роли')
        return values


class SelfProfile(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=200)
    roles: list[str] = Field(min_length=1, max_length=9)
    _roles_valid = field_validator('roles')(Member.roles_valid.__func__)


class Version(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)
    account_version: int = Field(ge=1, strict=True)


@router.get('')
def status(user=Depends(require('team.write')), db=Depends(db_session)):
    people = list(db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id']).order_by(Employee.name)))
    accounts = {'local:' + a.id: a for a in db.scalars(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id']))}
    ready = {p.id for p in eligible(db, user['tenant_id'])}
    counts = dict(db.execute(select(Task.role, func.count()).where(Task.tenant_id == user['tenant_id'],
        Task.assignee_id.is_(None), Task.status.not_in(('done', 'cancelled'))).group_by(Task.role)).all())
    owner = service.personal_admin(user)
    return {'can_invite': owner, 'has_profile': any(p.subject == user['id'] for p in people),
        'eligible_people': len(ready), 'unassigned': sum(counts.values()),
        'queues': [{'role': r, 'name': ROLES.get(r, r), 'count': n,
                    'owners': sum(r in p.roles and p.id in ready for p in people)} for r, n in sorted(counts.items())],
        'roles': [{'key': r, 'name': name} for r, name in ROLES.items() if r != 'viewer'],
        'items': [{'id': p.id, 'version': p.version, 'name': p.name, 'roles': p.roles, 'active': p.active,
            'eligible': p.id in ready, 'personal': p.subject in accounts,
            **({'login': accounts[p.subject].login, 'account_version': accounts[p.subject].version,
                'pending': not bool(accounts[p.subject].password_hash)} if owner and p.subject in accounts else {})} for p in people]}


@router.post('/members', status_code=201)
def member(body: Member, user=Depends(require('team.write')), db=Depends(db_session)):
    service.require_owner(user); lock_team(db, user['tenant_id'])
    try:
        account, employee, link = service.create_member(db, user, identity=str(body.id), name=body.name, login=body.login, roles=body.roles)
        log(db, user, 'team.member_invited', {'employee_id': employee.id, 'account_id': account.id, 'roles': account.roles})
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Сотрудник уже добавлен. Обновите команду') from None
    return {'id': employee.id, 'version': employee.version, **link}


@router.post('/self', status_code=201)
def self_profile(body: SelfProfile, user=Depends(require('team.write')), db=Depends(db_session)):
    service.require_owner(user); lock_team(db, user['tenant_id'])
    from ..services.role_policies import bases_for_codes
    if 'admin' not in bases_for_codes(db, user['tenant_id'], body.roles): raise HTTPException(422, 'Сохраните собственную роль администратора')
    if db.scalar(select(Employee.id).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'])):
        raise HTTPException(409, 'Ваш профиль уже есть в команде')
    account = service.local_account(db, user['tenant_id'], user['id'])
    # An OIDC owner cannot manufacture roles beyond those asserted by its IdP.
    if account is None and not set(body.roles) <= effective_roles(user): raise HTTPException(422, 'Роли входа управляются системой авторизации')
    service.update_local(account, body.roles, True)
    employee = Employee(tenant_id=user['tenant_id'], name=body.name, subject=user['id'], roles=sorted(body.roles), active=True)
    db.add(employee)
    try:
        db.flush(); assigned = assign_open(db, user)
        log(db, user, 'team.self_linked', {'employee_id': employee.id, 'roles': employee.roles, 'assigned': assigned}); db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Ваш профиль уже добавлен. Обновите страницу') from None
    return {'id': employee.id, 'version': employee.version, 'assigned': assigned}


@router.post('/members/{identity}/invitation')
def renew(identity: str, body: Version, user=Depends(require('team.write')), db=Depends(db_session)):
    service.require_owner(user); lock_team(db, user['tenant_id'])
    employee = owned(db, Employee, identity, user['tenant_id'])
    account = service.local_account(db, user['tenant_id'], employee.subject)
    if not employee.active or account is None or not account.active or account.password_hash is not None:
        raise HTTPException(409, 'Новую ссылку можно выдать только активному сотруднику без установленного пароля')
    if account.version != body.account_version: raise HTTPException(409, 'Приглашение уже изменено. Обновите команду')
    claim(db, employee, body.version); link = service.invitation(account)
    log(db, user, 'team.invitation_renewed', {'employee_id': employee.id, 'account_id': account.id}); db.commit()
    return {'id': employee.id, 'version': employee.version, **link}


@router.post('/assign')
def distribute(user=Depends(require('team.write')), db=Depends(db_session)):
    service.require_owner(user)
    lock_team(db, user['tenant_id']); assigned = assign_open(db, user)
    log(db, user, 'team.queue_distributed', {'assigned': assigned}); db.commit()
    return {'assigned': assigned}
