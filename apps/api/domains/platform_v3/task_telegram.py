from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, Depends
from ...security import db_session, require
from ...services import task_telegram as service
from .ops_common import private_response

router = APIRouter(prefix='/settings/task-telegram', tags=['platform-task-telegram'], dependencies=[Depends(private_response)])


class TaskTelegramInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    digest_enabled: bool = False
    mentions_enabled: bool = True
    daily_minute: int = Field(540, ge=0, le=1439)
    global_enabled: bool | None = None
    global_version: int = Field(0, ge=0)


class TaskTelegramSettings(TaskTelegramInput):
    can_admin: bool
    linked: bool
    link_ready: bool
    expires_at: datetime | None
    preview: str
    timezone: str


class TaskTelegramLink(BaseModel):
    command: str
    expires_at: datetime


@router.get('', response_model=TaskTelegramSettings)
def settings(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return service.settings(db, user)


@router.put('', response_model=TaskTelegramSettings)
def save(body: TaskTelegramInput, user=Depends(require('tasks.read')), db=Depends(db_session)):
    result = service.save_settings(db, user, body); db.commit(); return result


@router.post('/link', response_model=TaskTelegramLink, status_code=201)
def link(user=Depends(require('tasks.read')), db=Depends(db_session)):
    result = service.issue_link(db, user); db.commit(); return result


@router.delete('/link', status_code=204)
def revoke(user=Depends(require('tasks.read')), db=Depends(db_session)):
    service.revoke_link(db, user); db.commit()
