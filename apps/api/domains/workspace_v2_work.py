"""Workspace daily work, tasks, search and automation configuration."""
from datetime import date
from typing import Annotated, Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..services import workspace_v2 as read
from ..services.audit import log
from ..services.operations import claim
from .workspace_v2_router import router


@router.get('/me/day')
def day(user=Depends(require('tasks.read')),db=Depends(db_session)):
    return read.day(db,user)


@router.get('/integrations/status')
def integrations(user=Depends(require('integrations.read')),db=Depends(db_session)):
    return {'items':read.source_status(db,user['tenant_id'])}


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


def task_schedule_create(body:ScheduleInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import recurring_v2
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    row=recurring_v2.create(db,user,body);db.commit()
    return {'id':row.id,'next_on':row.next_on.isoformat(),'described':recurring_v2.described(row)}


def task_schedule_edit(schedule_id:str,body:ScheduleEdit,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import recurring_v2
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    row=recurring_v2.edit(db,user,schedule_id,body);db.commit()
    return {'id':row.id,'version':row.version,'next_on':row.next_on.isoformat() if row.active else None,'described':recurring_v2.described(row)}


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
