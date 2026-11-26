from sqlalchemy import inspect
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only
from ..services import product_policy_defaults
from ..services.access_scope_guard import context_for_actor,sku_predicates
from ..models import Approval, Notification, SKU, now
from ..security import db_session, permissions, require
from ..services.audit import log
from ..services.catalog_code_reservation import guard_codes,writer_lease

router=APIRouter(prefix='/catalog',tags=['catalog'])

def product_dict(sku,user):
    result={k:getattr(sku,k) for k in ('id','code','name','category','brand','ean','stock','channels','status','version')}
    # Callers may hold a column-limited SKU (load_only); switch-off details are optional there.
    unloaded=inspect(sku).unloaded
    result.update({k:None if k in unloaded else getattr(sku,k) for k in ('status_reason','status_note','resume_on')})
    result['price']=str(sku.price)
    if 'finance.read' in permissions(user) or 'catalog.write' in permissions(user):
        result['cost']=str(sku.cost)
    return result

class ProductFields(BaseModel):
    code: str = Field(min_length=2,max_length=64,pattern=r'^[\w.-]+$')
    name: str = Field(min_length=3,max_length=200)
    category: str = Field(min_length=2,max_length=100)
    brand: str = Field(default='',max_length=120)
    ean: str | None = None
    price: Decimal = Field(gt=0,max_digits=18,decimal_places=2)
    cost: Decimal = Field(ge=0,max_digits=18,decimal_places=2)
    channels: list[Literal['WB','Ozon','Яндекс Маркет']] = Field(default_factory=list,max_length=3)

    @field_validator('code','name','category','brand')
    @classmethod
    def clean(cls,value,info):
        value=value.strip()
        minimum={'code':2,'name':3,'category':2,'brand':0}[info.field_name]
        if len(value)<minimum:
            raise ValueError('Поле не может быть пустым')
        return value.upper() if info.field_name=='code' else value

    @field_validator('ean')
    @classmethod
    def validate_ean(cls,value):
        if not value:return None
        if len(value)!=13 or not value.isascii() or not value.isdigit():
            raise ValueError('EAN-13 должен содержать 13 цифр')
        checksum=sum(int(d)*(1 if i%2==0 else 3) for i,d in enumerate(value[:12]))
        if (-checksum)%10 != int(value[-1]):
            raise ValueError('Неверная контрольная цифра EAN-13')
        return value

    @field_validator('channels')
    @classmethod
    def unique_channels(cls,value):
        if len(set(value))!=len(value):raise ValueError('Площадки не должны повторяться')
        return value

class ProductInput(ProductFields):
    stock: int = Field(default=0,ge=0,le=10000000)

class ProductUpdate(ProductFields):
    version: int = Field(ge=1)

def commit_product(db):
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Такой артикул или EAN уже существует в вашей организации')

def invalidate_approvals(db,sku,user):
    records=db.scalars(select(Approval).where(Approval.tenant_id==sku.tenant_id,Approval.object_type=='sku',Approval.object_id==sku.id,Approval.status.in_(['pending','approved'])))
    for approval in records:
        approval.status='superseded'
        approval.version+=1
        for n in db.scalars(select(Notification).where(Notification.tenant_id==sku.tenant_id,Notification.kind=='approval.waiting',Notification.object_ref.like(approval.id+':%'),Notification.resolved_at.is_(None))):
            n.resolved_at=now()
        log(db,user,'approval.superseded',{'id':approval.id,'sku':sku.code,'object_version':sku.version})

def catalog_read_query(db,user):
    columns=[getattr(SKU,name) for name in ('id','tenant_id','created_at','code','name','category','brand','ean','stock','channels','status','version','price')]
    if 'finance.read' in permissions(user) or 'catalog.write' in permissions(user):columns.append(SKU.cost)
    return select(SKU).options(load_only(*columns,raiseload=True)).where(*sku_predicates(db,context_for_actor(user)))

@router.get('')
def catalog(user=Depends(require('catalog.read')),db=Depends(db_session)):
    return [product_dict(s,user) for s in db.scalars(catalog_read_query(db,user).order_by(SKU.created_at))]

@router.post('',status_code=201)
def create(body:ProductInput,user=Depends(require('catalog.write')),db=Depends(db_session)):
    guard_codes(db,user['tenant_id'],[body.code])
    sku=product_policy_defaults.initialize(db, SKU(tenant_id=user['tenant_id'],**body.model_dump()))
    db.add(sku)
    try:db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Такой артикул или EAN уже существует в вашей организации')
    log(db,user,'catalog.created',{'id':sku.id,'code':sku.code})
    commit_product(db)
    return product_dict(sku,user)

@router.put('/{sku_id}')
def update_product(sku_id:str,body:ProductUpdate,user=Depends(require('catalog.write')),db=Depends(db_session)):
    writer_lease(db)
    previous_code=db.scalar(select(SKU.code).where(SKU.id==sku_id,SKU.tenant_id==user['tenant_id']))
    if previous_code is None:raise HTTPException(404)
    guard_codes(db,user['tenant_id'],[previous_code,body.code],existing_sku_id=sku_id)
    sku=db.scalar(select(SKU).where(SKU.id==sku_id,SKU.tenant_id==user['tenant_id']).with_for_update())
    if not sku:raise HTTPException(404)
    if sku.code!=previous_code:raise HTTPException(409,'Артикул изменился во время проверки резерва')
    if sku.version!=body.version:raise HTTPException(409,'Карточка изменилась. Обновите данные перед сохранением')
    changes={}
    for key,value in body.model_dump(exclude={'version'}).items():
        before=getattr(sku,key)
        if before!=value:
            changes[key]={'before':str(before) if isinstance(before,Decimal) else before,'after':str(value) if isinstance(value,Decimal) else value}
    if changes:
        claimed=db.execute(update(SKU).where(SKU.id==sku.id,SKU.version==body.version).values(version=SKU.version+1),execution_options={'synchronize_session':False})
        if not claimed.rowcount:raise HTTPException(409,'Карточка уже изменена другим участником')
        db.refresh(sku)
        for key in changes:setattr(sku,key,getattr(body,key))
        if 'code' in changes:
            from ..catalog_matrix_models import SKUCodeAlias
            from ..services.catalog_codes import lookup_key, remember
            alias = db.get(SKUCodeAlias, (sku.tenant_id, sku.code))
            if alias is not None:
                db.delete(alias)
            before = changes['code']['before']
            if lookup_key(before) != sku.code:
                remember(db, user, sku, before, 'legacy_catalog')
        if sku.status=='active':sku.status='draft'
        invalidate_approvals(db,sku,user)
        log(db,user,'catalog.updated',{'id':sku.id,'code':sku.code,'changes':changes,'source':'legacy_catalog'})
    commit_product(db)
    return product_dict(sku,user)

class Archive(BaseModel):
    version:int=Field(ge=1)

@router.post('/{sku_id}/archive')
def archive(sku_id:str,body:Archive,user=Depends(require('catalog.write')),db=Depends(db_session)):
    sku=db.scalar(select(SKU).where(SKU.id==sku_id,SKU.tenant_id==user['tenant_id']).with_for_update())
    if not sku:raise HTTPException(404)
    if sku.version!=body.version:raise HTTPException(409,'Карточка изменилась')
    if sku.status!='archived':
        claimed=db.execute(update(SKU).where(SKU.id==sku.id,SKU.version==body.version).values(version=SKU.version+1),execution_options={'synchronize_session':False})
        if not claimed.rowcount:raise HTTPException(409,'Карточка уже изменилась')
        db.refresh(sku)
        sku.status='archived'
        invalidate_approvals(db,sku,user)
        from ..services.fill_v2 import settle_tasks
        cancelled,stopped=settle_tasks(db,user,sku)
        log(db,user,'catalog.archived',{'id':sku.id,'code':sku.code,'tasks_cancelled':cancelled,'schedules_stopped':stopped})
    db.commit()
    return product_dict(sku,user)

@router.post('/{sku_id}/restore')
def restore(sku_id:str,body:Archive,user=Depends(require('catalog.write')),db=Depends(db_session)):
    sku=db.scalar(select(SKU).where(SKU.id==sku_id,SKU.tenant_id==user['tenant_id']).with_for_update())
    if not sku:raise HTTPException(404)
    if sku.version!=body.version:raise HTTPException(409,'Карточка изменилась')
    if sku.status!='archived':raise HTTPException(422,'Товар уже находится в работе')
    claimed=db.execute(update(SKU).where(SKU.id==sku.id,SKU.version==body.version).values(version=SKU.version+1,status='draft'),execution_options={'synchronize_session':False})
    if not claimed.rowcount:raise HTTPException(409,'Карточка уже изменилась')
    db.refresh(sku)
    log(db,user,'catalog.restored',{'id':sku.id,'code':sku.code})
    db.commit()
    return product_dict(sku,user)
