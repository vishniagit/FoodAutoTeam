"""Paged current employee directory and SQL workload counts; no schema changes."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import and_, case, func, or_, select
from ..models import Task, now
from ..workspace_models import Employee
from ..security import ROLES, db_session, permissions, require
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.search import contains_text
from ..services.task_visibility import task_predicates
from .employee_options import MAX_ROLES, WORKING_ROLES, eligible_roles, task_role

router=APIRouter(prefix='/employees-page',tags=['employees-page'])


def projection(user):
    columns=[Employee.id,Employee.name,Employee.roles,Employee.active,Employee.version,Employee.created_at,
        (Employee.subject==user['id']).label('is_self'),and_(Employee.subject.is_not(None),Employee.subject!='').label('linked')]
    if 'team.write' in permissions(user):columns.append(Employee.subject)
    return select(*columns).where(Employee.tenant_id==user['tenant_id'])


def present(rows,db,user):
    identities=[row.id for row in rows]
    loads=dict(db.execute(select(Task.assignee_id,func.count(Task.id)).where(*task_predicates(user),
        Task.assignee_id.in_(identities),Task.status.not_in(('done','cancelled'))).group_by(Task.assignee_id)).all()) if identities else {}
    from ..services.role_policies import stored
    policies=stored(db,user['tenant_id'])
    values=[]
    for row in rows:
        raw=row.roles
        valid=isinstance(raw,list) and 1<=len(raw)<=MAX_ROLES and all(isinstance(role,str) and (role in WORKING_ROLES or role in policies and not policies[role]['archived']) for role in raw)
        valid=valid and len(set(raw))==len(raw)
        item={'id':row.id,'name':row.name,'roles':sorted(raw) if valid else [],'active':row.active,'version':row.version,
            'is_self':bool(row.is_self),'linked':bool(row.linked),'open_tasks':loads.get(row.id,0)}
        if 'team.write' in permissions(user):item['subject']=row.subject
        values.append(item)
    return values


@router.get('')
def employees(response:Response,q:str|None=Query(None,min_length=1,max_length=120),role:str|None=Query(None,min_length=1,max_length=40),
              active:Literal['all','true','false']='all',limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
              user=Depends(require('team.read')),db=Depends(db_session)):
    if role is not None:task_role(role)
    if q is not None:
        q=q.strip()
        if not q:raise HTTPException(422,'Введите имя для поиска')
    digest=fingerprint('employees-page',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),{'q':q,'role':role,'active':active})
    try:bookmark=decode(cursor,digest) if cursor is not None else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now());query=projection(user).where(Employee.created_at<=at)
    if q is not None:query=query.where(contains_text(db,(Employee.name,),q))
    if role is not None:query=query.where(eligible_roles(db,role))
    if active!='all':query=query.where(Employee.active.is_(active=='true'))
    if bookmark:query=query.where(or_(Employee.created_at<bookmark.created_at,and_(Employee.created_at==bookmark.created_at,Employee.id<bookmark.identity)))
    rows=db.execute(query.order_by(Employee.created_at.desc(),Employee.id.desc()).limit(limit+1)).all()
    more=len(rows)>limit;rows=rows[:limit];token=None
    if more:
        try:token=encode(Cursor(utc(rows[-1].created_at),rows[-1].id,at,digest))
        except CursorError:raise HTTPException(422,'Не удалось сформировать страницу сотрудников') from None
    response.headers['Cache-Control']='no-store'
    return {'items':present(rows,db,user),'limit':limit,'next_cursor':token,'has_more':more,'as_of':at.isoformat(),
        'consistency':'created_at_upper_bound_current_profiles_and_visible_task_counts_not_snapshot','cursor_signed':False,
        'workload_basis':'current_visible_open_tasks_for_returned_employees'}


@router.get('/report')
def report(response:Response,user=Depends(require('team.read')),db=Depends(db_session)):
    # Global tenant figures are deliberately independent of directory filters.
    valid=or_(*(eligible_roles(db,role) for role in WORKING_ROLES))
    columns=[func.count(Employee.id).label('total'),func.sum(case((Employee.active.is_(True),1),else_=0)).label('active'),
        func.sum(case((Employee.active.is_(False),1),else_=0)).label('inactive'),
        func.sum(case((and_(Employee.active.is_(True),or_(Employee.subject.is_(None),Employee.subject=='')),1),else_=0)).label('unlinked_active'),
        func.sum(case((~valid,1),else_=0)).label('invalid_role_profiles')]
    columns.extend(func.sum(case((eligible_roles(db,role),1),else_=0)).label('role_'+role) for role in WORKING_ROLES)
    row=db.execute(select(*columns).where(Employee.tenant_id==user['tenant_id'])).one()
    loads=dict(db.execute(select(Task.role,func.count(Task.id)).where(*task_predicates(user),Task.status.not_in(('done','cancelled'))).group_by(Task.role)).all())
    response.headers['Cache-Control']='no-store'
    return {**{key:int(getattr(row,key) or 0) for key in ('total','active','inactive','unlinked_active','invalid_role_profiles')},
        'open_tasks_visible':sum(loads.values()),'roles':[{'role':role,'name':ROLES[role],'employee_count':int(getattr(row,'role_'+role) or 0),'open_tasks_visible':loads.get(role,0)} for role in WORKING_ROLES],
        'scope':'tenant_all_employee_profiles','as_of':utc(now()).isoformat(),'source_basis':'current_employee_profiles_and_visible_open_tasks',
        'filters_applied':False,'consistency':'current_sql_aggregates_not_repeatable_read_snapshot'}


@router.get('/{identity}')
def exact(response:Response,identity:str=Path(min_length=1,max_length=100),user=Depends(require('team.read')),db=Depends(db_session)):
    row=db.execute(projection(user).where(Employee.id==identity)).first()
    if row is None:raise HTTPException(404,'Сотрудник не найден')
    response.headers['Cache-Control']='no-store'
    return present([row],db,user)[0]
