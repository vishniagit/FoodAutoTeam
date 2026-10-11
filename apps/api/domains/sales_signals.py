"""Explicit opt-in local per-SKU signals, no external actions."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import SKU
from ..signal_models import SalesSignalPolicy, SalesSignalEvaluation
from ..security import db_session, permissions, require
from ..services import sales_signals as service
from ..services.audit import log
from ..services.operations import claim
from .paged_lists import page

router=APIRouter(prefix='/sales-signals',tags=['sales-signals'])


class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: StrictInt=Field(ge=0,le=2147483647)
    enabled: StrictBool=False
    min_clicks_per_day: StrictInt=Field(default=30,ge=1,le=1000000000)
    max_observation_age_days: StrictInt=Field(default=3,ge=1,le=30)
    min_sales_observed_days: StrictInt=Field(default=14,ge=1,le=14)
    overstock_days: StrictInt | None=Field(default=None,ge=1,le=3650)
    source_note: str=Field(min_length=3,max_length=500)

    @field_validator('source_note')
    @classmethod
    def source(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите основание настройки')
        return value


class RecordInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    policy_version: StrictInt=Field(ge=1,le=2147483647)
    preview_hash: str=Field(pattern=r'^[a-f0-9]{64}$')


def sku_exists(db,user,sku):
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku)):raise HTTPException(404,'Товар не найден в вашей организации')


@router.get('/{sku_id}/policy')
def policy(sku_id:str,response:Response,user=Depends(require('sales.read')),db=Depends(db_session)):
    sku_exists(db,user,sku_id);response.headers['Cache-Control']='no-store'
    return {'sku_id':sku_id,**service.policy_data(db.scalar(service.policy_query(user['tenant_id'],sku_id)))}


@router.put('/{sku_id}/policy')
def policy_save(sku_id:str,body:PolicyInput,user=Depends(require('sales.write')),db=Depends(db_session)):
    row=db.scalar(service.policy_query(user['tenant_id'],sku_id).with_for_update().execution_options(populate_existing=True))
    sku=db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update())
    if not sku:raise HTTPException(404,'Товар не найден в вашей организации')
    if (body.enabled or (row and row.enabled)) and 'automation.write' not in permissions(user):raise HTTPException(403,'Включённые внутренние сигналы настраивает руководитель/администратор')
    if row:
        claim(db,row,body.version)
        for key,value in body.model_dump(exclude={'version'}).items():setattr(row,key,value)
    else:
        if body.version!=0:raise HTTPException(409,'Настройка ещё не создана; нужна версия 0')
        row=SalesSignalPolicy(tenant_id=user['tenant_id'],sku_id=sku_id,**body.model_dump(exclude={'version'}));db.add(row)
    try:
        db.flush();log(db,user,'sales_signal.policy_updated',{'sku_id':sku_id,**body.model_dump()});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Настройка изменена параллельно') from None
    return {'sku_id':sku_id,**service.policy_data(row)}


@router.post('/{sku_id}/preview')
def preview(sku_id:str,response:Response,user=Depends(require('sales.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return {**service.redact(service.evaluate(db,user,sku_id),user),'dry_run':True}


@router.post('/{sku_id}/record')
def record(sku_id:str,body:RecordInput,response:Response,user=Depends(require('automation.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    try:
        result=service.record(db,user,sku_id,expected_version=body.policy_version,expected_hash=body.preview_hash);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Сигнал записывается параллельно; повторите текущий предпросмотр') from None
    return result


@router.get('/{sku_id}/history')
def history(sku_id:str,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str | None=Query(None,max_length=2048),user=Depends(require('sales.read')),db=Depends(db_session)):
    sku_exists(db,user,sku_id)
    query=select(SalesSignalEvaluation).where(SalesSignalEvaluation.tenant_id==user['tenant_id'],SalesSignalEvaluation.sku_id==sku_id)
    return page(db,user,'sales-signal-history',query,SalesSignalEvaluation,{'sku_id':sku_id},limit,cursor,
        lambda records:[service.present(row,user) for row in records],response)
