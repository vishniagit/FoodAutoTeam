"""Manual price economics evidence and pending internal price review."""
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..price_economics_models import PriceRecommendationEvidence
from ..services import price_economics as service
from .paged_lists import page
from .change_reviews import create, NewChange

router=APIRouter(prefix='/price-economics',tags=['price-economics'])


def evidence(db,user,identity):
    row=db.scalar(select(PriceRecommendationEvidence).where(PriceRecommendationEvidence.id==identity,PriceRecommendationEvidence.tenant_id==user['tenant_id']))
    if row is None:raise HTTPException(404,'Расчёт не найден')
    return row


@router.get('/{sku_id}/{system}/policy')
def policy_get(sku_id:str,system:Literal['wb','ozon'],response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    snapshot=service.source(db,user,sku_id,system)
    response.headers['Cache-Control']='no-store'
    value=snapshot['economics_policy']
    return {**(value or {'version':0,'enabled':False}),'configured':value is not None,'sku_id':sku_id,'system':system}


@router.put('/{sku_id}/{system}/policy')
def policy_put(sku_id:str,system:Literal['wb','ozon'],body:service.PolicyInput,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row=service.set_policy(db,user,sku_id,system,body)
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Политика уже создана; обновите страницу') from None
    response.headers['Cache-Control']='no-store'
    return {**service.policy_data(row),'configured':True,'sku_id':sku_id}


@router.post('/{sku_id}/{system}/preview')
def preview(sku_id:str,system:Literal['wb','ozon'],response:Response,body:service.PreviewInput=service.PreviewInput(),user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.preview(db,user,sku_id,system,target_price=body.target_price)


@router.post('/{sku_id}/{system}/record',status_code=201)
def record(sku_id:str,system:Literal['wb','ozon'],body:service.RecordInput,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row,unchanged=service.record(db,user,sku_id,system,body)
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Расчёт уже сохранён; повторите запрос') from None
    response.headers['Cache-Control']='no-store'
    return {**service.present(db,user,row),'unchanged':unchanged}


@router.get('/{sku_id}/{system}/history')
def history(sku_id:str,system:Literal['wb','ozon'],response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    # Validate current tenant SKU without exposing full source in history.
    service.source(db,user,sku_id,system)
    model=PriceRecommendationEvidence
    query=select(model).where(model.tenant_id==user['tenant_id'],model.sku_id==sku_id,model.system==system)
    return page(db,user,'price-economics-history',query,model,{'sku_id':sku_id,'system':system},limit,cursor,
        lambda rows:[{key:getattr(row,key) for key in ('id','state','business_date','system','policy_version','source_hash','preview_hash','created_at')} for row in rows],response)


@router.get('/evidence/{identity}')
def detail(identity:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return service.present(db,user,evidence(db,user,identity))


class ChangeInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(min_length=3,max_length=200)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:str=Field(min_length=8,max_length=120)
    @field_validator('title','source_note','idempotency_key')
    @classmethod
    def trimmed(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите значение')
        return value


@router.post('/evidence/{identity}/price-change',status_code=201)
def change(identity:str,body:ChangeInput,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    service.allowed(user,'sales.write')
    row=evidence(db,user,identity)
    price=row.result.get('recommended_price')
    if row.state=='blocked' or price is None:raise HTTPException(422,'Заблокированный расчёт не создаёт ценовой предпросмотр')
    response.headers['Cache-Control']='no-store'
    return create('price_change',NewChange(**body.model_dump(),sku_id=row.sku_id,system=row.system,amount=Decimal(price),economics_evidence_id=row.id),user,db)
