"""Editable manual task fields guarded by version and assignment."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from ..models import Task
from ..security import db_session, require
from ..services.operations import claim, owned
from ..services.task_access import can_work
from ..services.audit import log
router = APIRouter(prefix='/v2/tasks', tags=['task-details'])
class DetailsInput(BaseModel):
    version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=200)
    priority: Literal['normal', 'high']
@router.put('/{identity}/details')
def edit(identity: str, body: DetailsInput, user=Depends(require('tasks.write')), db=Depends(db_session)):
    task = owned(db, Task, identity, user['tenant_id'])
    if task.source not in ('manual', 'recurring', 'process'): raise HTTPException(422, 'Название автоматической задачи задаётся правилом')
    if task.status in ('done','cancelled'): raise HTTPException(422, 'Завершённую задачу нельзя изменять')
    if not can_work(db, task, user): raise HTTPException(403, 'Задача назначена другому сотруднику')
    title = body.title.strip()
    if len(title)<3: raise HTTPException(422, 'Введите название от 3 символов')
    before = {'title':task.title,'priority':task.priority}
    claim(db,task,body.version)
    task.title, task.priority = title, body.priority
    log(db,user,'task.details_changed',{'id':task.id,'before':before,'after':{'title':title,'priority':body.priority}})
    db.commit()
    return {'id':task.id,'version':task.version}
