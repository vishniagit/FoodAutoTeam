"""Bounded current employee choices; task/domain writes remain authoritative.

No SSO subjects or task workload rows are returned. A pagination bookmark is
not a snapshot: active status/roles are checked afresh on every page and write.
"""
from ..security import effective_roles
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import JSON, and_, case, func, literal, or_, select
from ..models import now
from ..workspace_models import Employee
from ..role_policy_models import RolePolicy
from ..security import ROLES, db_session, permissions, require
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.search import contains_text

router=APIRouter(prefix='/employee-options',tags=['employee-options'])
WORKING_ROLES=tuple(sorted(set(ROLES)-{'viewer'}))
MAX_ROLES=len(WORKING_ROLES)


def task_role(role):
    if role not in ROLES:raise HTTPException(422,'Выберите роль задачи')
    return role


def eligible_roles(db,role):
    # Guard JSON shape before set-returning functions: persisted invalid/scalar
    # input is ineligible, never a role substring match or SQL-function error.
    sqlite=db.get_bind().dialect.name=='sqlite'
    shape=func.json_type(Employee.roles) if sqlite else func.json_typeof(Employee.roles)
    safe=case((shape=='array',Employee.roles),else_=literal([],type_=JSON))
    length=func.json_array_length(safe)
    values=(func.json_each(safe) if sqlite else func.json_array_elements_text(safe)).table_valued('value').alias('employee_role_values')
    custom=select(RolePolicy.code).where(RolePolicy.tenant_id==Employee.tenant_id,RolePolicy.archived.is_(False),RolePolicy.base_role.in_(WORKING_ROLES)).correlate(Employee)
    matching=select(RolePolicy.code).where(RolePolicy.tenant_id==Employee.tenant_id,RolePolicy.archived.is_(False),RolePolicy.base_role==role).correlate(Employee)
    member=select(literal(1)).select_from(values).where(or_(values.c.value==role,values.c.value.in_(matching))).correlate(Employee).exists()
    invalid=select(literal(1)).select_from(values).where(or_(values.c.value.is_(None),and_(values.c.value.not_in(WORKING_ROLES),values.c.value.not_in(custom)))).correlate(Employee).exists()
    unique=select(func.count(func.distinct(values.c.value))).select_from(values).correlate(Employee).scalar_subquery()
    return and_(shape=='array',length>=1,length<=MAX_ROLES,unique==length,~invalid,member)


def projection(user):
    return select(Employee.id,Employee.name,Employee.roles,Employee.active,Employee.version,Employee.created_at,
        (Employee.subject==user['id']).label('is_self')).where(Employee.tenant_id==user['tenant_id'])


def present(row,user,role,role_bases=None):
    role_bases=role_bases or {}
    raw=row.roles
    valid=isinstance(raw,list) and 1<=len(raw)<=MAX_ROLES and all(isinstance(value,str) and (value in WORKING_ROLES or value in role_bases) for value in raw)
    valid=valid and len(set(raw))==len(raw)
    roles=sorted(raw) if valid else []
    self=bool(row.is_self)
    selectable=bool(valid and row.active and role in {role_bases.get(code,code) for code in roles} and ('team.write' in permissions(user) or (self and role in effective_roles(user))))
    return {'id':row.id,'name':row.name,'roles':roles,'active':row.active,'version':row.version,'is_self':self,'selectable':selectable}


@router.get('')
def options(response:Response,role:str=Query(...,min_length=1,max_length=40),q:str|None=Query(None,min_length=1,max_length=120),
            limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
            user=Depends(require('team.read')),db=Depends(db_session)):
    role=task_role(role)
    if q is not None:
        q=q.strip()
        if not q:raise HTTPException(422,'Введите имя для поиска')
    filters={'role':role,'q':q}
    digest=fingerprint('employee-options',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),filters)
    try:bookmark=decode(cursor,digest) if cursor is not None else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now())
    query=projection(user).where(Employee.active.is_(True),eligible_roles(db,role),Employee.created_at<=at)
    if 'team.write' not in permissions(user):
        query=query.where(Employee.subject==user['id'])
        if role not in effective_roles(user):query=query.where(literal(False))
    if q is not None:query=query.where(contains_text(db,(Employee.name,),q))
    if bookmark:query=query.where(or_(Employee.created_at<bookmark.created_at,and_(Employee.created_at==bookmark.created_at,Employee.id<bookmark.identity)))
    rows=db.execute(query.order_by(Employee.created_at.desc(),Employee.id.desc()).limit(limit+1)).all()
    more=len(rows)>limit;rows=rows[:limit];token=None
    if more:
        try:token=encode(Cursor(utc(rows[-1].created_at),rows[-1].id,at,digest))
        except CursorError:raise HTTPException(422,'Не удалось сформировать страницу сотрудников') from None
    response.headers['Cache-Control']='no-store'
    from ..services.role_policies import stored
    role_bases={code:row['base_role'] for code,row in stored(db,user['tenant_id']).items() if not row['archived']}
    return {'items':[present(row,user,role,role_bases) for row in rows],'limit':limit,'next_cursor':token,'has_more':more,'as_of':at.isoformat(),
        'consistency':'created_at_upper_bound_current_employee_roles_not_snapshot','cursor_signed':False,'scope':'eligible_team' if 'team.write' in permissions(user) else 'eligible_self'}


@router.get('/{identity}')
def exact(response:Response,identity:str=Path(min_length=1,max_length=100),role:str=Query(...,min_length=1,max_length=40),
          user=Depends(require('team.read')),db=Depends(db_session)):
    role=task_role(role)
    query=projection(user).where(Employee.id==identity)
    if 'team.write' not in permissions(user):query=query.where(Employee.subject==user['id'])
    row=db.execute(query).first()
    if row is None:raise HTTPException(404,'Сотрудник недоступен')
    response.headers['Cache-Control']='no-store'
    from ..services.role_policies import stored
    role_bases={code:item['base_role'] for code,item in stored(db,user['tenant_id']).items() if not item['archived']}
    return present(row,user,role,role_bases)
