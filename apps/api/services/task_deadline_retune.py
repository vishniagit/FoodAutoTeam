"""Reviewable F3 data migration; optimistic preimages prevent stale retuning."""
from hashlib import sha256
import json
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Task
from ..calendar_models import BusinessCalendar
from ..domains.business_calendar import calendar_for
from . import workspace_signals
from .sla import deadline_for_task, utc
from .operations import claim
from .audit import log


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def plan(db, tenant):
    days = {workspace_signals.source_of(code):spec.get('days',1) for code,spec in workspace_signals.CATALOG.items()}
    config = calendar_for(db, tenant)
    rows = []
    for task in db.scalars(select(Task).where(Task.tenant_id==tenant,Task.source.in_(days),
            Task.status.not_in(('done','cancelled'))).order_by(Task.id)):
        minutes = days[task.source] * (config['end_minute']-config['start_minute'])
        due, snapshot = deadline_for_task(db,tenant,task.created_at,minutes)
        if task.due_at and utc(task.due_at)==due and (task.sla_snapshot or {}).get('basis')=='business_minutes': continue
        rows.append({'id':task.id,'version':task.version,'status':task.status,'before_due_at':utc(task.due_at).isoformat(),
            'before_snapshot':task.sla_snapshot or {},'after_due_at':due.isoformat(),'after_snapshot':snapshot})
    value = {'migration':'F3-working-deadlines-v1','tenant_id':tenant,'calendar':config,'items':rows}
    return {**value,'sha256':digest(value)}


def apply(db, user, expected):
    from datetime import datetime
    # Lock tasks in the same deterministic order as the batch writer.
    list(db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],
        Task.id.in_([row['id'] for row in expected['items']])).order_by(Task.id).with_for_update().execution_options(populate_existing=True)))
    db.scalar(select(BusinessCalendar).where(BusinessCalendar.tenant_id==user['tenant_id'])
        .with_for_update().execution_options(populate_existing=True))
    current = plan(db,user['tenant_id'])
    if current != expected: raise HTTPException(409,'План пересчёта устарел: сначала сформируйте новый отчёт')
    for item in current['items']:
        task = db.get(Task,item['id'])
        claim(db,task,item['version'])
        task.due_at=datetime.fromisoformat(item['after_due_at'])
        task.sla_snapshot={**item['after_snapshot'],**{key:value for key,value in item['before_snapshot'].items() if key in ('signal_group','grouped_into','platform')}}
        log(db,user,'task.deadline_retuned',{'id':task.id,'before':item['before_due_at'],'after':item['after_due_at'],'plan_sha256':current['sha256']})
    # Persist the reviewed preset for existing tenants without changing custom calendars.
    if current['calendar']['version']==0:
        values={key:value for key,value in current['calendar'].items() if key!='version'}
        calendar=BusinessCalendar(tenant_id=user['tenant_id'],version=1,**values)
        db.add(calendar);db.flush()
        log(db,user,'business_calendar.created_preset',{'id':calendar.id,'version':1,'preset':'rf_2026_2027','config':values})
    log(db,user,'workspace.tasks_retuned',{'changed':len(current['items']),'plan_sha256':current['sha256']})
    return len(current['items'])
