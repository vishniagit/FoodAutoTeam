from ..security import effective_roles
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from ..contract_models import SupplierContract
from ..services.recurring_v2 import today as business_today
from ..workspace_models import Supplier
from ..models import Task, now
from ..security import db_session, require
from ..services.audit import log
from ..services.task_transitions import change_status
from ..services.approval_gates import consume_gate
from ..services.operations import claim, owned, exception_task

router = APIRouter(prefix='/contracts', tags=['supplier-contracts'])


class Terms(BaseModel):
    payment: str = Field(min_length=3, max_length=4000)
    quality: str = Field(min_length=3, max_length=4000)
    liability: str = Field(min_length=3, max_length=4000)
    delivery: str = Field(min_length=3, max_length=4000)

    @field_validator('*')
    @classmethod
    def meaningful(cls, value):
        if len(value.strip()) < 3: raise ValueError('Заполните условие договора')
        return value.strip()


class Deviation(BaseModel):
    clause: Literal['payment', 'quality', 'liability', 'delivery']
    source_quote: str = Field(min_length=3, max_length=2000)
    comment: str = Field(min_length=3, max_length=2000)
    severe: bool = False

    @field_validator('source_quote', 'comment')
    @classmethod
    def meaningful(cls, value):
        if len(value.strip()) < 3: raise ValueError('Добавьте цитату и замечание')
        return value.strip()


class ContractInput(BaseModel):
    supplier_id: str
    reference: str = Field(min_length=3, max_length=200)
    title: str = Field(min_length=3, max_length=200)
    source_text: str = Field(min_length=10, max_length=100000)
    terms: Terms
    deviations: list[Deviation] = Field(default_factory=list, max_length=50)

    @field_validator('reference', 'title', 'source_text')
    @classmethod
    def meaningful(cls, value):
        if len(value.strip()) < 3: raise ValueError('Поле не должно быть пустым')
        return value.strip()

    @model_validator(mode='after')
    def quotations(self):
        if len(self.source_text) < 10: raise ValueError('Добавьте текст договора')
        if any(d.source_quote not in self.source_text for d in self.deviations):
            raise ValueError('Цитата замечания должна присутствовать в исходном тексте')
        return self


class ContractEdit(ContractInput):
    version: int = Field(ge=1)


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def serialize(db, row, user):
    supplier = owned(db, Supplier, row.supplier_id, user['tenant_id'])
    return {**{k:getattr(row,k) for k in ('id','supplier_id','reference','title','terms','source_text','deviations','status','reason','approved_by','signed_reference','signed_on','history','version')}, 'supplier_name':supplier.name,'supplier_status':supplier.status}


def record(db, row, user, action, reason=''):
    row.history = row.history + [{'action':action,'actor':user['id'],'at':now().isoformat(),'version':row.version,'reason':reason}]
    log(db,user,'contract.'+action,{'id':row.id,'supplier_id':row.supplier_id,'status':row.status,'version':row.version})


def close_tasks(db,row):
    for task in db.scalars(select(Task).where(Task.tenant_id==row.tenant_id,Task.source=='contract_review',Task.object_ref==row.id,Task.status.not_in(['done','cancelled'])).with_for_update().execution_options(populate_existing=True)):
        change_status(db,task,task.version,'done',mode='domain_condition',source_kind='contract.review_completed')


@router.get('')
def contracts(user=Depends(require('suppliers.read')),db=Depends(db_session)):
    return [serialize(db,row,user) for row in db.scalars(select(SupplierContract).where(SupplierContract.tenant_id==user['tenant_id']).order_by(SupplierContract.created_at.desc()))]


@router.post('',status_code=201)
def create(body:ContractInput,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    supplier=owned(db,Supplier,body.supplier_id,user['tenant_id'])
    if supplier.status=='blocked': raise HTTPException(422,'Поставщик заблокирован')
    row=SupplierContract(tenant_id=user['tenant_id'],**body.model_dump())
    db.add(row);db.flush();record(db,row,user,'created');db.commit()
    return serialize(db,row,user)


@router.put('/{identity}')
def edit(identity:str,body:ContractEdit,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    row=owned(db,SupplierContract,identity,user['tenant_id'])
    if row.status=='signed': raise HTTPException(422,'Подписанный договор неизменяем')
    if row.supplier_id!=body.supplier_id: raise HTTPException(422,'Поставщика договора нельзя заменить')
    supplier=owned(db,Supplier,body.supplier_id,user['tenant_id'])
    if supplier.status=='blocked': raise HTTPException(422,'Поставщик заблокирован')
    claim(db,row,body.version)
    for key,value in body.model_dump(exclude={'version','supplier_id'}).items(): setattr(row,key,value)
    row.status='draft';row.approved_by=None;row.reason='';close_tasks(db,row)
    record(db,row,user,'edited');db.commit()
    return serialize(db,row,user)


class Decision(BaseModel):
    version: int = Field(ge=1)
    action: Literal['submit','approve','reject','sign']
    reason: str = Field(default='',max_length=2000)
    signed_reference: str = Field(default='',max_length=200)
    signed_on: date | None = None
    activate_supplier: bool = False
    supplier_version: int | None = Field(default=None,ge=1)


@router.post('/{identity}/decision')
def decide(identity:str,body:Decision,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    row=owned(db,SupplierContract,identity,user['tenant_id'])
    supplier=owned(db,Supplier,row.supplier_id,user['tenant_id'])
    if body.action!='submit' and not manager(user): raise HTTPException(403,'Решение принимает руководитель')
    if supplier.status=='blocked': raise HTTPException(422,'Поставщик заблокирован')
    allowed={'submit':{'draft','rejected'},'approve':{'review'},'reject':{'review'},'sign':{'approved'}}
    if row.status not in allowed[body.action]: raise HTTPException(422,'Недопустимый этап договора')
    if body.action=='reject' and len(body.reason.strip())<3: raise HTTPException(422,'Укажите причину отклонения')
    if body.action!='sign' and body.activate_supplier: raise HTTPException(422,'Активация возможна только при фиксации подписания')
    if body.action=='approve': consume_gate(db,user,'contract',row,'approve')
    if body.action=='sign':
        if len(body.signed_reference.strip())<3 or not body.signed_on or body.signed_on>business_today():
            raise HTTPException(422,'Нужны реквизиты и фактическая дата подписания')
        if body.activate_supplier:
            if supplier.status!='contract' or body.supplier_version is None:
                raise HTTPException(422,'Для активации нужны этап договора поставщика и его текущая версия')
            claim(db,supplier,body.supplier_version)
            supplier.status='active'
            log(db,user,'supplier.status_changed',{'id':supplier.id,'status':'active','contract_id':row.id})
    claim(db,row,body.version)
    row.status={'submit':'review','approve':'approved','reject':'rejected','sign':'signed'}[body.action]
    row.reason=body.reason.strip()
    if body.action=='approve': row.approved_by=user['id']
    elif body.action!='sign': row.approved_by=None
    if body.action=='sign': row.signed_reference=body.signed_reference.strip();row.signed_on=body.signed_on
    if body.action=='submit': exception_task(db,row.tenant_id,'contract_review',row.id,'Согласовать договор: '+row.reference,'head')
    else: close_tasks(db,row)
    record(db,row,user,body.action,row.reason);db.commit()
    return serialize(db,row,user)
