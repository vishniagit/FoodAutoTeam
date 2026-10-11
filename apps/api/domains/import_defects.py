"""Explicit XLSX defect registration and operator decisions; no automatic import."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..defect_models import DataDefect, DataDefectDecision
from ..models import now
from ..security import db_session, permissions, require, ROLES
from ..workspace_models import Employee
from ..services import import_defects as service
from ..services.operations import owned
from .sku_matrix import Preview
from .paged_lists import page

router=APIRouter(prefix='/import-defects',tags=['import-defects'])


class RecordPreview(Preview):
    source_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    catalog_hash: str=Field(pattern=r'^[a-f0-9]{64}$')
    owner_role: str=Field(default='product_manager',max_length=40)
    assignee_id: str | None=Field(default=None,min_length=1,max_length=100)


class Decision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: StrictInt=Field(ge=1)
    status: Literal['resolved','dismissed']
    reason: str=Field(min_length=3,max_length=1000)

    @field_validator('reason')
    @classmethod
    def meaningful(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите содержательное основание')
        return value


class Assignment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: StrictInt=Field(ge=1)
    owner_role: str=Field(min_length=1,max_length=40)
    assignee_id: str | None=Field(default=None,min_length=1,max_length=100)
    reason: str=Field(min_length=3,max_length=1000)

    @field_validator('reason')
    @classmethod
    def meaningful(cls,value):return Decision.meaningful(value)


@router.get('/options')
def options(response:Response,user=Depends(require('quality.read')),db=Depends(db_session)):
    team='team.write' in permissions(user)
    query=select(Employee).where(Employee.tenant_id==user['tenant_id'],Employee.active.is_(True))
    if not team:query=query.where(Employee.subject==user['id'])
    employees=db.scalars(query.order_by(Employee.id).limit(101)).all()
    response.headers['Cache-Control']='no-store'
    return {'kinds':[{'code':code,'title':title} for code,title in service.KINDS.items()],
        'roles':[{'code':role,'name':name} for role,name in ROLES.items() if role!='viewer'],
        'employees':[{'id':row.id,'name':row.name,'roles':row.roles} for row in employees[:100]],
        'employees_limit':100,'employees_has_more':len(employees)>100,'can_assign_other':team}


@router.get('/report')
def report(response:Response,user=Depends(require('quality.read')),db=Depends(db_session)):
    def grouped(column,label,allowed):
        return [{label:key,'count':count} for key,count in db.execute(select(column,func.count(DataDefect.id))
            .where(DataDefect.tenant_id==user['tenant_id'],column.in_(allowed)).group_by(column).order_by(column))]
    response.headers['Cache-Control']='no-store'
    return {'states':grouped(DataDefect.status,'status',['open','resolved','dismissed']),'types':grouped(DataDefect.kind,'kind',list(service.KINDS)),
        'owners':grouped(DataDefect.owner_role,'owner_role',list(ROLES)),
        'total':db.scalar(select(func.count(DataDefect.id)).where(DataDefect.tenant_id==user['tenant_id'])),
        'scope':'tenant_all_records','as_of':now(),'source_basis':'explicit_current_xlsx_preview_registration'}


@router.get('')
def list_defects(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str | None=Query(None,max_length=2048),
    status:Literal['open','resolved','dismissed'] | None=None,kind:str | None=Query(None,max_length=40),
    owner_role:str | None=Query(None,max_length=40),user=Depends(require('quality.read')),db=Depends(db_session)):
    if kind is not None and kind not in service.KINDS:raise HTTPException(422,'Неизвестный тип дефекта')
    if owner_role is not None and owner_role not in ROLES:raise HTTPException(422,'Неизвестная роль')
    query=select(DataDefect).where(DataDefect.tenant_id==user['tenant_id'])
    for column,value in ((DataDefect.status,status),(DataDefect.kind,kind),(DataDefect.owner_role,owner_role)):
        if value is not None:query=query.where(column==value)
    return page(db,user,'import-defects',query,DataDefect,{'status':status,'kind':kind,'owner_role':owner_role},
        limit,cursor,lambda records:service.present_many(db,user,records),response)


@router.post('/record-preview')
def record(body:RecordPreview,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    try:
        result=service.record_preview(db,user,body)
        db.commit();return result
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Регистрация выполняется параллельно; повторите запрос') from None


@router.get('/{identity}/decisions')
def history(identity:str,response:Response,limit:int=Query(50,ge=1,le=100),user=Depends(require('quality.read')),db=Depends(db_session)):
    owned(db,DataDefect,identity,user['tenant_id'])
    rows=db.scalars(select(DataDefectDecision).where(DataDefectDecision.tenant_id==user['tenant_id'],
        DataDefectDecision.defect_id==identity).order_by(DataDefectDecision.version.desc()).limit(limit)).all()
    response.headers['Cache-Control']='no-store'
    return {'items':[{key:getattr(row,key) for key in ('id','version','action','from_status','to_status','owner_role','assignee_id','reason','actor','created_at')} for row in rows],
        'limit':limit}


@router.patch('/{identity}/decision')
def decide(identity:str,body:Decision,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    row=service.decide(db,user,identity,body);db.commit();db.refresh(row)
    return service.present_many(db,user,[row])[0]


@router.patch('/{identity}/assignment')
def assign(identity:str,body:Assignment,response:Response,user=Depends(require('catalog.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    row=service.assign(db,user,identity,body);db.commit();db.refresh(row)
    return service.present_many(db,user,[row])[0]
