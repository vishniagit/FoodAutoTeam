"""Release 10: company task types, task stages and «если → то» automations."""
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...security import db_session, require
from ...services import automations as engine_service, company_task_types as types_service

router = APIRouter(tags=['platform-automations'])


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


def trimmed(value):
    value = value.strip() if isinstance(value, str) else value
    if value == '': raise ValueError('Название не может быть пустым')
    return value


class TypeCreate(Strict):
    name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=40)
    priority: Literal['normal', 'high'] = 'normal'
    due_days: int | None = Field(default=None, ge=0, le=365)
    checklist: list[str] = Field(default_factory=list, max_length=30)
    stages: list[str] = Field(default_factory=list, max_length=12)
    _name = field_validator('name')(trimmed)


class TypeUpdate(Strict):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=40)
    priority: Literal['normal', 'high'] | None = None
    due_days: int | None = Field(default=None, ge=0, le=365)
    checklist: list[str] | None = Field(default=None, max_length=30)
    stages: list[str] | None = Field(default=None, max_length=12)
    active: bool | None = None
    _name = field_validator('name')(trimmed)


class StageInput(Strict):
    version: int = Field(ge=1)
    stage: str | None = Field(default=None, max_length=60)


class Condition(Strict):
    field: str = Field(max_length=40)
    op: Literal['eq', 'neq', 'contains', 'gt', 'lt', 'empty', 'not_empty']
    value: str | None = Field(default=None, max_length=200)


class Action(Strict):
    type: Literal['create_task', 'notify', 'set_field']
    title: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=40)
    priority: Literal['normal', 'high'] | None = None
    due_days: int | None = Field(default=None, ge=0, le=60)
    type_code: str | None = Field(default=None, max_length=40)
    roles: list[str] | None = Field(default=None, max_length=10)
    text: str | None = Field(default=None, max_length=250)
    field_key: str | None = Field(default=None, max_length=40)
    value: str | bool | None = Field(default=None)


class AutomationInput(Strict):
    name: str = Field(min_length=1, max_length=120)
    trigger: str = Field(max_length=60)
    conditions: list[Condition] = Field(default_factory=list, max_length=10)
    actions: list[Action] = Field(min_length=1, max_length=5)
    active: bool = True
    _name = field_validator('name')(trimmed)


class AutomationUpdate(Strict):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    trigger: str | None = Field(default=None, max_length=60)
    conditions: list[Condition] | None = Field(default=None, max_length=10)
    actions: list[Action] | None = Field(default=None, min_length=1, max_length=5)
    active: bool | None = None


@router.get('/task-types/company')
def company_types(all: bool = False, user=Depends(require('tasks.read')), db=Depends(db_session)):
    """Company task types with their checklist template and stages."""
    return types_service.catalog(db, user, include_inactive=all)


@router.post('/task-types/company', status_code=201)
def create_type(body: TypeCreate, user=Depends(require('automation.write')), db=Depends(db_session)):
    result = types_service.create(db, user, body); db.commit()
    return result


@router.patch('/task-types/company/{code}')
def update_type(code: str, body: TypeUpdate, user=Depends(require('automation.write')), db=Depends(db_session)):
    result = types_service.update(db, user, code, body); db.commit()
    return result


@router.put('/tasks/{identity}/stage')
def task_stage(identity: str, body: StageInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    from ...services import platform_tasks
    from ...services.task_access import can_work
    from fastapi import HTTPException
    task = platform_tasks.get(db, user, identity, True)
    if task.version != body.version: raise HTTPException(409, 'Задача изменилась. Обновите страницу')
    if not can_work(db, task, user): raise HTTPException(403, 'Нет доступа к задаче')
    types_service.set_stage(db, user, task, body.stage); db.commit()
    return jsonable_encoder(platform_tasks.detail(db, user, task))


@router.get('/automations')
def automations(user=Depends(require('automation.write')), db=Depends(db_session)):
    """Automations with the catalog of events, conditions and actions."""
    return jsonable_encoder(engine_service.listing(db, user))


@router.post('/automations', status_code=201)
def create_automation(body: AutomationInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    result = engine_service.create(db, user, body); db.commit()
    return jsonable_encoder(result)


@router.patch('/automations/{identity}')
def update_automation(identity: str, body: AutomationUpdate, user=Depends(require('automation.write')), db=Depends(db_session)):
    result = engine_service.update(db, user, identity, body); db.commit()
    return jsonable_encoder(result)


@router.post('/automations/trial')
def trial_automation(body: AutomationInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    """Dry run against the last 30 days of events: how often it would have fired."""
    return jsonable_encoder(engine_service.trial(db, user, body))


@router.get('/automations/{identity}/runs')
def automation_runs(identity: str, user=Depends(require('automation.write')), db=Depends(db_session)):
    return jsonable_encoder(engine_service.runs(db, user, identity))
