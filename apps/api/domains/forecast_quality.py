"""Manual scoped quality API; no scheduling or external messages."""
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..forecast_quality_models import ForecastQualityEvidence
from ..security import db_session, require
from ..services import forecast_quality_runtime as service, forecast_quality as pure
from ..services.scoped_forecast import Scope
from .paged_lists import page

router=APIRouter(prefix='/forecast-quality',tags=['forecast-quality'])

class DemandScope(BaseModel):
    model_config=ConfigDict(extra='forbid')
    channel:Literal['WB','Ozon']|None=None
    manual_account_label:str|None=Field(None,min_length=1,max_length=100)
    @model_validator(mode='after')
    def valid(self):
        pure.scope_data(Scope(**self.model_dump()));return self

class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    scope:DemandScope=Field(default_factory=DemandScope)
    version:StrictInt=Field(ge=0,le=2147483646)
    enabled:StrictBool=False
    threshold_pct:Decimal=Field(default=Decimal('30'),ge=0,le=100000,max_digits=10,decimal_places=4)
    min_samples:StrictInt=Field(default=5,ge=1,le=7)
    source_note:str=Field(min_length=3,max_length=500)
    @field_validator('threshold_pct',mode='before')
    @classmethod
    def exact(cls,value):
        if not isinstance(value,(str,Decimal)):raise ValueError('Use an exact decimal string')
        return pure.decimal(value,4,Decimal('100000'))
    @field_validator('source_note')
    @classmethod
    def note(cls,value):
        value=value.strip();pure.text(value,500)
        if len(value)<3:raise ValueError('Source note required')
        return value

class PreviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    scope:DemandScope=Field(default_factory=DemandScope)
    basis:Literal['weekly_forecast','rolling_backtest']='weekly_forecast'

class RecordInput(PreviewInput):
    policy_version:StrictInt=Field(ge=1,le=2147483647)
    week_start:date
    preview_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key:str=Field(min_length=8,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    @field_validator('week_start')
    @classmethod
    def monday(cls,value):
        pure.day(value)
        if value.weekday()!=0:raise ValueError('Closed week starts on Monday')
        return value

def query_scope(channel,label):
    try:return DemandScope(channel=channel,manual_account_label=label)
    except ValueError:raise HTTPException(422,'Ручная метка кабинета требует выбранную площадку') from None

def finish(response,db):
    response.headers['Cache-Control']='no-store';service.finish_auth_reads(db)

@router.get('/{sku_id}/policy')
def policy(request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),channel:Literal['WB','Ozon']|None=None,
    manual_account_label:str|None=Query(None,min_length=1,max_length=100),user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    scope=query_scope(channel,manual_account_label);finish(response,auth_db)
    return service.get_policy(request.app.state.engine,user,sku_id,Scope(**scope.model_dump()))

@router.put('/{sku_id}/policy')
def configure(body:PolicyInput,request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),
    user=Depends(require('automation.write')),auth_db=Depends(db_session)):
    finish(response,auth_db);return service.set_policy(request.app.state.engine,user,sku_id,body)

@router.post('/{sku_id}/preview')
def preview(body:PreviewInput,request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),
    user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    finish(response,auth_db);return service.preview(request.app.state.engine,user,sku_id,body)

@router.post('/{sku_id}/record',status_code=201)
def record(body:RecordInput,request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),
    user=Depends(require('automation.write')),auth_db=Depends(db_session)):
    finish(response,auth_db);return service.record(request.app.state.engine,user,sku_id,body)

@router.get('/{sku_id}/history')
def history(request:Request,response:Response,sku_id:str=Path(min_length=1,max_length=100),channel:Literal['WB','Ozon']|None=None,
    manual_account_label:str|None=Query(None,min_length=1,max_length=100),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
    user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    scope=query_scope(channel,manual_account_label);finish(response,auth_db)
    with service.transaction(request.app.state.engine) as db:
        service.owned_sku(db,user,sku_id);fingerprint=service.scope_hash(Scope(**scope.model_dump()))
        fields=('id','tenant_id','sku_id','basis','week_start','policy_version','preview_hash','source_hash','created_at')
        query=select(ForecastQualityEvidence).options(load_only(*(getattr(ForecastQualityEvidence,key) for key in fields),raiseload=True)).where(
            ForecastQualityEvidence.tenant_id==user['tenant_id'],ForecastQualityEvidence.sku_id==sku_id,ForecastQualityEvidence.scope_hash==fingerprint)
        return page(db,user,'forecast-quality-history',query,ForecastQualityEvidence,{'sku_id':sku_id,'scope':scope.model_dump()},limit,cursor,
            lambda rows:[{key:getattr(row,key).isoformat() if key in ('week_start','created_at') else getattr(row,key) for key in fields if key!='tenant_id'} for row in rows],response)

@router.get('/evidence/{identity}')
def evidence(request:Request,response:Response,identity:str=Path(min_length=1,max_length=100),
    user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    finish(response,auth_db)
    with service.transaction(request.app.state.engine) as db:return service.present(db,user,service.owned_evidence(db,user,identity))

@router.get('/evidence/{identity}/replay')
def replay(request:Request,response:Response,identity:str=Path(min_length=1,max_length=100),
    user=Depends(require('procurement.read')),auth_db=Depends(db_session)):
    finish(response,auth_db)
    with service.transaction(request.app.state.engine) as db:return service.replay(service.owned_evidence(db,user,identity))
