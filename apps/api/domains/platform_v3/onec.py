"""P27: 1C settings, receipt history and unmatched article follow-up.

    Delegates all key/freshness writes to core operations and their audit.
"""
from typing import Any
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...domains import warehouse_stock as core
from ...models import Task, now
from ...security import db_session, require
from ...services import onec_stock, platform_tasks
from ...services.catalog_code_reservation import writer_lease
from .core_schemas import TaskCreate, TaskDetail
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-onec'], dependencies=[Depends(private_response)])


@router.get('/settings/onec-stock', response_model=dict[str, Any])
def settings(user=Depends(require('integrations.read')), db=Depends(db_session)):
    value = core.settings(user, db)
    warehouse = onec_stock.overview(db, user['tenant_id'])
    snapshot = onec_stock.latest(db, user['tenant_id'])
    return {**value, 'snapshot': warehouse['snapshot'], 'history': warehouse['history'],
            'matched': sum(bool(row['sku']) for row in warehouse['products']) if snapshot else None,
            'unmatched': sum(not row['sku'] for row in warehouse['products']) if snapshot else None,
            'rows': snapshot.row_count if snapshot else None,
            'warehouse_freshness': onec_stock.warehouse_freshness(db, user['tenant_id'])}


@router.post('/settings/onec-stock/key', response_model=dict[str, str])
def issue(user=Depends(require('integrations.write')), db=Depends(db_session)):
    return core.issue(user, db)


@router.delete('/settings/onec-stock/key', response_model=dict[str, bool])
def revoke(user=Depends(require('integrations.write')), db=Depends(db_session)):
    return core.revoke(user, db)


@router.put('/settings/onec-stock/freshness', response_model=dict[str, Any])
def freshness(body: core.FreshnessInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    return core.save_freshness(body, user, db)


class MatchTask(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str = Field(min_length=1, max_length=64)


@router.post('/supply/warehouse/matching-task', response_model=TaskDetail,
             dependencies=[Depends(require('catalog.read')), Depends(whole_assortment)])
def matching_task(body: MatchTask, user=Depends(require('tasks.write')), db=Depends(db_session)):
    # P15 maps marketplace offers only. A 1C article needs catalog review.
    writer_lease(db)
    row = next((row for row in onec_stock.overview(db, user['tenant_id'])['products'] if row['code'] == body.code), None)
    if row is None:
        raise HTTPException(404, 'Артикул отсутствует в последнем снимке 1С')
    if row['sku']:
        raise HTTPException(409, 'Артикул уже сопоставлен с товаром')
    ref = 'onec:' + body.code
    role = 'head' if set(user['roles']) & {'head', 'admin'} else user['roles'][0]
    existing = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.object_ref == ref,
        Task.source == 'manual', Task.role == role, Task.status.not_in(['done', 'cancelled'])))
    if existing:
        return platform_tasks.detail(db, user, platform_tasks.get(db, user, existing.id))
    value = platform_tasks.create(db, user, TaskCreate(title='Сопоставить артикул 1С: ' + body.code,
        role=role, due_on=now().date()+timedelta(days=1)))
    task = platform_tasks.get(db, user, value['id'])
    task.object_ref = ref
    from ...services.audit import log
    log(db, user, 'warehouse.matching_requested', {'task_id': task.id, 'code': body.code})
    db.flush()
    value = platform_tasks.detail(db, user, task)
    db.commit()
    return value
