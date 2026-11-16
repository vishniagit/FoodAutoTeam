"""Atomic task batches and exact, server-owned inverse snapshots."""
from datetime import datetime, timedelta
import json
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Audit, now
from ..workspace_models import Employee
from . import platform_tasks as tasks, task_transitions
from .audit import log
from .operations import claim
from .sla import utc
from .task_access import can_work, assignee


def snapshot(db, user, task, fields):
    before = {field: getattr(task, field) for field in fields if field in ('status', 'assignee_id', 'checklist', 'title', 'priority')}
    if 'complete' in fields: before['status'] = task.status
    if 'due_on' in fields:
        before.update(due_at=utc(task.due_at).isoformat() if task.due_at else None, sla_snapshot=task.sla_snapshot or {})
    if fields & {'description', 'labels'}: before['sla_snapshot'] = task.sla_snapshot or {}
    if 'sku_id' in fields: before['object_ref'] = task.object_ref
    return before


def lock_people(db, user, ids):
    list(db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id'],
        Employee.id.in_(ids)).order_by(Employee.id).with_for_update()))


def change(db, user, patches):
    lock_people(db, user, {patch.assignee_id for _, patch in patches if patch.assignee_id})
    items, inverse = [], []
    reversible = True
    for identity, patch in sorted(patches):
        task = tasks.get(db, user, identity, True)
        fields = patch.model_fields_set - {'version'}
        before = snapshot(db, user, task, fields)
        item = tasks.patch(db, user, identity, patch)
        items.append(item)
        if 'checklist' in fields:
            canonical = lambda rows: sorted(json.dumps(row, sort_keys=True) for row in rows)
            reversible &= canonical(before['checklist']) == canonical(item['checklist'])
        if 'assignee_id' in fields and 'team.write' not in tasks.permissions(user):
            reversible = False
        inverse.append({'id': identity, 'version': item['version'], 'before': before})
    # The 10-second window starts after the final task has been written.
    receipt = None
    if reversible:
        receipt = Audit(tenant_id=user['tenant_id'], actor=user['id'], action='interaction.tasks.changed',
            created_at=now(), detail={'items': inverse})
        db.add(receipt)
        db.flush()
    return {'items': items, 'undo_id': receipt.id if receipt else None,
            'undo_until': utc(receipt.created_at) + timedelta(seconds=10) if receipt else None}


def undo(db, user, receipt_id):
    receipt = db.scalar(select(Audit).where(Audit.id == receipt_id, Audit.tenant_id == user['tenant_id'],
        Audit.actor == user['id'], Audit.action == 'interaction.tasks.changed').with_for_update())
    if receipt is None: raise HTTPException(404, 'Действие не найдено')
    if db.scalar(select(Audit.id).where(Audit.tenant_id==user['tenant_id'],Audit.action=='interaction.batch.undone',
        Audit.detail['receipt_id'].as_string()==receipt.id).limit(1)):
        raise HTTPException(409, 'Пакет уже отменён')
    if now() > utc(receipt.created_at) + timedelta(seconds=10):
        raise HTTPException(409, 'Время отмены истекло. Обновите данные')
    rows = receipt.detail['items']
    lock_people(db, user, {row['before']['assignee_id'] for row in rows if row['before'].get('assignee_id')})
    locked = []
    for row in sorted(rows, key=lambda row: row['id']):
        task = tasks.get(db, user, row['id'], True)
        if task.version != row['version']: raise HTTPException(409, 'Объект изменился. Пакет не отменён')
        if not can_work(db, task, user): raise HTTPException(403, 'Нет прав на изменение задачи')
        before = row['before']
        if 'assignee_id' in before:
            tasks.core.authorize(user, 'team.write')
            if before['assignee_id']: assignee(db, before['assignee_id'], task.role, user['tenant_id'])
        if 'status' in before: tasks.check_transition(db, user, task, before['status'])
        locked.append((task, row))
    items = []
    for task, row in locked:
        before = dict(row['before'])
        status = before.pop('status', None)
        if status and status != task.status:
            task_transitions.change_status(db, task, task.version, status, mode='manual',
                source_kind='task.interaction_undo', actor=user['id'])
        if before:
            claim(db, task, task.version)
            for field, value in before.items():
                setattr(task, field, datetime.fromisoformat(value) if field == 'due_at' and value else value)
            if 'assignee_id' in before:
                from .personal_notifications import assigned
                assigned(db, task)
        # Invalidate receipts even when an inverse restores an unchanged value.
        if not before and (not status or status == row['before'].get('status') == task.status) and task.version == row['version']:
            claim(db, task, task.version)
        log(db, user, 'interaction.task.undone', {'id': task.id, 'receipt_id': receipt.id})
        items.append(tasks.detail(db, user, task))
    log(db,user,'interaction.batch.undone',{'receipt_id':receipt.id,'count':len(items)})
    return items
