"""Explicit procurement settings; imported evidence is offered without applying it."""
from datetime import date
from decimal import Decimal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,Field,StrictInt,ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import require,db_session,permissions
from ..workspace_models import Supplier
from ..models import SKU
from ..supplier_sku_models import SKUProcurementParameter as Parameter
from ..services.sku_procurement_parameters import FIELDS, present, products, store
from ..services.procurement_conditions import lock_writes
from ..services.marketplace_reports import today
from ..services.audit import log

router=APIRouter(prefix='/v2/supply/parameters',tags=['suppliers'])


class ParameterInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    sku_id:str=Field(min_length=1,max_length=100)
    version:StrictInt=Field(ge=0)
    supplier_id:str|None=Field(default=None,max_length=100)
    unit_price:Decimal|None=Field(default=None,gt=0,le=Decimal('999999999999'),max_digits=18,decimal_places=6)
    production_days:StrictInt|None=Field(default=None,ge=0,le=365)
    delivery_days:StrictInt|None=Field(default=None,ge=0,le=365)
    moq:StrictInt|None=Field(default=None,ge=1,le=10000000)
    pack_units:StrictInt|None=Field(default=None,ge=1,le=10000000)
    shelf_life_days:StrictInt|None=Field(default=None,ge=1,le=3650)
    safety_days:StrictInt|None=Field(default=None,ge=0,le=365)
    source_ref:str=Field(min_length=3,max_length=1000)
    effective_on:date


class BatchInput(BaseModel):
    items:list[ParameterInput]=Field(min_length=1,max_length=1000)


@router.get('')
def listing(response:Response,user=Depends(require('procurement.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    tenant=user['tenant_id']
    skus=list(db.scalars(products(db,user).order_by(SKU.name).limit(1001)))
    if len(skus)>1000:raise HTTPException(422,'Разделите каталог на группы до 1000 товаров')
    rows={r.sku_id:r for r in db.scalars(select(Parameter).where(Parameter.tenant_id==tenant,Parameter.sku_id.in_([s.id for s in skus])))}
    suppliers=[{'id':s.id,'name':s.name,'version':s.version} for s in db.scalars(select(Supplier).where(Supplier.tenant_id==tenant,Supplier.status!='blocked').order_by(Supplier.name))]
    return {'items':[{'sku_id':s.id,'code':s.code,'name':s.name,'version':rows[s.id].version if s.id in rows else 0,
                      **(present(rows[s.id]) if s.id in rows else {k:None for k in FIELDS})} for s in skus],
            'suppliers':suppliers,'today':str(today()),'can_write':'suppliers.write' in permissions(user)}


@router.post('/batch')
def save(body:BatchInput,response:Response,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    tenant=user['tenant_id'];ids=[r.sku_id for r in body.items]
    if len(ids)!=len(set(ids)):raise HTTPException(422,'Товар повторяется в пакете')
    try:
        lock_writes(db)
        skus=set(db.scalars(products(db,user).with_only_columns(SKU.id).where(SKU.id.in_(ids)).order_by(SKU.id).with_for_update()))
        if set(ids)!=skus:raise HTTPException(404,'Товар недоступен')
        suppliers=set(db.scalars(select(Supplier.id).where(Supplier.tenant_id==tenant,Supplier.status!='blocked',Supplier.id.in_([r.supplier_id for r in body.items if r.supplier_id])).order_by(Supplier.id).with_for_update(read=True)))
        result=[]
        for item in body.items:
            if item.supplier_id and item.supplier_id not in suppliers:raise HTTPException(404,'Поставщик недоступен')
            if item.effective_on>today():raise HTTPException(422,'Параметры действуют с будущей даты; сохраните после подтверждения')
            if len(item.source_ref.strip())<3:raise HTTPException(422,'Укажите источник параметров минимум из трёх символов')
            row=db.scalar(select(Parameter).where(Parameter.tenant_id==tenant,Parameter.sku_id==item.sku_id).with_for_update())
            values={k:getattr(item,k) for k in FIELDS};values['source_ref']=item.source_ref.strip()
            result.append(store(db,user,item.sku_id,row,item.version,values))
        log(db,user,'procurement.parameters_changed',{'items':result})
        db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Параметры уже изменены; обновите таблицу') from None
    except Exception:
        db.rollback();raise
    response.headers['Cache-Control']='no-store'
    return {'items':result}


@router.get('/suggestions')
def suggestions(response:Response,user=Depends(require('procurement.read')),db=Depends(db_session)):
    from ..services.procurement_evidence import suggestions as read
    response.headers['Cache-Control']='no-store'
    return read(db,user)


@router.get('/stock-check')
def stock_check(response:Response,user=Depends(require('procurement.read')),db=Depends(db_session)):
    from ..services.procurement_evidence import stock_check as read
    response.headers['Cache-Control']='no-store'
    return read(db,user)
