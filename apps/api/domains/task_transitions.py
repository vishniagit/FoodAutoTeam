"""Future task fact reads. Unmounted until status writers are instrumented."""
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import load_only
from ..models import Task
from ..security import db_session, permissions, require
from ..task_transition_models import TaskTransitionFact as Fact
from ..services import task_transitions as service
from ..services.pagination import CursorError, decode, fingerprint
from ..services.task_visibility import query_visible_tasks
from .paged_lists import clean_search, page

router=APIRouter(tags=['task-transitions'])
Mode=Literal['manual','domain_condition','rule']
Status=Literal['open','in_progress','waiting','done','cancelled']


def task_item(row):
    return {key:getattr(row,key) for key in ('id','title','role','status','version')}


def owned_task(db,user,identity):
    row=db.scalar(query_visible_tasks(user).where(Task.id==identity).options(load_only(Task.id,Task.title,Task.role,Task.status,Task.version)))
    if row is None:raise HTTPException(404,'Задача не найдена')
    return row


@router.get('/task-transitions/tasks')
def tasks(response:Response,limit:int=Query(25,ge=1,le=100),q:str|None=Query(None,min_length=1,max_length=120),
          cursor:str|None=Query(None,max_length=2048),user=Depends(require('tasks.read')),db=Depends(db_session)):
    q=clean_search(q);query=query_visible_tasks(user).options(load_only(Task.id,Task.title,Task.role,Task.status,Task.version,Task.created_at))
    if q is not None:query=query.where(Task.title.contains(q,autoescape=True))
    return page(db,user,'transition-tasks',query,Task,{'q':q},limit,cursor,lambda rows:[task_item(row) for row in rows],response)


@router.get('/task-transitions/tasks/{task_id}')
def task_detail(task_id:str,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    row=owned_task(db,user,task_id)
    start=db.scalar(select(func.min(Fact.event_at)).where(Fact.tenant_id==user['tenant_id'],Fact.task_id==task_id))
    response.headers['Cache-Control']='no-store'
    return {**task_item(row),'tracking':{'has_observed_facts':start is not None,
        'first_observed_at':service.stored_instant(start).isoformat() if start else None,
        'coverage_basis':'this_fact_stream_only','legacy_audit_history_included':False}}


def selection(db,user,task_id,mode,to_status,since,until,at):
    if task_id is not None:owned_task(db,user,task_id)
    since,until=service.window(since,until,at)
    return service.filtered(user,task_id,mode,to_status,since,until),since,until


@router.get('/task-transitions/summary')
def summary(response:Response,task_id:str|None=Query(None,min_length=1,max_length=128),mode:Mode|None=None,
            to_status:Status|None=None,since:datetime|None=None,until:datetime|None=None,
            user=Depends(require('tasks.read')),db=Depends(db_session)):
    at=service.now();query,start,end=selection(db,user,task_id,mode,to_status,since,until,at)
    response.headers['Cache-Control']='no-store'
    return service.summary(db,user,query,at,start,end)


@router.get('/task-transitions')
def facts(response:Response,task_id:str|None=Query(None,min_length=1,max_length=128),mode:Mode|None=None,
          to_status:Status|None=None,since:datetime|None=None,until:datetime|None=None,
          limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
          user=Depends(require('tasks.read')),db=Depends(db_session)):
    filters={'task_id':task_id,'mode':mode,'to_status':to_status,'since':since.isoformat() if since else None,'until':until.isoformat() if until else None}
    at=service.now()
    if cursor is not None:
        digest=fingerprint('task-transitions',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),filters)
        try:at=decode(cursor,digest).as_of
        except CursorError as error:raise HTTPException(422,str(error)) from None
    query,_,_=selection(db,user,task_id,mode,to_status,since,until,at)
    def serialize(rows):
        for row in rows:service.check(row)
        return [service.presented(row) for row in rows]
    return page(db,user,'task-transitions',query,Fact,filters,limit,cursor,serialize,response)


@router.get('/task-transitions/{fact_id}')
def detail(fact_id:str,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    row=db.scalar(service.visible_query(user).where(Fact.id==fact_id))
    if row is None:raise HTTPException(404,'Факт перехода не найден')
    service.check(row);response.headers['Cache-Control']='no-store'
    return service.presented(row)
