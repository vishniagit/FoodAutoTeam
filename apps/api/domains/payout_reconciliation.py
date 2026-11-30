"""Tenant manual payout sources and bounded reconciliation routes."""
from datetime import date
from decimal import Decimal
from typing import Annotated,Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator,model_validator
from sqlalchemy import String,LargeBinary,cast,func,select
from sqlalchemy.orm import load_only
from ..payout_reconciliation_models import ExpectedPayout as Expected,BankReceipt as Receipt,PayoutReconciliationEvent as Event
from ..security import db_session,require
from ..services import payout_reconciliation as service
from .paged_lists import page

router=APIRouter(prefix='/payout-reconciliation',tags=['payout-reconciliation'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]
Channel=Literal['WB','Ozon']


class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class Association(Input):
    batch_id:str=Field(min_length=1,max_length=100)
    revision:StrictInt=Field(ge=1,le=1000000000)
    payload_hash:str=Field(pattern='^[a-f0-9]{64}$')


class Source(Input):
    amount:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    currency:Literal['RUB']='RUB'
    reference:str=Field(min_length=1,max_length=200)
    source_ref:str=Field(min_length=1,max_length=200)
    source_transaction_id:str=Field(min_length=1,max_length=100)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('amount',mode='before')
    @classmethod
    def exact_money(cls,value):
        if not isinstance(value,(str,Decimal)):raise ValueError('Передайте точную денежную сумму строкой')
        return value

    @field_validator('reference','source_ref','source_transaction_id','source_note')
    @classmethod
    def canonical_text(cls,value):
        if value!=value.strip() or not value or any(ord(character)<32 for character in value):raise ValueError('Используйте непустой текст без крайних пробелов и управляющих символов')
        return value


class ExpectedInput(Source):
    channel:Channel
    account:str=Field(min_length=1,max_length=100)
    expected_on:date=Field(ge=date(2000,1,1),le=date(2100,12,31))
    import_association:Association|None=None

    @field_validator('account')
    @classmethod
    def account_label(cls,value):return Source.canonical_text(value)


class ReceiptInput(Source):
    channel:Channel|None=None
    account:str|None=Field(default=None,min_length=1,max_length=100)
    bank_account_label:str=Field(min_length=1,max_length=100)
    received_on:date=Field(ge=date(2000,1,1),le=date(2100,12,31))

    @field_validator('account','bank_account_label')
    @classmethod
    def labels(cls,value):return Source.canonical_text(value) if value is not None else None

    @model_validator(mode='after')
    def paired_scope(self):
        if (self.channel is None)!=(self.account is None):raise ValueError('Ручная площадка и метка аккаунта указываются вместе либо остаются неизвестными')
        return self


class Preview(Input):
    expected_id:str=Field(min_length=1,max_length=100)
    expected_version:StrictInt=Field(ge=1,le=1000000000)
    receipt_id:str=Field(min_length=1,max_length=100)
    receipt_version:StrictInt=Field(ge=1,le=1000000000)
    date_window_days:StrictInt=Field(default=0,ge=0,le=30)
    tolerance:Decimal=Field(default=Decimal('0'),ge=0,le=1000000,max_digits=18,decimal_places=2)

    @field_validator('tolerance',mode='before')
    @classmethod
    def tolerance_money(cls,value):return Source.exact_money(value)


class Record(Preview):
    preview_hash:str=Field(pattern='^[a-f0-9]{64}$')
    action:Literal['allocate','exception']
    allocation:Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    accept_shortfall:StrictBool=False
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('allocation',mode='before')
    @classmethod
    def allocation_money(cls,value):return Source.exact_money(value)

    @field_validator('source_note')
    @classmethod
    def note(cls,value):return Source.canonical_text(value)


@router.post('/records',status_code=201)
def record(body:Record,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row,unchanged=service.record(db,user,body.model_dump(mode='json'));db.commit()
    response.headers['Cache-Control']='no-store';return {**service.event_metadata(row),'unchanged':unchanged}


@router.get('/records')
def history(response:Response,expected_id:str|None=Query(None,max_length=100),receipt_id:str|None=Query(None,max_length=100),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    query=select(Event).where(Event.tenant_id==user['tenant_id']).options(load_only(*(getattr(Event,key) for key in ('id','expected_id','receipt_id','expected_version','receipt_version','action','created_at','snapshot_hash','allocation_minor'))))
    if expected_id:service.owned(db,Expected,user['tenant_id'],expected_id);query=query.where(Event.expected_id==expected_id)
    if receipt_id:service.owned(db,Receipt,user['tenant_id'],receipt_id);query=query.where(Event.receipt_id==receipt_id)
    return page(db,user,'payout-records',query,Event,{'expected_id':expected_id,'receipt_id':receipt_id},limit,cursor,
        lambda rows:[service.event_metadata(row) for row in rows],response)


@router.get('/records/{identity}')
def exact(identity:Identity,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    serialized=cast(Event.snapshot,String)
    size=func.octet_length(serialized) if db.get_bind().dialect.name=='postgresql' else func.length(cast(serialized,LargeBinary))
    row=db.scalar(select(Event).where(Event.tenant_id==user['tenant_id'],Event.id==identity,size<=16384))
    if row is None:raise HTTPException(404,'Снимок сверки не найден или превышает предел')
    valid=service.digest(row.snapshot)==row.snapshot_hash
    response.headers['Cache-Control']='no-store'
    return {**service.event_metadata(row),'integrity':'verified' if valid else 'invalid','snapshot':row.snapshot if valid else None}
