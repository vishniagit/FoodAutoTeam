from datetime import datetime,timedelta,timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import now
from ..workspace_models import Quote
from ..rfq_models import RFQRequest,RFQEvent
from ..security import require,db_session
from ..services.audit import log
from ..services.operations import owned,claim,money
from ..services.rfq import source_snapshot,render_text,fingerprint,utc,resolve_reminder

router=APIRouter(prefix='/rfqs',tags=['rfq'])


class Draft(BaseModel):
    model_config=ConfigDict(extra='forbid')
    supplier_id:str=Field(min_length=1,max_length=100)
    sku_id:str=Field(min_length=1,max_length=100)
    supplier_version:int=Field(ge=1,strict=True)
    sku_version:int=Field(ge=1,strict=True)
    quantity:int=Field(ge=1,le=10000000,strict=True)
    deadline_at:datetime
    conditions:str=Field(min_length=3,max_length=12000)
    conditions_source:str=Field(min_length=3,max_length=2000)
    idempotency_key:str=Field(min_length=3,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    @field_validator('deadline_at')
    @classmethod
    def aware(cls,value):
        if value.tzinfo is None or value.utcoffset() is None:raise ValueError('Укажите дату и время с часовым поясом')
        return value.astimezone(timezone.utc)
    @field_validator('conditions','conditions_source')
    @classmethod
    def meaningful(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите технические условия и их источник')
        return value


class Edit(Draft):version:int=Field(ge=1,strict=True)


class Evidence(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    kind:Literal['outgoing','incoming','close','cancel']
    occurred_at:datetime
    source:str=Field(min_length=3,max_length=2000)
    note:str=Field(min_length=3,max_length=12000)
    deadline_at:datetime|None=None
    quote_id:str|None=Field(default=None,min_length=1,max_length=100)
    idempotency_key:str=Field(min_length=3,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    @field_validator('occurred_at','deadline_at')
    @classmethod
    def aware(cls,value):return Draft.aware(value) if value is not None else None
    @field_validator('source','note')
    @classmethod
    def meaningful(cls,value):return Draft.meaningful(value)
    @model_validator(mode='after')
    def valid(self):
        if self.kind!='incoming' and self.quote_id:raise ValueError('КП связывается только со входящим ответом')
        if self.kind!='outgoing' and self.deadline_at:raise ValueError('Новый срок указывается только для исходящего запроса')
        return self


def future_deadline(deadline):
    instant=now()
    if not instant<utc(deadline)<=instant+timedelta(days=365):raise HTTPException(422,'Срок ответа должен быть в будущем, не дальше 365 дней')


def draft_values(db,body,user):
    future_deadline(body.deadline_at)
    snapshot=source_snapshot(db,user['tenant_id'],body.supplier_id,body.sku_id)
    if snapshot['supplier']['version']!=body.supplier_version or snapshot['sku']['version']!=body.sku_version:raise HTTPException(409,'Поставщик или товар изменился')
    if snapshot['supplier']['status']=='blocked':raise HTTPException(422,'Поставщик заблокирован')
    return {'supplier_id':body.supplier_id,'sku_id':body.sku_id,'quantity':body.quantity,'deadline_at':body.deadline_at,
        'conditions':body.conditions,'conditions_source':body.conditions_source,'source_snapshot':snapshot,
        'text':render_text(snapshot,body.quantity,body.deadline_at,body.conditions,body.conditions_source)}


def presentation(row):
    return {key:getattr(row,key) for key in ('id','supplier_id','sku_id','quantity','deadline_at','conditions','conditions_source','source_snapshot','text','status','cycle','version','creator','created_at')}


def event_data(row):
    return {key:getattr(row,key) for key in ('id','kind','occurred_at','actor','source','note','quote_id','data','created_at')}


def existing_event(db,row,key,digest):
    previous=db.scalar(select(RFQEvent).where(RFQEvent.tenant_id==row.tenant_id,RFQEvent.request_id==row.id,RFQEvent.idempotency_key==key))
    if previous and previous.fingerprint!=digest:raise HTTPException(409,'Ключ использован для другого действия')
    return previous


def commit(db):
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Запрос или событие уже записаны; обновите карточку')


def flush(db):
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Запрос или событие уже записаны; обновите карточку')


@router.post('',status_code=201)
def create(body:Draft,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    digest=fingerprint(body.model_dump(mode='json'))
    row=db.scalar(select(RFQRequest).where(RFQRequest.tenant_id==user['tenant_id'],RFQRequest.idempotency_key==body.idempotency_key))
    if row:
        if row.fingerprint!=digest:raise HTTPException(409,'Ключ использован для другого запроса')
        return {'request':presentation(row),'unchanged':True}
    row=RFQRequest(tenant_id=user['tenant_id'],creator=user['id'],idempotency_key=body.idempotency_key,fingerprint=digest,**draft_values(db,body,user))
    db.add(row);flush(db)
    db.add(RFQEvent(tenant_id=row.tenant_id,request_id=row.id,kind='created',occurred_at=now(),actor=user['id'],source=row.conditions_source,note='Создан черновик',data={'snapshot':row.source_snapshot,'text':row.text},idempotency_key='initial',fingerprint=digest))
    log(db,user,'rfq.created',{'id':row.id,'sku_id':row.sku_id,'supplier_id':row.supplier_id,'version':row.version})
    commit(db);return {'request':presentation(row),'unchanged':False}


@router.get('')
def listing(response:Response,user=Depends(require('suppliers.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [presentation(row) for row in db.scalars(select(RFQRequest).where(RFQRequest.tenant_id==user['tenant_id']).order_by(RFQRequest.created_at.desc(),RFQRequest.id).limit(200))]


@router.get('/{identity}')
def detail(identity:str,response:Response,user=Depends(require('suppliers.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';row=owned(db,RFQRequest,identity,user['tenant_id'])
    events=db.scalars(select(RFQEvent).where(RFQEvent.tenant_id==user['tenant_id'],RFQEvent.request_id==row.id).order_by(RFQEvent.created_at,RFQEvent.id))
    return {'request':presentation(row),'events':[event_data(item) for item in events],'manual_transport':True,'translated':False}


@router.put('/{identity}')
def edit(identity:str,body:Edit,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    row=owned(db,RFQRequest,identity,user['tenant_id']);digest=fingerprint(body.model_dump(mode='json'))
    if existing_event(db,row,body.idempotency_key,digest):return {'request':presentation(row),'unchanged':True}
    if row.status!='draft':raise HTTPException(422,'Редактируется только черновик')
    values=draft_values(db,body,user);claim(db,row,body.version)
    for key,value in values.items():setattr(row,key,value)
    db.add(RFQEvent(tenant_id=row.tenant_id,request_id=row.id,kind='draft_updated',occurred_at=now(),actor=user['id'],source=body.conditions_source,note='Обновлён черновик',data={'snapshot':row.source_snapshot,'text':row.text,'version':row.version},idempotency_key=body.idempotency_key,fingerprint=digest))
    log(db,user,'rfq.draft_updated',{'id':row.id,'version':row.version});commit(db)
    return {'request':presentation(row),'unchanged':False}


@router.post('/{identity}/events')
def record(identity:str,body:Evidence,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    row=owned(db,RFQRequest,identity,user['tenant_id']);digest=fingerprint(body.model_dump(mode='json'))
    previous=existing_event(db,row,body.idempotency_key,digest)
    if previous:return {'request':presentation(row),'event':event_data(previous),'unchanged':True}
    if row.status in {'closed','cancelled'}:raise HTTPException(422,'Запрос закрыт; создайте новый запрос')
    if body.occurred_at>now()+timedelta(minutes=5):raise HTTPException(422,'Время события не может быть в будущем')
    data={};quote=None
    if body.kind=='outgoing':
        deadline=body.deadline_at or row.deadline_at;future_deadline(deadline)
        if utc(deadline)<=body.occurred_at:raise HTTPException(422,'Срок ответа должен быть после отправки')
        snapshot=source_snapshot(db,row.tenant_id,row.supplier_id,row.sku_id)
        if snapshot!=row.source_snapshot:raise HTTPException(409,'Источники изменились; обновите черновик или создайте новый запрос')
        if snapshot['supplier']['status']=='blocked':raise HTTPException(422,'Поставщик заблокирован')
        data={'text':render_text(row.source_snapshot,row.quantity,deadline,row.conditions,row.conditions_source),'snapshot':row.source_snapshot,'deadline_at':utc(deadline).isoformat(),'manual_transport':True,'translated':False}
    elif body.kind=='incoming':
        if row.status not in {'waiting','responded'}:raise HTTPException(422,'Ответ записывается после исходящего запроса')
        outgoing=db.scalar(select(RFQEvent).where(RFQEvent.tenant_id==row.tenant_id,RFQEvent.request_id==row.id,RFQEvent.kind=='outgoing').order_by(RFQEvent.created_at.desc(),RFQEvent.id).limit(1))
        if not outgoing or body.occurred_at<utc(outgoing.occurred_at):raise HTTPException(422,'Ответ не может предшествовать исходящему запросу')
        if body.quote_id:
            quote=owned(db,Quote,body.quote_id,row.tenant_id)
            if quote.supplier_id!=row.supplier_id or quote.sku_id!=row.sku_id:raise HTTPException(422,'КП относится к другому поставщику или товару')
            data={'quote':{key:str(getattr(quote,key)) if isinstance(getattr(quote,key),Decimal) else getattr(quote,key).isoformat() if key=='rate_date' else getattr(quote,key) for key in ('id','quantity','unit_price','shipping','duties','tax','certification','currency','exchange_rate','rate_date','source')}}
            tco=money(quote.unit_price*quote.quantity*quote.exchange_rate+quote.shipping+quote.duties+quote.tax+quote.certification)
            data['quote'].update(tco_rub=str(tco),unit_tco=str(money(tco/quote.quantity)),rate_source='Ручной курс из КП; зафиксирован при записи ответа')
    elif body.kind=='close' and row.status=='draft':raise HTTPException(422,'Черновик можно отменить')
    claim(db,row,body.version);resolve_reminder(db,row)
    if body.kind=='outgoing':row.cycle+=1;row.status='waiting';row.deadline_at=deadline;row.text=data['text']
    elif body.kind=='incoming':row.status='responded'
    else:row.status='closed' if body.kind=='close' else 'cancelled'
    data.update(cycle=row.cycle,request_version=row.version)
    event=RFQEvent(tenant_id=row.tenant_id,request_id=row.id,kind=body.kind,occurred_at=body.occurred_at,actor=user['id'],source=body.source,note=body.note,quote_id=body.quote_id,data=data,idempotency_key=body.idempotency_key,fingerprint=digest)
    db.add(event);flush(db);log(db,user,'rfq.evidence_recorded',{'id':row.id,'event_id':event.id,'kind':event.kind,'version':row.version,'cycle':row.cycle,'external_send_performed':False});commit(db)
    return {'request':presentation(row),'event':event_data(event),'unchanged':False}
