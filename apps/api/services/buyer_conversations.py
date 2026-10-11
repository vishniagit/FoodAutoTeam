"""Manual local dialogue evidence. No connector, delivery or AI execution."""
import hashlib
import json
import re
from datetime import datetime,timedelta,timezone
from typing import Literal
from uuid import UUID,uuid4
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,field_validator,model_validator
from sqlalchemy import select,update,func,String,LargeBinary
from ..buyer_conversation_models import BuyerThread as Thread,BuyerMessage as Message,BuyerThreadEvent as Event
from ..calendar_models import BusinessCalendar
from ..models import SKU,now
from ..security import permissions
from ..domains.business_calendar import CalendarSettings,calculate_deadline
from .audit import log
from .operations import exception_task
from .sla import utc

CAP=1000
BYTES=65536
SAFETY=('отрав','плесен','плесень','просроч','аллерг','рвот','кров','госпитал','тошнит','посторонний предмет')


def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()


def json_bytes(db,column):
    rendered=func.cast(column,String)
    return func.octet_length(rendered) if db.bind.dialect.name=='postgresql' else func.length(func.cast(rendered,LargeBinary))


def scrub(value):
    value=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-zА-Яа-я]{2,}','[EMAIL]',value)
    return re.sub(r'(?<!\w)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)','[PHONE]',value)


def aware(value):
    if value.tzinfo is None or value.utcoffset() is None or not 2000<=value.year<=2100:raise ValueError('Укажите дату с часовым поясом в 2000–2100 годах')
    if value>now():raise ValueError('Будущая дата не является зарегистрированным фактом')
    return value.astimezone(timezone.utc)


class Strict(BaseModel):model_config=ConfigDict(extra='forbid')


class SLA(Strict):
    basis:Literal['elapsed','business_calendar']
    minutes:StrictInt=Field(ge=1,le=100000)
    source_ref:str=Field(min_length=3,max_length=500)
    calendar_version:StrictInt|None=Field(default=None,ge=1)
    calendar_hash:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    @model_validator(mode='after')
    def validate_calendar(self):
        if self.basis=='business_calendar' and (self.calendar_version is None or self.calendar_hash is None):raise ValueError('Выберите сохранённый календарь и его версию')
        if self.basis=='elapsed' and (self.calendar_version is not None or self.calendar_hash is not None):raise ValueError('Календарь не применяется к календарным минутам')
        self.source_ref=plain_ref(self.source_ref)
        return self


def plain_ref(value):
    value=value.strip()
    if len(value)<3 or any(ord(c)<32 for c in value) or re.search(r'https?://|secret://|token\s*=|password\s*=',value,re.I):raise ValueError('Укажите текстовое основание без URL, секретов и управляющих символов')
    return scrub(value)


def source_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,120}',value) or scrub(value)!=value:raise ValueError('Код источника не должен содержать контакты покупателя')
    return value


class Create(Strict):
    channel:Literal['WB','Ozon']
    kind:Literal['question','dialogue']
    sku_id:str=Field(min_length=1,max_length=100)
    source_id:str=Field(min_length=1,max_length=120)
    source_ref:str=Field(min_length=3,max_length=500)
    received_at:datetime
    text:str=Field(min_length=1,max_length=4000)
    sla:SLA|None=None
    idempotency_key:UUID
    @field_validator('received_at')
    @classmethod
    def validate_date(cls,value):return aware(value)
    @field_validator('source_id')
    @classmethod
    def validate_id(cls,value):return source_id(value)
    @field_validator('source_ref')
    @classmethod
    def validate_ref(cls,value):return plain_ref(value)
    @field_validator('text')
    @classmethod
    def validate_text(cls,value):
        value=scrub(value.strip())
        if not value:raise ValueError('Введите сообщение')
        return value


class Action(Strict):
    version:StrictInt=Field(ge=1)
    action:Literal['draft_saved','reply_recorded','buyer_message_recorded','escalated','closed','reopened']
    draft:str|None=Field(default=None,min_length=3,max_length=4000)
    text:str|None=Field(default=None,min_length=1,max_length=4000)
    source_id:str|None=Field(default=None,min_length=1,max_length=120)
    source_ref:str|None=Field(default=None,min_length=3,max_length=500)
    occurred_at:datetime|None=None
    reason:str|None=Field(default=None,min_length=3,max_length=1000)
    idempotency_key:UUID
    @model_validator(mode='after')
    def validate_fields(self):
        allowed={'draft_saved':{'draft'},'reply_recorded':{'text','source_id','source_ref','occurred_at'},'buyer_message_recorded':{'text','source_id','source_ref','occurred_at'},'escalated':{'reason'},'closed':{'reason'},'reopened':{'reason'}}[self.action]
        supplied={key for key in ('draft','text','source_id','source_ref','occurred_at','reason') if getattr(self,key) is not None}
        if supplied!=allowed:raise ValueError('Поля действия не совпадают с выбранным действием')
        if self.source_id:self.source_id=source_id(self.source_id)
        if self.source_ref:self.source_ref=plain_ref(self.source_ref)
        if self.occurred_at:self.occurred_at=aware(self.occurred_at)
        for key in ('text','draft','reason'):
            value=getattr(self,key)
            if value is not None:
                value=scrub(value.strip())
                if len(value)<(1 if key=='text' else 3):raise ValueError('Введите непустой текст')
                setattr(self,key,value)
        return self


def rights(user,write=False):
    required='reviews.write' if write else 'reviews.read'
    if required not in permissions(user):raise HTTPException(403,'Нет права на работу с обращениями')


def lease(db):
    if db.bind.dialect.name=='sqlite':db.execute(update(SKU).where(SKU.id=='',SKU.id!='').values(version=SKU.version),execution_options={'synchronize_session':False})


def calendar(db,tenant,lock=False):
    size=db.scalar(select(json_bytes(db,BusinessCalendar.overrides)).where(BusinessCalendar.tenant_id==tenant))
    if size is not None and size>BYTES:raise HTTPException(409,'Сохранённый календарь превышает допустимый размер')
    query=select(BusinessCalendar).where(BusinessCalendar.tenant_id==tenant,json_bytes(db,BusinessCalendar.overrides)<=BYTES,func.length(func.cast(BusinessCalendar.workweek,String))<=100,func.length(BusinessCalendar.timezone)<=40)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row is None:
        if size is not None:raise HTTPException(409,'Источник календаря изменился или некорректен')
        return None
    try:config=CalendarSettings(**{key:getattr(row,key) for key in CalendarSettings.model_fields}).model_dump(mode='json')
    except (ValueError,TypeError):raise HTTPException(409,'Сохранённый календарь некорректен') from None
    return {'config':config,'version':row.version,'hash':digest(config)}


def owned(db,user,identity,lock=False):
    rights(user)
    query=select(Thread).where(Thread.id==identity,Thread.tenant_id==user['tenant_id'])
    # JSON/source preflight before decoding stored details.
    size=db.execute(select(func.length(Thread.draft),json_bytes(db,Thread.sla),func.length(Thread.source_ref),func.length(Thread.source_id)).where(Thread.id==identity,Thread.tenant_id==user['tenant_id'])).first()
    if size is None:raise HTTPException(404,'Обращение не найдено')
    if (size[0] or 0)>4000 or (size[1] or 0)>BYTES or (size[2] or 0)>500 or (size[3] or 0)>120:raise HTTPException(409,'Источник обращения превышает допустимый размер')
    query=query.where(func.coalesce(func.length(Thread.draft),0)<=4000,func.coalesce(json_bytes(db,Thread.sla),0)<=BYTES,func.length(Thread.source_ref)<=500,func.length(Thread.source_id)<=120,func.length(Thread.status)<=30)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row is None:raise HTTPException(409,'Источник обращения изменился или превышает допустимый размер')
    check_head(db,user,row)
    return row


def event_exact(db,user,identity):
    rights(user)
    query=select(Event).where(Event.id==identity,Event.tenant_id==user['tenant_id'])
    size=db.scalar(select(json_bytes(db,Event.snapshot)).where(Event.id==identity,Event.tenant_id==user['tenant_id']))
    if size is None:raise HTTPException(404,'Основание не найдено')
    if size>BYTES:raise HTTPException(409,'Основание превышает допустимый размер')
    row=db.scalar(query.where(json_bytes(db,Event.snapshot)<=BYTES))
    if row is None:raise HTTPException(409,'Основание изменилось или превышает допустимый размер')
    keys={'thread_id','version','status','safety_flag','due_at','first_reply_at','draft','message','sla','reason','action','externally_sent','company_sla_verified'}
    valid=isinstance(row.snapshot,dict) and set(row.snapshot)==keys and row.snapshot.get('thread_id')==row.thread_id and type(row.snapshot.get('version')) is int and row.snapshot['version']==row.version and row.snapshot.get('action')==row.action and row.snapshot.get('externally_sent') is False and row.snapshot.get('company_sla_verified') is False and type(row.snapshot.get('safety_flag')) is bool and row.snapshot.get('status') in {'new','draft','internally_recorded','escalated','closed'} and row.fingerprint==digest({'previous_hash':row.previous_hash,'snapshot':row.snapshot})
    if row.version==1:valid=valid and row.previous_hash is None and row.action=='created'
    if row.version>1:
        previous=db.scalar(select(Event).where(Event.tenant_id==user['tenant_id'],Event.thread_id==row.thread_id,Event.version==row.version-1,json_bytes(db,Event.snapshot)<=BYTES))
        previous_valid=previous is not None and isinstance(previous.snapshot,dict) and set(previous.snapshot)==keys and previous.snapshot.get('thread_id')==row.thread_id and previous.snapshot.get('version')==previous.version and previous.fingerprint==digest({'previous_hash':previous.previous_hash,'snapshot':previous.snapshot})
        valid=valid and previous_valid and row.previous_hash is not None and previous.fingerprint==row.previous_hash
    if not valid:raise HTTPException(409,'Целостность основания не подтверждена')
    return row


def check_head(db,user,row):
    if type(row.version) is not int or not 1<=row.version<=CAP:raise HTTPException(409,'Текущая версия обращения некорректна')
    identity=db.scalar(select(Event.id).where(Event.tenant_id==user['tenant_id'],Event.thread_id==row.id,Event.version==row.version))
    if identity is None:raise HTTPException(409,'Текущее обращение не связано с неизменяемым основанием')
    head=event_exact(db,user,identity)
    expected={'status':row.status,'safety_flag':row.safety_flag,'draft':row.draft,'sla':row.sla,'due_at':utc(row.due_at).isoformat() if row.due_at else None,'first_reply_at':utc(row.first_reply_at).isoformat() if row.first_reply_at else None}
    if row.chain_hash!=head.fingerprint or any(key not in head.snapshot or canonical(head.snapshot[key])!=canonical(value) for key,value in expected.items()):raise HTTPException(409,'Текущее состояние не совпало с неизменяемым основанием; изменения запрещены')


def append(db,user,row,body,action,message=None):
    snapshot={'thread_id':row.id,'version':row.version,'status':row.status,'safety_flag':row.safety_flag,'due_at':utc(row.due_at).isoformat() if row.due_at else None,'first_reply_at':utc(row.first_reply_at).isoformat() if row.first_reply_at else None,'draft':row.draft,'message':message,'sla':row.sla,'reason':getattr(body,'reason',None),'action':action,'externally_sent':False,'company_sla_verified':False}
    if max(len(canonical(snapshot).encode()),len(json.dumps(snapshot).encode()))>BYTES:raise HTTPException(422,'Основание превышает допустимый размер')
    previous=row.chain_hash or None
    proof=digest({'previous_hash':previous,'snapshot':snapshot})
    event=Event(id=str(uuid4()),tenant_id=user['tenant_id'],thread_id=row.id,version=row.version,action=action,actor=user['id'],idempotency_key=str(body.idempotency_key),request_hash=digest(body.model_dump(mode='json')),previous_hash=previous,fingerprint=proof,snapshot=snapshot)
    db.add(event);row.chain_hash=proof
    log(db,user,'buyer_conversation.'+action,{'id':row.id,'version':row.version,'safety_flag':row.safety_flag,'externally_sent':False})
    db.flush()
    return event


def escalate(db,user,row):
    for role in ('buyer','product_manager'):exception_task(db,user['tenant_id'],'buyer_conversation_safety',row.id+':'+role,'Проверить обращение о безопасности продукта',role)


def message(db,user,row,body,direction):
    existing=db.scalar(select(Message.id).where(Message.tenant_id==user['tenant_id'],Message.thread_id==row.id,Message.direction==direction,Message.source_id==body.source_id))
    if existing:raise HTTPException(409,'Сообщение этого источника уже зарегистрировано')
    if body.occurred_at<utc(row.received_at):raise HTTPException(422,'Реплика не может предшествовать началу обращения')
    result={'id':str(uuid4()),'direction':direction,'source_id':body.source_id,'source_ref':body.source_ref,'text':body.text,'occurred_at':body.occurred_at.isoformat()}
    db.add(Message(tenant_id=user['tenant_id'],thread_id=row.id,**{**result,'occurred_at':body.occurred_at}))
    return result


def receipt(db,user,event,unchanged=False):
    row=owned(db,user,event.thread_id)
    return {'id':row.id,'version':row.version,'status':row.status,'evidence_id':event.id,'evidence_version':event.version,'snapshot':event.snapshot,'immutable':True,'unchanged':unchanged,'externally_sent':False}


def create(db,user,body):
    rights(user,True);lease(db)
    found=db.scalar(select(Thread.id).where(Thread.tenant_id==user['tenant_id'],Thread.idempotency_key==str(body.idempotency_key)))
    if found:
        row=owned(db,user,found)
        if row.request_hash!=digest(body.model_dump(mode='json')):raise HTTPException(409,'Ключ использован для другого обращения')
        identity=db.scalar(select(Event.id).where(Event.tenant_id==user['tenant_id'],Event.thread_id==row.id,Event.version==1))
        return receipt(db,user,event_exact(db,user,identity),True)
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==body.sku_id)):raise HTTPException(404,'SKU не найден')
    if db.scalar(select(Thread.id).where(Thread.tenant_id==user['tenant_id'],Thread.channel==body.channel,Thread.kind==body.kind,Thread.source_id==body.source_id)):raise HTTPException(409,'Обращение этого источника уже существует')
    frozen=None;due=None
    if body.sla:
        frozen=body.sla.model_dump(mode='json')
        if body.sla.basis=='elapsed':due=body.received_at+timedelta(minutes=body.sla.minutes)
        else:
            captured=calendar(db,user['tenant_id'],True)
            if captured is None or captured['version']!=body.sla.calendar_version or captured['hash']!=body.sla.calendar_hash:raise HTTPException(409,'Календарь изменился; перечитайте основание SLA')
            frozen['calendar']=captured['config']
            try:due=calculate_deadline(captured['config'],body.received_at,body.sla.minutes)['due_at']
            except ValueError:raise HTTPException(422,'Срок выходит за поддерживаемый горизонт календаря') from None
    unsafe=any(word in body.text.casefold() for word in SAFETY)
    row=Thread(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=body.sku_id,channel=body.channel,kind=body.kind,source_id=body.source_id,source_ref=body.source_ref,idempotency_key=str(body.idempotency_key),request_hash=digest(body.model_dump(mode='json')),received_at=body.received_at,status='escalated' if unsafe else 'new',version=1,safety_flag=unsafe,draft=None,sla=frozen,due_at=due,chain_hash='')
    db.add(row);db.flush()
    incoming={'id':str(uuid4()),'direction':'incoming','source_id':body.source_id,'source_ref':body.source_ref,'text':body.text,'occurred_at':body.received_at.isoformat()}
    db.add(Message(tenant_id=user['tenant_id'],thread_id=row.id,**{**incoming,'occurred_at':body.received_at}))
    if unsafe:escalate(db,user,row)
    event=append(db,user,row,body,'created',incoming)
    return receipt(db,user,event)


def act(db,user,identity,body):
    rights(user,True);lease(db)
    replay=db.scalar(select(Event.id).where(Event.tenant_id==user['tenant_id'],Event.idempotency_key==str(body.idempotency_key)))
    if replay:
        event=event_exact(db,user,replay)
        if event.thread_id!=identity or event.request_hash!=digest(body.model_dump(mode='json')):raise HTTPException(409,'Ключ использован для другого действия')
        return receipt(db,user,event,True)
    row=owned(db,user,identity,True)
    if row.version!=body.version:raise HTTPException(409,'Обращение изменилось; перечитайте версию')
    event_exact(db,user,db.scalar(select(Event.id).where(Event.tenant_id==user['tenant_id'],Event.thread_id==row.id,Event.version==row.version)))
    if db.scalar(select(func.count()).select_from(Event).where(Event.tenant_id==user['tenant_id'],Event.thread_id==row.id))>=CAP:raise HTTPException(409,'Достигнут предел истории; требуется отдельный согласованный цикл')
    if row.status=='closed' and body.action!='reopened':raise HTTPException(409,'Сначала явно откройте обращение')
    if row.status!='closed' and body.action=='reopened':raise HTTPException(409,'Обращение уже открыто')
    changed=db.execute(update(Thread).where(Thread.id==row.id,Thread.tenant_id==user['tenant_id'],Thread.version==body.version).values(version=body.version+1,updated_at=now()),execution_options={'synchronize_session':False})
    if changed.rowcount!=1:raise HTTPException(409,'Версия изменилась')
    db.refresh(row);captured=None
    if body.action=='draft_saved':row.draft=body.draft;row.status='escalated' if row.safety_flag else 'draft'
    elif body.action in ('reply_recorded','buyer_message_recorded'):
        direction='outgoing' if body.action=='reply_recorded' else 'incoming'
        captured=message(db,user,row,body,direction)
        if direction=='outgoing':
            if row.first_reply_at is None:row.first_reply_at=body.occurred_at
            row.status='escalated' if row.safety_flag else 'internally_recorded'
        else:
            row.safety_flag=row.safety_flag or any(word in body.text.casefold() for word in SAFETY)
            row.status='escalated' if row.safety_flag else 'new'
    elif body.action=='escalated':row.status='escalated'
    elif body.action=='closed':row.status='closed'
    else:row.status='escalated' if row.safety_flag else 'new'
    if row.safety_flag or body.action=='escalated':escalate(db,user,row)
    return receipt(db,user,append(db,user,row,body,body.action,captured))
