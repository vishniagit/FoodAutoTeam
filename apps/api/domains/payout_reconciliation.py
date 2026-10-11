"""Tenant manual payout sources and bounded reconciliation routes."""
from datetime import date,timedelta
from decimal import Decimal
from typing import Annotated,Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator,model_validator
from sqlalchemy import String,LargeBinary,cast,func,select,case
from sqlalchemy.orm import load_only
from ..payout_reconciliation_models import ExpectedPayout as Expected,BankReceipt as Receipt,PayoutReconciliationEvent as Event
from ..security import db_session,require
from ..services import payout_reconciliation as service
from ..services.search import contains_text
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


@router.post('/expected',status_code=201)
def expected_create(body:ExpectedInput,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row,unchanged=service.create(db,user,'expected',body.model_dump(mode='json'));db.commit()
    response.headers['Cache-Control']='no-store'
    return {**service.present(row),'unchanged':unchanged}


@router.post('/receipts',status_code=201)
def receipt_create(body:ReceiptInput,response:Response,user=Depends(require('finance.write')),db=Depends(db_session)):
    row,unchanged=service.create(db,user,'receipt',body.model_dump(mode='json'));db.commit()
    response.headers['Cache-Control']='no-store'
    return {**service.present(row),'unchanged':unchanged}


def listing(kind,model,response,user,db,q,limit,cursor):
    query=select(model).where(model.tenant_id==user['tenant_id'])
    if q:query=query.where(contains_text(db,[model.reference,model.source_ref,model.source_transaction_id],q))
    return page(db,user,'payout-'+kind,query,model,{'q':q},limit,cursor,lambda rows:[service.present(row) for row in rows],response)


@router.get('/expected')
def expected_page(response:Response,q:str=Query('',max_length=200),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    return listing('expected',Expected,response,user,db,q,limit,cursor)


@router.get('/receipts')
def receipt_page(response:Response,q:str=Query('',max_length=200),limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    return listing('receipts',Receipt,response,user,db,q,limit,cursor)


@router.get('/expected/{identity}')
def expected_detail(identity:Identity,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.present(service.owned(db,Expected,user['tenant_id'],identity))


@router.get('/expected/{identity}/candidates')
def candidates(identity:Identity,response:Response,expected_version:int=Query(...,ge=1,le=1000000000),
               source_hash:str=Query(...,pattern='^[a-f0-9]{64}$'),date_window_days:int=Query(0,ge=0,le=30),
               tolerance:str=Query('0.00',max_length=24),limit:int=Query(25,ge=1,le=100),
               cursor:str|None=Query(None,max_length=2048),user=Depends(require('finance.read')),db=Depends(db_session)):
    expected=service.owned(db,Expected,user['tenant_id'],identity)
    if not service.valid(expected) or expected.reconciliation_version!=expected_version or expected.source_hash!=source_hash:
        raise HTTPException(409,'Источник ожидаемой выплаты изменился; перечитайте его')
    tolerance_minor=service.minor(tolerance)
    if tolerance_minor>100000000:raise HTTPException(422,'Допуск не должен превышать 1000000 рублей')
    if expected.import_association:
        service.association(db,user['tenant_id'],{'channel':expected.channel,'account':expected.account,
            'import_association':{key:expected.import_association[key] for key in ('batch_id','revision','payload_hash')}})
    remaining=expected.amount_minor-expected.allocated_minor
    receipt_remaining=Receipt.amount_minor-Receipt.allocated_minor
    predicates=[Receipt.tenant_id==user['tenant_id'],Receipt.channel==expected.channel,Receipt.account==expected.account,
        Receipt.reference==expected.reference,receipt_remaining>0,
        Receipt.received_on>=expected.expected_on-timedelta(days=date_window_days),
        Receipt.received_on<=expected.expected_on+timedelta(days=date_window_days),
        receipt_remaining>=max(1,remaining-tolerance_minor),receipt_remaining<=remaining+tolerance_minor]
    if remaining<=0:predicates.append(False)
    count=db.scalar(select(func.count()).select_from(Receipt).where(*predicates))
    keys=('id','version','amount','allocated','remaining','reference','channel','account','received_on','source_hash','bank_account_label')
    def serialize(rows):
        result=[]
        for row in rows:
            safe=service.present(row)
            difference=row.amount_minor-row.allocated_minor-remaining
            result.append({**{key:safe[key] for key in keys},'remaining_difference':service.money(difference),
                'amount_match':'exact_remaining' if difference==0 else 'within_explicit_tolerance',
                'date_offset_days':(row.received_on-expected.expected_on).days,'reference_match':'exact_literal',
                'scope_match':'exact_manual_channel_account','bank_verified':False})
        return result
    result=page(db,user,'payout-candidates',select(Receipt).where(*predicates),Receipt,
        {'expected_id':identity,'expected_version':expected_version,'source_hash':source_hash,
         'date_window_days':date_window_days,'tolerance_minor':tolerance_minor},limit,cursor,serialize,response)
    return {**result,'expected_id':identity,'expected_version':expected_version,'source_hash':source_hash,
        'candidate_count':count,'candidate_state':'none' if count==0 else 'unique' if count==1 else 'ambiguous',
        'count_scope':'current_matching_registered_receipt_remainders','date_window_days':date_window_days,
        'tolerance':service.money(tolerance_minor),'requires_exact_pair_preview':True,'automatic_selection':False,
        'bank_verified':False,'bank_coverage_known':False,'external_writes':0}


@router.get('/receipts/{identity}')
def receipt_detail(identity:Identity,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.present(service.owned(db,Receipt,user['tenant_id'],identity))


@router.post('/preview')
def preview(body:Preview,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.preview(db,user,body.model_dump(mode='json'))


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


@router.get('/report')
def report(response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    result={};totals={}
    for name,model in (('expected',Expected),('receipts',Receipt)):
        shortfall=(model.accepted_shortfall_minor==model.amount_minor-model.allocated_minor) if model is Expected else False
        state=case((model.last_action=='exception','mismatch'),(model.allocated_minor==0,'unmatched'),(model.allocated_minor==model.amount_minor,'matched'),(shortfall,'shortfall_within_tolerance'),else_='partial')
        result[name]=[{'state':label,'count':count} for label,count in db.execute(select(state,func.count()).where(model.tenant_id==user['tenant_id']).group_by(state))]
        values=db.execute(select(model.amount_minor,model.allocated_minor).where(model.tenant_id==user['tenant_id']).limit(service.MAX_EVENTS+1)).all()
        totals[name]={'amount':service.money(sum(row.amount_minor for row in values)),'allocated':service.money(sum(row.allocated_minor for row in values)),'remaining':service.money(sum(row.amount_minor-row.allocated_minor for row in values))} if len(values)<=service.MAX_EVENTS else None
    response.headers['Cache-Control']='no-store'
    return {'counts':result,'totals':totals,'scope':'tenant_all_registered_sources_not_bank_coverage','amount_summary_limit':service.MAX_EVENTS,
        'amount_summary_complete':all(value is not None for value in totals.values()),'as_of':service.now().isoformat(),'bank_coverage_known':False,'bank_verified':False,'external_writes':0}
