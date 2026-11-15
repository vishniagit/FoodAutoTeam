"""Versioned interaction receipts; reuse task ACL, writers and the audit ledger."""
from datetime import datetime, timedelta, timezone
import json
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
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


@router.post('/tasks/{identity}', response_model=InteractionTaskResult)
def change_task(identity: str, body: TaskPatch, user=Depends(require('tasks.write')), db=Depends(db_session)):
    # Snapshot comes from the server, never from a client-supplied inverse patch.
    task = tasks.get(db, user, identity)
    before = {'status': task.status, 'assignee_id': task.assignee_id,
              'checklist': tasks.detail(db, user, task)['checklist'],
              'due_on': task.due_at.astimezone(tasks.tasks_v2.ZONE).date().isoformat()
              if task.due_at.tzinfo else task.due_at.replace(tzinfo=timezone.utc).astimezone(tasks.tasks_v2.ZONE).date().isoformat()}
    item = tasks.patch(db, user, identity, body)
    fields = body.model_fields_set - {'version'}
    reversible = fields <= {'status', 'assignee_id', 'due_on', 'checklist'} and item['status'] not in ('done', 'cancelled')
    if 'checklist' in fields:
        # Only order is reversible here; adding/removing/checking steps uses its original writer.
        canonical = lambda items: sorted(json.dumps(i, sort_keys=True) for i in items)
        reversible = reversible and canonical(before['checklist']) == canonical(item['checklist'])
    # A self-claim cannot be unassigned using the existing manager ACL.
    if 'assignee_id' in fields and 'team.write' not in permissions(user):
        reversible = False
    receipt = None
    if reversible:
        receipt = Audit(tenant_id=user['tenant_id'], actor=user['id'], action='interaction.task.changed',
                        detail={'id': identity, 'version': item['version'],
                                'before': {field: before[field] for field in fields}})
        db.add(receipt)
        db.flush()
    db.commit()
    return {'item': item, 'undo_id': receipt.id if receipt else None,
            'undo_until': receipt.created_at + timedelta(seconds=10) if receipt else None}


@router.post('/undo/{receipt_id}', response_model=TaskDetail)
def undo_task(receipt_id: str, user=Depends(require('tasks.write')), db=Depends(db_session)):
    receipt = db.scalar(select(Audit).where(Audit.id == receipt_id, Audit.tenant_id == user['tenant_id'],
        Audit.actor == user['id'], Audit.action == 'interaction.task.changed').with_for_update())
    if receipt is None:
        raise HTTPException(404, 'Действие не найдено')
    at = receipt.created_at.replace(tzinfo=timezone.utc) if receipt.created_at.tzinfo is None else receipt.created_at
    if now() > at + timedelta(seconds=10):
        raise HTTPException(409, 'Время отмены истекло. Обновите данные')
    detail = receipt.detail
    # Lock employees through the existing writer before locking the task.
    inverse = dict(detail['before'])
    previous_status = inverse.pop('status', None)
    if inverse:
        tasks.patch(db, user, detail['id'], TaskPatch(version=detail['version'], **inverse))
    task = tasks.get(db, user, detail['id'], True)
    if not inverse and task.version != detail['version']:
        raise HTTPException(409, 'Объект изменился после действия. Отмена не применена')
    if previous_status and previous_status != task.status:
        if not can_work(db, task, user):
            raise HTTPException(403, 'Нет прав на изменение задачи')
        if previous_status in ('done', 'cancelled') or task.status in ('done', 'cancelled'):
            raise HTTPException(422, 'Завершение задачи нельзя отменить')
        task_transitions.change_status(db, task, task.version, previous_status, mode='manual',
                                      source_kind='task.interaction_undo', actor=user['id'])
    log(db, user, 'interaction.task.undone', {'id': task.id, 'receipt_id': receipt.id})
    item = tasks.detail(db, user, task)
    db.commit()
    return item
