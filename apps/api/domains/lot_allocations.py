"""Manual immutable expense allocation, separate from lot-cost accounting."""
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator
from decimal import Decimal
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only

from ..allocation_models import LotChargeAllocation
from ..models import now, SKU
from ..workspace_models import Receipt, PurchaseOrder, Supplier
from ..security import db_session, require
from ..services import lot_allocations as service
from ..services.operations import owned
from .paged_lists import page, clean_search
from zoneinfo import ZoneInfo

router=APIRouter(prefix='/lot-allocations',tags=['lot-allocations'])


class ReceiptSelection(BaseModel):
    model_config=ConfigDict(extra='forbid')
    receipt_id: str=Field(min_length=1,max_length=100)
    receipt_version: StrictInt=Field(ge=1,le=2147483647)
    order_version: StrictInt=Field(ge=1,le=2147483647)
    weight_kg: Decimal | None=Field(default=None,gt=0,max_digits=18,decimal_places=6)
    weight_source_ref: str | None=Field(default=None,min_length=3,max_length=500)

    @field_validator('weight_source_ref')
    @classmethod
    def meaningful_source(cls,value):
        if value is None:return None
        value=value.strip()
        if len(value)<3:raise ValueError('Нужен источник объявленной массы')
        return value

    @model_validator(mode='after')
    def paired_weight(self):
        if (self.weight_kg is None)!=(self.weight_source_ref is None):raise ValueError('Масса и её источник задаются вместе')
        return self


class Charge(BaseModel):
    model_config=ConfigDict(extra='forbid')
    charge_id: str=Field(pattern=r'^[A-Za-z0-9_.:-]{1,80}$')
    kind: Literal['freight','duty','tax','certification']
    method: Literal['quantity','purchase_value','manual_weight']
    amount: Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    source_ref: str=Field(min_length=3,max_length=500)

    @field_validator('source_ref')
    @classmethod
    def meaningful_source(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Нужен документ или источник расхода')
        return value


class Preview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    receipts: list[ReceiptSelection]=Field(min_length=2,max_length=50)
    charges: list[Charge]=Field(min_length=1,max_length=50)
    effective_on: date
    currency: Literal['RUB']='RUB'
    base_cost_source: str=Field(min_length=3,max_length=500)
    note: str=Field(default='',max_length=2000)

    @field_validator('base_cost_source')
    @classmethod
    def meaningful_source(cls,value):return Charge.meaningful_source(value)

    @field_validator('effective_on')
    @classmethod
    def past_date(cls,value):
        if value>now().astimezone(ZoneInfo('Europe/Moscow')).date():raise ValueError('Фактические расходы не датируются будущим числом')
        return value

    @model_validator(mode='after')
    def unique_sources(self):
        if len({row.receipt_id for row in self.receipts})!=len(self.receipts):raise ValueError('Партия выбирается один раз')
        if len({row.charge_id for row in self.charges})!=len(self.charges):raise ValueError('ID каждого расхода уникален')
        if any(row.method=='manual_weight' for row in self.charges) and any(row.weight_kg is None for row in self.receipts):
            raise ValueError('Для распределения по массе нужны объявленные массы всех партий')
        return self


class Persist(Preview):
    preview_hash: str=Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key: str=Field(min_length=3,max_length=100)


@router.post('/preview')
def preview(body:Preview,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return {**service.preview(db,user,body),'dry_run':True}


@router.post('')
def persist(body:Persist,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    try:
        row,unchanged=service.persist(db,user,body);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Сохранение выполняется параллельно; повторите запрос') from None
    return {**service.present(db,user,row),'unchanged':unchanged}


@router.get('')
def allocations(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str | None=Query(None,max_length=2048),
    user=Depends(require('finance.read')),db=Depends(db_session)):
    query=select(LotChargeAllocation).options(load_only(LotChargeAllocation.id,LotChargeAllocation.actor,
        LotChargeAllocation.created_at,LotChargeAllocation.effective_on,LotChargeAllocation.currency,
        LotChargeAllocation.receipt_count,LotChargeAllocation.charge_count,LotChargeAllocation.total_purchase_cost,
        LotChargeAllocation.total_additional_cost,LotChargeAllocation.total_cost,LotChargeAllocation.preview_hash,raiseload=True))
    query=query.where(LotChargeAllocation.tenant_id==user['tenant_id'])
    def present(records):
        return [{**{key:getattr(row,key) for key in ('id','actor','created_at','effective_on','currency','receipt_count','charge_count','preview_hash')},
            'totals':{'purchase_cost':str(row.total_purchase_cost),'additional_cost':str(row.total_additional_cost),'total_cost':str(row.total_cost)},
            'posting_policy':service.POLICY} for row in records]
    return page(db,user,'lot-allocations',query,LotChargeAllocation,{},limit,cursor,present,response)


@router.get('/options')
def options(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str | None=Query(None,max_length=2048),
    q:str | None=Query(None,min_length=1,max_length=120),user=Depends(require('finance.read')),db=Depends(db_session)):
    q=clean_search(q)
    query=select(Receipt).join(PurchaseOrder,Receipt.order_id==PurchaseOrder.id).join(SKU,PurchaseOrder.sku_id==SKU.id).join(Supplier,PurchaseOrder.supplier_id==Supplier.id)
    query=query.options(load_only(Receipt.id,Receipt.version,Receipt.order_id,Receipt.created_at,Receipt.lot,Receipt.received,Receipt.defective,raiseload=True)).where(
        Receipt.tenant_id==user['tenant_id'],PurchaseOrder.tenant_id==user['tenant_id'],SKU.tenant_id==user['tenant_id'],Supplier.tenant_id==user['tenant_id'])
    if q is not None:query=query.where(or_(Receipt.lot.contains(q,autoescape=True),SKU.code.contains(q,autoescape=True),SKU.name.contains(q,autoescape=True)))
    def present(records):
        orders={row.id:row for row in db.scalars(select(PurchaseOrder).options(load_only(PurchaseOrder.id,PurchaseOrder.version,PurchaseOrder.sku_id,PurchaseOrder.unit_cost,raiseload=True)).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.id.in_({row.order_id for row in records})))}
        skus={row.id:row for row in db.scalars(select(SKU).options(load_only(SKU.id,SKU.code,SKU.name,raiseload=True)).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_({row.sku_id for row in orders.values()})))}
        return [{'receipt_id':row.id,'receipt_version':row.version,'order_version':orders[row.order_id].version,
            'sku_code':skus[orders[row.order_id].sku_id].code,'sku_name':skus[orders[row.order_id].sku_id].name,
            'lot':row.lot,'received':row.received,'defective':row.defective,'unit_purchase_cost':str(orders[row.order_id].unit_cost)} for row in records if row.order_id in orders and orders[row.order_id].sku_id in skus]
    return page(db,user,'lot-allocation-options',query,Receipt,{'q':q},limit,cursor,present,response)


@router.get('/{identity}')
def detail(identity:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    row=owned(db,LotChargeAllocation,identity,user['tenant_id'])
    response.headers['Cache-Control']='no-store'
    return service.present(db,user,row)
