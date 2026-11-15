"""Versioned interaction receipts; reuse task ACL, writers and the audit ledger."""
from datetime import datetime, timedelta, timezone
import json
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from ...models import Audit, now
from ...security import db_session, require, permissions
from ...services import platform_tasks as tasks, task_transitions
from ...services.audit import log
from ...services.task_access import can_work
from .core_schemas import TaskPatch, TaskDetail
from .ops_schemas import FeedbackItem, Expense


class InteractionTaskResult(BaseModel):
    item: TaskDetail
    undo_id: str | None
    undo_until: datetime | None


def private(response: Response):
    response.headers['Cache-Control'] = 'no-store'


router = APIRouter(prefix='/interaction', tags=['platform-interaction'], dependencies=[Depends(private)])


@router.get('/feedback/{identity}', response_model=FeedbackItem)
def feedback_link(identity: str, user=Depends(require('reviews.read')), db=Depends(db_session)):
    from ...services import platform_feedback
    return platform_feedback.get(db, user, identity)


@router.get('/expenses/{identity}', response_model=Expense)
def expense_link(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ...services import cash_ledger
    from ...opex_models import OpexEntry
    row = db.scalar(cash_ledger.visible_query(db, user).where(OpexEntry.id == identity))
    if row is None:
        raise HTTPException(404, 'Операция не найдена')
    return cash_ledger.present(row)


class InteractionTaskPatch(TaskPatch):
    id: str = Field(min_length=1, max_length=100)


class InteractionBatch(BaseModel):
    items: list[InteractionTaskPatch] = Field(min_length=1, max_length=10000)

    @model_validator(mode='after')
    def unique(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError('Задача повторяется в пакете')
        return self


class InteractionBatchResult(BaseModel):
    items: list[TaskDetail]
    undo_id: str | None
    undo_until: datetime | None


class AssignOverdue(BaseModel):
    assignee_id: str = Field(min_length=1, max_length=100)


@router.post('/assign-overdue', response_model=InteractionBatchResult)
def assign_overdue(body: AssignOverdue, user=Depends(require('team.write')), db=Depends(db_session)):
    from ...services import interaction
    from ...workspace_models import Employee
    from ...models import Task
    tasks.core.authorize(user, 'tasks.write')
    person = db.scalar(select(Employee).where(Employee.tenant_id==user['tenant_id'], Employee.id==body.assignee_id).with_for_update())
    if not person or not person.active or not person.subject: raise HTTPException(422, 'Нужен активный сотрудник с личным входом')
    rows = list(db.scalars(tasks.query_visible_tasks(user).where(Task.status.in_(tasks.tasks_v2.ACTIVE),
        Task.assignee_id.is_(None), Task.due_at < now(), Task.role.in_(person.roles)).order_by(Task.id).limit(10001).with_for_update()))
    if len(rows)>10000: raise HTTPException(422, 'Больше 10 000 задач: сузьте объём назначения')
    with db.begin_nested():
        value = interaction.change(db,user,[(row.id,TaskPatch(version=row.version,assignee_id=person.id)) for row in rows])
    db.commit()
    return value


@router.post('/task-batches', response_model=InteractionBatchResult)
def change_tasks(body: InteractionBatch, user=Depends(require('tasks.write')), db=Depends(db_session)):
    from ...services import interaction
    patches = [(item.id, TaskPatch(**item.model_dump(exclude={'id'}, exclude_unset=True))) for item in body.items]
    with db.begin_nested():
        value = interaction.change(db, user, patches)
    db.commit()
    return value


@router.post('/tasks/{identity}', response_model=InteractionTaskResult)
def change_task(identity: str, body: TaskPatch, user=Depends(require('tasks.write')), db=Depends(db_session)):
    from ...services import interaction
    with db.begin_nested():
        value = interaction.change(db, user, [(identity, body)])
    db.commit()
    return {'item': value['items'][0], 'undo_id': value['undo_id'], 'undo_until': value['undo_until']}


@router.post('/undo-batches/{receipt_id}', response_model=list[TaskDetail])
def undo_tasks(receipt_id: str, user=Depends(require('tasks.write')), db=Depends(db_session)):
    from ...services import interaction
    with db.begin_nested():
        items = interaction.undo(db, user, receipt_id)
    db.commit()
    return items


@router.post('/undo/{receipt_id}', response_model=TaskDetail)
def undo_task(receipt_id: str, user=Depends(require('tasks.write')), db=Depends(db_session)):
    items = undo_tasks(receipt_id, user, db)
    return items[0]
