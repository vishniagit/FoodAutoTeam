"""Unregistered additive effort pages; legacy measurement writes stay authoritative."""
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import and_, or_, select
from ..effort_models import EffortBaseline, TaskEffort
from ..models import Task, now
from ..security import ROLES, db_session, permissions, require
from ..services import effort_reads as reads
from ..services.effort import BASIS
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.search import contains_text
from .task_types import CATALOG

router = APIRouter(prefix='/effort', tags=['effort-bounded-reads'])


def context(user, endpoint, filters, cursor, response):
    digest = fingerprint(endpoint,user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),filters)
    try: bookmark = decode(cursor,digest) if cursor else None
    except CursorError as error: raise HTTPException(422,str(error)) from None
    response.headers['Cache-Control']='no-store'
    return digest,bookmark,bookmark.as_of if bookmark else utc(now())


def window(query, model, bookmark, at):
    query=query.where(model.created_at<=at)
    if bookmark:query=query.where(or_(model.created_at<bookmark.created_at,and_(model.created_at==bookmark.created_at,model.id<bookmark.identity)))
    return query.order_by(model.created_at.desc(),model.id.desc())


def page(rows,limit,digest,at,present):
    more=len(rows)>limit;rows=rows[:limit]
    token=encode(Cursor(utc(rows[-1]['created_at']),rows[-1]['id'],at,digest)) if more else None
    return {'items':present(rows),'has_more':more,'next_cursor':token,'limit':limit,'as_of':at.isoformat(),
        'cursor_signed':False,'consistency':'created_at_upper_bound_current_rows_not_snapshot','basis':BASIS}


def filters(q,role,start=None,end=None):
    if q is not None:
        q=q.strip()
        if not q:raise HTTPException(422,'Введите непустой запрос')
    if role is not None and role not in ROLES:raise HTTPException(422,'Неизвестная роль')
    if start and end and end<start:raise HTTPException(422,'Неверный период')
    return q


def scalar_money(row):
    return {key:format(value,'.2f') if isinstance(value,Decimal) else value for key,value in row.items()}


@router.get('/types')
def types(response:Response,user=Depends(require('tasks.read'))):
    response.headers['Cache-Control']='no-store'
    return {'items':[{'code':'manual','title':'Ручная задача'},*list(CATALOG.values())],'basis':'static_task_catalog_not_all_custom_task_sources'}


@router.get('/tasks-page')
def tasks(response:Response,q:str|None=Query(None,min_length=1,max_length=120),role:str|None=None,
    status:Literal['open','in_progress','waiting','done','cancelled']|None=None,
    limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
    user=Depends(require('tasks.read')),db=Depends(db_session)):
    q=filters(q,role);digest,bookmark,at=context(user,'effort-tasks',{'q':q,'role':role,'status':status},cursor,response)
    query=reads.tasks_query(user)
    if q:query=query.where(contains_text(db,(Task.id,Task.title),q))
    if role:query=query.where(Task.role==role)
    if status:query=query.where(Task.status==status)
    rows=db.execute(window(query,Task,bookmark,at).limit(limit+1)).mappings().all()
    return page(rows,limit,digest,at,lambda rows:reads.present_tasks(db,user,rows))


@router.get('/tasks/{identity}')
def task_detail(response:Response,identity:str=Path(min_length=1,max_length=100),user=Depends(require('tasks.read')),db=Depends(db_session)):
    row=db.execute(reads.tasks_query(user).where(Task.id==identity)).mappings().first()
    if row is None:raise HTTPException(404,'Задача не найдена')
    response.headers['Cache-Control']='no-store'
    return reads.present_tasks(db,user,[row])[0]


@router.get('/baselines-page')
def baselines(response:Response,q:str|None=Query(None,min_length=1,max_length=120),role:str|None=None,
    enabled:Literal['all','true','false']='all',limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
    user=Depends(require('tasks.read')),db=Depends(db_session)):
    q=filters(q,role);digest,bookmark,at=context(user,'effort-baselines',{'q':q,'role':role,'enabled':enabled},cursor,response)
    query=reads.baseline_query(user)
    if q:query=query.where(contains_text(db,(EffortBaseline.type_code,),q))
    if role:query=query.where(EffortBaseline.role==role)
    if enabled!='all':query=query.where(EffortBaseline.enabled.is_(enabled=='true'))
    rows=db.execute(window(query,EffortBaseline,bookmark,at).limit(limit+1)).mappings().all()
    return page(rows,limit,digest,at,lambda rows:[scalar_money(row) for row in rows])


@router.get('/baselines/{identity}')
def baseline_detail(response:Response,identity:str=Path(min_length=1,max_length=100),user=Depends(require('tasks.read')),db=Depends(db_session)):
    row=db.execute(reads.baseline_query(user,True).where(EffortBaseline.id==identity)).mappings().first()
    if row is None:raise HTTPException(404,'База аудита не найдена')
    response.headers['Cache-Control']='no-store'
    item=scalar_money(row)
    item['source_state']='available' if len(item['source_note'])<=2000 else 'source_limit_exceeded'
    if item['source_state']!='available':item['source_note']=None
    return {**item,'basis':BASIS}


@router.get('/measurements-page')
def measurements(response:Response,start:date|None=None,end:date|None=None,status:Literal['active','void','all']='active',
    task_id:str|None=Query(None,min_length=1,max_length=100),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
    user=Depends(require('tasks.read')),db=Depends(db_session)):
    filters(None,None,start,end);digest,bookmark,at=context(user,'effort-measurements',{'start':start.isoformat() if start else None,
        'end':end.isoformat() if end else None,'status':status,'task_id':task_id},cursor,response)
    query=reads.measurements_query(db,user,start,end,status)
    if task_id:query=query.where(TaskEffort.task_id==task_id)
    rows=db.execute(window(query,TaskEffort,bookmark,at).limit(limit+1)).mappings().all()
    return page(rows,limit,digest,at,lambda rows:[reads.present_measurement(row,user) for row in rows])


@router.get('/measurements/{identity}')
def measurement_detail(response:Response,identity:str=Path(min_length=1,max_length=100),user=Depends(require('tasks.read')),db=Depends(db_session)):
    row=db.execute(reads.measurements_query(db,user,status='all',exact=True).where(TaskEffort.id==identity)).mappings().first()
    if row is None:raise HTTPException(404,'Замер не найден')
    response.headers['Cache-Control']='no-store'
    return reads.present_measurement(row,user)


@router.get('/summary')
def summary(response:Response,start:date|None=None,end:date|None=None,user=Depends(require('tasks.read')),db=Depends(db_session)):
    filters(None,None,start,end);response.headers['Cache-Control']='no-store'
    return {**reads.totals(db,user,start,end),'start':start,'end':end,'as_of':utc(now()).isoformat(),
        'consistency':'single_sql_current_rows_not_frozen_snapshot'}


@router.get('/task-comparisons-page')
def comparisons(response:Response,start:date|None=None,end:date|None=None,limit:int=Query(25,ge=1,le=100),
    cursor:str|None=Query(None,max_length=2048),user=Depends(require('tasks.read')),db=Depends(db_session)):
    filters(None,None,start,end);digest,bookmark,at=context(user,'effort-comparisons',{'start':start.isoformat() if start else None,'end':end.isoformat() if end else None},cursor,response)
    query=reads.comparison_query(db,user,start,end).cte('effort_comparison_page')
    selected=select(query).where(query.c.created_at<=at)
    if bookmark:selected=selected.where(or_(query.c.created_at<bookmark.created_at,and_(query.c.created_at==bookmark.created_at,query.c.task_id<bookmark.identity)))
    rows=db.execute(selected.order_by(query.c.created_at.desc(),query.c.task_id.desc()).limit(limit+1)).mappings().all()
    normalized=[]
    for row in rows:
        actual=Decimal(str(row['actual_minutes']));baseline=Decimal(str(row['baseline_minutes'])) if row['comparable'] else None
        normalized.append({'id':row['task_id'],'task_id':row['task_id'],'created_at':row['created_at'],'role':row['role'],'type_code':row['type_code'],
            'current_task_title':row['current_task_title'],'frozen_task_title':row['frozen_title'] if isinstance(row['frozen_title'],str) and len(row['frozen_title'])<=1000 else None,
            'operations':row['operations'],'actual_minutes':format(actual,'.2f'),'comparable':row['comparable'],
            'baseline_minutes':format(baseline,'.2f') if baseline is not None else None,
            'difference_minutes':format(baseline-actual,'.2f') if baseline is not None else None,
            'reason_code':'comparable_complete_task' if row['comparable'] else 'missing_prior_baseline' if row['missing_baseline'] else 'completion_not_confirmed' if not row['complete'] else 'incomplete_or_inconsistent_basis'})
    return page(normalized,limit,digest,at,lambda rows:rows)


@router.get('/comparison-groups-page')
def groups(response:Response,start:date|None=None,end:date|None=None,role:str|None=None,
    type_code:str|None=Query(None,min_length=1,max_length=80),limit:int=Query(25,ge=1,le=100),
    cursor:str|None=Query(None,max_length=2048),user=Depends(require('tasks.read')),db=Depends(db_session)):
    filters(None,role,start,end);digest,bookmark,at=context(user,'effort-comparison-groups',{'start':start.isoformat() if start else None,
        'end':end.isoformat() if end else None,'role':role,'type_code':type_code},cursor,response)
    grouped=reads.groups_query(db,user,start,end).cte('effort_paged_role_type_groups')
    query=select(grouped)
    if role:query=query.where(grouped.c.role==role)
    if type_code:query=query.where(grouped.c.type_code==type_code)
    if bookmark:query=query.where(grouped.c.key>bookmark.identity)
    rows=db.execute(query.order_by(grouped.c.key).limit(limit+1)).mappings().all()
    more=len(rows)>limit;rows=rows[:limit];items=[]
    for row in rows:
        baseline=Decimal(str(row['baseline'] or 0));actual=Decimal(str(row['comparable_actual'] or 0))
        items.append({'role':row['role'],'type_code':row['type_code'],'measured_tasks':row['measured_tasks'],'operations':row['operations'],
            'actual_minutes':format(Decimal(str(row['actual'])),'.2f'),'comparable_tasks':row['comparable_tasks'],
            'comparable_baseline_minutes':format(baseline,'.2f'),
            'difference_minutes':format(baseline-actual,'.2f') if row['comparable_tasks'] else None})
    token=encode(Cursor(at,rows[-1]['key'],at,digest)) if more else None
    return {'items':items,'limit':limit,'next_cursor':token,'has_more':more,'as_of':at.isoformat(),'cursor_signed':False,
        'consistency':'current_aggregate_groups_not_snapshot','scope':'tenant' if reads.manager(user) else 'own_measurements','basis':BASIS}
