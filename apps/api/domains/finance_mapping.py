"""Unregistered v55 manual financial interpretation routes."""
from datetime import date
from typing import Literal,Annotated
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from pydantic import BaseModel,ConfigDict,Field,StrictInt,field_validator,model_validator
from sqlalchemy import select,exists
from sqlalchemy.orm import load_only
from ..security import db_session,require
from ..finance_mapping_models import FinanceMappingPolicy as Policy,FinanceMappingConfiguration as Configuration,FinanceMappingDecision as Decision
from ..workspace_models import ImportBatch,FinanceLine
from ..services import finance_mapping_runtime as service,finance_mapping as calculation
from .paged_lists import page

router=APIRouter(prefix='/finance-mapping',tags=['manual-finance-mapping'])
Channel=Literal['WB','Ozon','1C','manual']
Identity=Annotated[str,Path(min_length=1,max_length=100)]


class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class Rule(Input):
    source_article:str=Field(min_length=1,max_length=80)
    article_code:Literal['revenue','returns','commission','logistics','storage','penalty','ads','cost','compensation','other']
    allocation:Literal['row_sku','account_only','revenue_proportional']


class Configure(Input):
    channel:Channel
    account:str=Field(min_length=1,max_length=120)
    version:StrictInt=Field(ge=0,le=1000000000)
    rules:list[Rule]=Field(min_length=1,max_length=100)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('account','source_note')
    @classmethod
    def text(cls,value):
        if not calculation.text(value,2000):raise ValueError('Нужен точный непустой текст без крайних пробелов или управляющих символов')
        return value

    @model_validator(mode='after')
    def valid_rules(self):
        calculation.rules([row.model_dump() for row in self.rules]);return self


class Batch(Input):
    id:str=Field(min_length=1,max_length=100)
    revision:StrictInt=Field(ge=1,le=1000000000)
    payload_hash:str=Field(pattern='^[a-f0-9]{64}$')


class Preview(Input):
    policy_id:str=Field(min_length=1,max_length=100)
    policy_version:StrictInt=Field(ge=1,le=1000000000)
    start:date=Field(ge=date(2000,1,1),le=date(2100,12,31))
    end:date=Field(ge=date(2000,1,1),le=date(2100,12,31))
    source_batches:list[Batch]=Field(min_length=1,max_length=20)

    @model_validator(mode='after')
    def bounded_period(self):
        if self.start>self.end or (self.end-self.start).days>365:raise ValueError('Нужен период до 366 дней')
        if len({row.id for row in self.source_batches})!=len(self.source_batches):raise ValueError('Выберите разные источники')
        return self


class Capture(Preview):
    source_hash:str=Field(pattern='^[a-f0-9]{64}$')
    preview_hash:str=Field(pattern='^[a-f0-9]{64}$')
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('source_note')
    @classmethod
    def note(cls,value):return Configure.text(value)


@router.get('/catalog')
def catalog(response:Response,user=Depends(require('finance.read'))):
    response.headers['Cache-Control']='no-store'
    return {'articles':sorted(calculation.ARTICLES),'allocation_bases':sorted(calculation.BASES),'legacy_pnl_changed':False,'external_writes':0}


@router.get('/policy')
def current(response:Response,channel:Channel,account:str=Query(...,min_length=1,max_length=120),user=Depends(require('finance.read')),db=Depends(db_session)):
    query=select(Policy).where(Policy.tenant_id==user['tenant_id'],Policy.channel==channel,Policy.account==account,service.size(db,Policy.rules)<=65536)
    row=db.scalar(query);response.headers['Cache-Control']='no-store'
    if row is None:
        if db.scalar(select(Policy.id).where(Policy.tenant_id==user['tenant_id'],Policy.channel==channel,Policy.account==account)):
            raise HTTPException(409,'Сохранённая политика превышает предел; восстановление пустыми правилами недопустимо')
        return {'policy':None,'version':0,'state':'not_configured','channel':channel,'account':account}
    if not service.valid_policy(row):raise HTTPException(409,'Целостность ручной политики не подтверждена')
    return {'policy':service.present_policy(row),'version':row.version,'state':'configured'}


@router.put('/policy')
def configure(body:Configure,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row,unchanged=service.configure(db,user,body.model_dump(mode='json'));db.commit();response.headers['Cache-Control']='no-store'
    return {**service.metadata(row),'unchanged':unchanged}


@router.get('/sources')
def sources(response:Response,channel:Channel,account:str=Query(...,min_length=1,max_length=120),start:date=Query(...,ge=date(2000,1,1),le=date(2100,12,31)),end:date=Query(...,ge=date(2000,1,1),le=date(2100,12,31)),
            limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    if start>end or (end-start).days>365:raise HTTPException(422,'Нужен период до 366 дней')
    query=select(ImportBatch).where(ImportBatch.tenant_id==user['tenant_id'],ImportBatch.stream=='finance:'+channel+':'+account,
        exists(select(FinanceLine.id).where(FinanceLine.tenant_id==user['tenant_id'],FinanceLine.batch_id==ImportBatch.id,FinanceLine.channel==channel,FinanceLine.account==account,FinanceLine.day>=start,FinanceLine.day<=end)))
    query=query.options(load_only(ImportBatch.id,ImportBatch.tenant_id,ImportBatch.created_at,ImportBatch.revision,ImportBatch.payload_hash,ImportBatch.row_count,raiseload=True))
    return page(db,user,'manual-finance-mapping-sources',query,ImportBatch,{'channel':channel,'account':account,'start':str(start),'end':str(end)},limit,cursor,
        lambda rows:[{'id':row.id,'revision':row.revision,'payload_hash':row.payload_hash,'registered_batch_rows':row.row_count,'account_scope':'manual_registered_label_not_authenticated_cabinet'} for row in rows],response)


@router.post('/preview')
def preview(body:Preview,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.preview(db,user,body.model_dump(mode='json'))


@router.post('/decisions',status_code=201)
def capture(body:Capture,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row,unchanged=service.capture(db,user,body.model_dump(mode='json'));db.commit();response.headers['Cache-Control']='no-store'
    return {**service.metadata(row),'unchanged':unchanged}


def history(model,kind,response,user,db,policy_id,limit,cursor):
    service.owned_policy(db,user,policy_id)
    query=select(model).where(model.tenant_id==user['tenant_id'],model.policy_id==policy_id).options(load_only(*(getattr(model,key) for key in ('id','policy_id','policy_version','created_at','snapshot_hash')),raiseload=True))
    return page(db,user,'manual-finance-'+kind,query,model,{'policy_id':policy_id},limit,cursor,lambda rows:[service.metadata(row) for row in rows],response)


@router.get('/configurations')
def configurations(response:Response,policy_id:str=Query(...,min_length=1,max_length=100),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    return history(Configuration,'configurations',response,user,db,policy_id,limit,cursor)


@router.get('/decisions')
def decisions(response:Response,policy_id:str=Query(...,min_length=1,max_length=100),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    return history(Decision,'decisions',response,user,db,policy_id,limit,cursor)


def exact(model,identity,bound,response,user,db):
    row=db.scalar(select(model).where(model.tenant_id==user['tenant_id'],model.id==identity,service.size(db,model.snapshot)<=bound))
    if row is None:raise HTTPException(404,'Снимок не найден или превышает предел')
    valid=calculation.digest(row.snapshot)==row.snapshot_hash
    response.headers['Cache-Control']='no-store'
    return {**service.metadata(row),'integrity':'verified' if valid else 'invalid','snapshot':row.snapshot if valid else None,'historical_frozen_capture_not_current_pnl':True}


@router.get('/configurations/{identity}')
def configuration_exact(identity:Identity,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    return exact(Configuration,identity,65536,response,user,db)


@router.get('/decisions/{identity}')
def decision_exact(identity:Identity,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    return exact(Decision,identity,2097152,response,user,db)
