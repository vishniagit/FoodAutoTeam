"""Paged current employee directory and SQL workload counts; no schema changes."""
from fastapi import APIRouter
from sqlalchemy import and_, func, select
from ..models import Task
from ..workspace_models import Employee
from ..security import permissions
from ..services.task_visibility import task_predicates
from .employee_options import MAX_ROLES, WORKING_ROLES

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
