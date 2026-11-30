"""Workspace daily work, tasks, search and automation configuration."""
from datetime import date
from typing import Annotated, Literal
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require, permissions
from ..models import Task
from ..workspace_models import Supplier, PurchaseOrder
from ..services import workspace_v2 as read
from ..services.operations import claim
from ..services.audit import log
from ..services.task_visibility import query_visible_tasks
from ..services.task_presenter import task_dict
from .workspace_v2_router import router


@router.get('/me/day')
def day(user=Depends(require('tasks.read')),db=Depends(db_session)):
    return read.day(db,user)


@router.get('/me/metrics')
def today_metrics(until:date|None=None,user=Depends(require('tasks.read')),db=Depends(db_session)):
    from datetime import timedelta
    from ..services.marketplace_reports import today
    from ..services import today_metrics as metrics
    end=until or today()-timedelta(days=1)
    if end>=today() or end<date.min+timedelta(days=89):raise HTTPException(422,'Выберите завершённый день с доступным предыдущим периодом')
    from ..services.report_cache import cached
    # Two finance passes take ~2 s; the home page asks every 5 minutes.
    return cached(db,user,'me-metrics',lambda:metrics.report(db,user,end),str(end))


@router.get('/integrations/status')
def integrations(user=Depends(require('integrations.read')),db=Depends(db_session)):
    return {'items':read.source_status(db,user['tenant_id'])}


@router.get('/tasks')
def task_queue(closed:bool=False,scope:Literal['mine','team']='team',limit:int=Query(300,ge=1,le=10000),q:str=Query('',max_length=120),role:str=Query('',max_length=40),source:str=Query('',max_length=60),status:str=Query('',max_length=20),view:str=Query('',max_length=20),sort:Literal['due','priority','newest']='due',user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Open tasks by due date, or those closed in the last 30 days."""
    from ..services import tasks_v2
    return tasks_v2.queue(db,user,closed=closed,scope=scope,limit=limit,q=q,role=role,source=source,status=status,view=view,sort=sort)


class StepInput(BaseModel):
    # Keep the existing OpenAPI component name when Pydantic qualifies it.
    __module__ = 'apps.api.domains.workspace_v2'

    key:str|None=Field(None,max_length=40)
    label:str=Field(min_length=1,max_length=200)
    done:bool=False


class ChecklistInput(BaseModel):
    version:int=Field(ge=1)
    items:list[StepInput]=Field(max_length=30)


@router.put('/tasks/{task_id}/checklist')
def task_checklist(task_id:str,body:ChecklistInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """The task's steps, as the person ticks, adds and removes them."""
    from ..services import tasks_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id).with_for_update())
    if not row:raise HTTPException(404,'Задача не найдена')
    tasks_v2.set_checklist(db,user,row,body.items,body.version)
    db.commit()
    return {**task_dict(row,db,user),**tasks_v2.detail(db,user,row)}


class ScheduleInput(BaseModel):
    title:str=Field(min_length=3,max_length=200)
    role:str=Field(max_length=40)
    priority:Literal['normal','high']='normal'
    every:Literal['day','week','month','workday','interval']
    weekday:int|None=Field(None,ge=0,le=6)
    monthday:int|None=Field(None,ge=-1,le=31)
    weekdays:list[Annotated[int,Field(ge=0,le=6)]]=Field(default_factory=list,max_length=7)
    interval_days:int=Field(1,ge=1,le=365)
    anchor_on:date|None=None
    assignee_id:str|None=Field(None,max_length=100)
    move_to_workday:bool=False
    due_days:int=Field(0,ge=0,le=30)
    sku_id:str|None=None
    active:bool=True
    steps:list[Annotated[str,Field(max_length=200)]]=Field(default_factory=list,max_length=30)


class ScheduleEdit(ScheduleInput):
    version:int=Field(ge=1)


@router.get('/tasks/schedules')
def task_schedules(sku_id:str|None=Query(None,max_length=64),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Recurring tasks: what repeats, when next, the task now open; or those about one product."""
    from ..services import recurring_v2
    return recurring_v2.listing(db,user,sku_id)


@router.post('/tasks/schedules',status_code=201)
def task_schedule_create(body:ScheduleInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import recurring_v2
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    row=recurring_v2.create(db,user,body);db.commit()
    return {'id':row.id,'next_on':row.next_on.isoformat(),'described':recurring_v2.described(row)}


@router.put('/tasks/schedules/{schedule_id}')
def task_schedule_edit(schedule_id:str,body:ScheduleEdit,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import recurring_v2
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    row=recurring_v2.edit(db,user,schedule_id,body);db.commit()
    return {'id':row.id,'version':row.version,'next_on':row.next_on.isoformat() if row.active else None,'described':recurring_v2.described(row)}


@router.get('/tasks/export')
def task_export(scope:Literal['mine','team']='team',closed:bool=False,view:str=Query('',max_length=20),role:str=Query('',max_length=40),source:str=Query('',max_length=60),
                status:str=Query('',max_length=20),q:str=Query('',max_length=120),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """The task queue as filtered on screen, for Excel."""
    import csv,io
    from datetime import datetime
    from fastapi import Response
    from ..services import tasks_v2
    data=tasks_v2.queue(db,user,closed=closed,scope=scope,limit=10000)
    words=q.lower().split()
    items=[t for t in data['items'] if (closed or view in ('','open') or t['bucket']==view) and (not role or t['role']==role) and (not source or t['source']==source)
           and (not status or t['status']==status) and all(w in (t['title']+' '+(t['product']['name'] if t['product'] else '')+' '+(t['assignee_name'] or '')).lower() for w in words)]
    safe=lambda value:"'"+str(value) if str(value).lstrip().startswith(('=','+','-','@')) else str(value)  # Labels must not become formulas.
    when=lambda iso:datetime.fromisoformat(iso).astimezone(tasks_v2.ZONE).strftime('%d.%m.%Y %H:%M') if iso else ''
    output=io.StringIO();writer=csv.writer(output,delimiter=';')
    writer.writerow(['Задача','Статус','Роль','Исполнитель','Откуда','Товар','Артикул','Срок','Просрочена, дн.','Создана',*(['Закрыта','Как закрыта'] if closed else []),'Ссылка'])
    for t in items:
        writer.writerow([safe(t['title']),t['status_name'],t['role_name'],safe(t['assignee_name'] or ''),safe(t['source_name']),safe(t['product']['name'] if t['product'] else ''),
            safe(t['product']['code'] if t['product'] else ''),when(t['due_at']),t['overdue_days'] or '',when(t['created_at']),
            *([when(t.get('closed_at')),t.get('closed_how') or ''] if closed else []),'/tasks/'+t['id']])
    log(db,user,'tasks.exported',{'count':len(items),'closed':closed,'view':view,'role':role,'source':source})
    db.commit()
    name='tasks-closed' if closed else 'tasks'
    return Response(('\ufeff'+output.getvalue()).encode('utf-8'),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="{name}.csv"'})


@router.get('/tasks/time')
def tasks_time(days:int=Query(30,ge=7,le=92),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Where the team's hours went: by person, by kind of work, longest tasks."""
    from ..services import task_time_v2
    return task_time_v2.report(db,user,days)


@router.get('/tasks/{task_id}/time')
def task_time(task_id:str,user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Time recorded on one task."""
    from ..services import task_time_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id))
    if not row:raise HTTPException(404,'Задача не найдена')
    return task_time_v2.for_task(db,user,row)


@router.get('/tasks/{task_id}')
def task(task_id:str,user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import tasks_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id))
    if not row:raise HTTPException(404,'Задача не найдена')
    return {**task_dict(row,db,user),**tasks_v2.detail(db,user,row)}


class DueInput(BaseModel):
    due_on:date
    version:int=Field(ge=1)


@router.put('/tasks/{task_id}/due')
def task_due(task_id:str,body:DueInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """Move a task's due date."""
    from ..services import tasks_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id).with_for_update())
    if not row:raise HTTPException(404,'Задача не найдена')
    tasks_v2.reschedule(db,user,row,body.due_on,body.version)
    db.commit()
    return {**task_dict(row,db,user),**tasks_v2.detail(db,user,row)}


@router.get('/search')
def search(q:str=Query(min_length=1,max_length=120),user=Depends(require('catalog.read')),db=Depends(db_session)):
    start,end=read.period();items=[]
    for p in read.products(db,user,start,end,q=q,status='',limit=10)['items']:
        items.append({'kind':'Товары','id':p['id'],'title':p['name'],'subtitle':p['code'],'href':'/products/'+p['id']})
    pattern='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
    if 'tasks.read' in permissions(user):
        for t in db.scalars(query_visible_tasks(user).where(Task.title.ilike(pattern,escape='\\')).order_by(Task.created_at.desc()).limit(10)):
            items.append({'kind':'Задачи','id':t.id,'title':t.title,'href':'/tasks/'+t.id})
    if 'suppliers.read' in permissions(user):
        for s in db.scalars(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.name.ilike(pattern,escape='\\')).limit(5)):
            items.append({'kind':'Поставщики','id':s.id,'title':s.name,'href':'/supply/suppliers/'+s.id})
    if 'procurement.read' in permissions(user):
        for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id==user['tenant_id'],or_order(pattern)).limit(5)):
            items.append({'kind':'Заказы','id':o.id,'title':'Заказ '+o.id[:8],'href':'/supply/orders/'+o.id})
    return {'items':items}


def or_order(pattern):
    from sqlalchemy import or_
    return or_(PurchaseOrder.id.ilike(pattern,escape='\\'),PurchaseOrder.note.ilike(pattern,escape='\\'))


@router.get('/automation/rules')
def rules(user=Depends(require('automation.write')),db=Depends(db_session)):
    from ..services.workspace_signals import CATALOG
    from ..workspace_v2_models import WorkspaceSignalRule
    saved={r.code:r for r in db.scalars(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id']))}
    return {'items':[{'code':code,**definition,'mode':saved[code].mode if code in saved else 'disabled','version':saved[code].version if code in saved else 0,'config':{**definition['config'],**saved[code].config} if code in saved else definition['config'],'last_result':saved[code].last_result if code in saved else None} for code,definition in CATALOG.items()]}


class RuleConfig(BaseModel):
    assignee_id:str|None=Field(None,max_length=100)
    code:Literal['S1','S2','S3','S5','S6','S7','S8','S9','S13','S15','S16','S17','S18']
    version:int=Field(ge=0)
    mode:Literal['active','observe','disabled']
    config:dict[str,int]=Field(default_factory=dict)


@router.patch('/automation/rules')
def configure(body:RuleConfig,user=Depends(require('automation.write')),db=Depends(db_session)):
    from ..workspace_v2_models import WorkspaceSignalRule
    from ..services.workspace_signals import CATALOG
    from ..services.catalog_code_reservation import writer_lease
    writer_lease(db)
    definition=CATALOG[body.code]
    if body.assignee_id:
        from ..services.task_access import assignee
        assignee(db,body.assignee_id,definition['role'],user['tenant_id'])
    from ..services.workspace_signals import validated_config
    config=validated_config(body.code,body.config)
    rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],WorkspaceSignalRule.code==body.code).with_for_update())
    if (rule.version if rule else 0)!=body.version:raise HTTPException(409,'Правило изменено. Обновите настройки')
    if rule:claim(db,rule,body.version)
    else:rule=WorkspaceSignalRule(tenant_id=user['tenant_id'],code=body.code);db.add(rule)
    rule.mode=body.mode;rule.config=config;rule.last_run_at=None;rule.observations={}
    if 'assignee_id' in body.model_fields_set:rule.assignee_id=body.assignee_id
    log(db,user,'workspace.rule_configured',{'code':body.code,'mode':body.mode,'config':config,'assignee_id':rule.assignee_id,'version':rule.version})
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Правило уже создал другой пользователь')
    return {'version':rule.version}


@router.post('/automation/run')
def evaluate(user=Depends(require('automation.write')),db=Depends(db_session)):
    from ..workspace_v2_models import WorkspaceSignalRule
    from ..services.workspace_signals import run
    from ..services.catalog_code_reservation import writer_lease
    writer_lease(db)
    result=[{'code':r.code,**run(db,r)} for r in db.scalars(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],WorkspaceSignalRule.mode!='disabled').with_for_update())]
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Проверка уже выполняется')
    return {'items':result}
