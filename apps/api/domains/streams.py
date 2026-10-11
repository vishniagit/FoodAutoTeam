import hashlib,json,re
from datetime import date,datetime
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from sqlalchemy import select,update
from sqlalchemy.exc import IntegrityError
from ..stream_models import StreamDefinition,StreamCheckpoint,StreamReprocessRequest
from ..workspace_models import ImportBatch
from ..models import now
from ..security import actor,db_session,permissions
from ..services.operations import owned,claim,exception_task,resolve_task
from ..services.audit import log
from ..services.streams import TEMPLATES,access,account,validate_import_stream,clean_reference,batch_meta,linked_batch,require_period,verify_import,utc

router=APIRouter(prefix='/streams',tags=['streams'])


class StreamInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    template_key:str
    account_scope:str='local'
    name:str=Field(min_length=3,max_length=200)
    import_stream:str|None=Field(default=None,max_length=200)
    active:bool=True
    interval_minutes:int=Field(default=1440,ge=5,le=10080,strict=True)

    @field_validator('name')
    @classmethod
    def name_ref(cls,value):return clean_reference(value)

    @field_validator('import_stream')
    @classmethod
    def strip_stream(cls,value):return value.strip() if value else None


class StreamUpdate(StreamInput):
    version:int=Field(ge=1,strict=True)


class CheckpointInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    cursor_kind:Literal['page','offset','date','batch']
    cursor_value:str=Field(min_length=1,max_length=100)
    declared_as_of:datetime
    source_ref:str=Field(min_length=3,max_length=1000)
    reset:bool=False

    @model_validator(mode='after')
    def valid(self):
        self.source_ref=clean_reference(self.source_ref)
        if self.declared_as_of.tzinfo is None or self.declared_as_of.utcoffset() is None:raise ValueError('Укажите часовой пояс')
        self.declared_as_of=utc(self.declared_as_of)
        if self.declared_as_of>now():raise ValueError('Отметка не может быть из будущего')
        if self.cursor_kind in {'page','offset'}:
            if not re.fullmatch(r'\d{1,12}',self.cursor_value):raise ValueError('Для страницы/смещения нужен неотрицательный номер до 12 цифр')
            self.cursor_value=str(int(self.cursor_value))
        elif self.cursor_kind=='date':
            parsed=date.fromisoformat(self.cursor_value)
            if parsed>self.declared_as_of.date():raise ValueError('Дата курсора не может быть позже подтверждённой даты источника')
            self.cursor_value=parsed.isoformat()
        elif not re.fullmatch(r'[a-fA-F0-9-]{36}',self.cursor_value):raise ValueError('Для импорта нужен его UUID')
        if self.reset and len(self.source_ref)<10:raise ValueError('Для сброса укажите подробное основание (от 10 символов)')
        return self


class ReprocessInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    batch_id:str
    start:date|None=None
    end:date|None=None
    reason:str=Field(min_length=3,max_length=2000)
    idempotency_key:str=Field(min_length=8,max_length=100,pattern=r'^[a-zA-Z0-9_-]+$')

    @model_validator(mode='after')
    def valid(self):
        self.reason=clean_reference(self.reason)
        if (self.start is None)!=(self.end is None):raise ValueError('Укажите обе границы периода')
        if self.start and (self.start>self.end or (self.end-self.start).days>366):raise ValueError('Период не должен превышать 367 дней')
        return self


class RequestAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    action:Literal['cancel','verify']
    evidence_batch_id:str|None=None


def locked_stream(db,user,identity,write=False):
    row=owned(db,StreamDefinition,identity,user['tenant_id']);access(user,row.template_key,write)
    account(db,user,row.template_key,row.account_scope)
    return row


def presentation(db,user,row):
    linked=account(db,user,row.template_key,row.account_scope)
    return {**{key:getattr(row,key) for key in ('id','template_key','account_scope','name','import_stream','active','interval_minutes','version','checkpoint_version','checkpoint')},
        'account_name':linked.name if linked else 'Локальный импорт','system':TEMPLATES[row.template_key]['system'],
        'financial':TEMPLATES[row.template_key]['financial'],'connected':False,'executor_state':'manual_only',
        'schedule_policy':'metadata_only','can_manage':'integrations.write' in permissions(user)}


def request_dict(row):
    return {key:getattr(row,key) for key in ('id','stream_id','start','end','reason','requester','stream_snapshot','batch_baseline','status','version','evidence','created_at')}


@router.get('/templates')
def templates(user=Depends(actor)):
    if 'integrations.read' not in permissions(user):raise HTTPException(403)
    return [{'key':key,**spec,'connected':False} for key,spec in TEMPLATES.items() if not spec['financial'] or 'finance.read' in permissions(user)]


@router.get('/reprocess-requests')
def requests(response:Response,user=Depends(actor),db=Depends(db_session)):
    if 'integrations.read' not in permissions(user):raise HTTPException(403)
    visible={row.id for row in db.scalars(select(StreamDefinition).where(StreamDefinition.tenant_id==user['tenant_id'])) if not TEMPLATES[row.template_key]['financial'] or 'finance.read' in permissions(user)}
    response.headers['Cache-Control']='no-store'
    return [request_dict(row) for row in db.scalars(select(StreamReprocessRequest).where(StreamReprocessRequest.tenant_id==user['tenant_id'],StreamReprocessRequest.stream_id.in_(visible)).order_by(StreamReprocessRequest.created_at.desc()))]


@router.patch('/reprocess-requests/{identity}')
def request_action(identity:str,body:RequestAction,user=Depends(actor),db=Depends(db_session)):
    initial=db.scalar(select(StreamReprocessRequest).where(StreamReprocessRequest.id==identity,StreamReprocessRequest.tenant_id==user['tenant_id']))
    if not initial:raise HTTPException(404)
    stream=locked_stream(db,user,initial.stream_id,write=True)
    row=owned(db,StreamReprocessRequest,identity,user['tenant_id'])
    if row.status!='pending':raise HTTPException(422,'Запрос уже закрыт')
    if row.version!=body.version:raise HTTPException(409,'Запрос уже изменился')
    if body.action=='verify':
        if not body.evidence_batch_id:raise HTTPException(422,'Укажите новую ревизию исходного импорта')
        evidence=verify_import(db,user,stream,row,body.evidence_batch_id)
    else:
        if body.evidence_batch_id:raise HTTPException(422,'Для отмены не нужен импорт')
        evidence={}
    claim(db,row,body.version);row.status='verified' if body.action=='verify' else 'cancelled';row.evidence=evidence
    resolve_task(db,user['tenant_id'],'stream_reprocess',row.id)
    log(db,user,'stream.reprocess_'+row.status,{'id':row.id,'stream_id':stream.id,'version':row.version,'batch_id':evidence.get('id')})
    db.commit();return request_dict(row)


@router.get('')
def streams(response:Response,user=Depends(actor),db=Depends(db_session)):
    if 'integrations.read' not in permissions(user):raise HTTPException(403)
    response.headers['Cache-Control']='no-store'
    return [presentation(db,user,row) for row in db.scalars(select(StreamDefinition).where(StreamDefinition.tenant_id==user['tenant_id']).order_by(StreamDefinition.created_at)) if not TEMPLATES[row.template_key]['financial'] or 'finance.read' in permissions(user)]


@router.post('',status_code=201)
def create(body:StreamInput,user=Depends(actor),db=Depends(db_session)):
    access(user,body.template_key,write=True);linked=account(db,user,body.template_key,body.account_scope);validate_import_stream(body.template_key,body.import_stream,linked)
    row=StreamDefinition(tenant_id=user['tenant_id'],**body.model_dump());db.add(row)
    try:
        db.flush();log(db,user,'stream.registered',{'id':row.id,'template_key':row.template_key,'account_scope':row.account_scope});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Этот поток кабинета уже зарегистрирован')
    return presentation(db,user,row)


@router.put('/{identity}')
def edit(identity:str,body:StreamUpdate,user=Depends(actor),db=Depends(db_session)):
    row=locked_stream(db,user,identity,write=True)
    if (body.template_key,body.account_scope)!=(row.template_key,row.account_scope):raise HTTPException(422,'Тип и кабинет потока неизменяемы')
    validate_import_stream(row.template_key,body.import_stream,account(db,user,row.template_key,row.account_scope))
    claim(db,row,body.version)
    for key,value in body.model_dump(exclude={'version'}).items():setattr(row,key,value)
    log(db,user,'stream.configured',{'id':row.id,'version':row.version,'active':row.active,'interval_minutes':row.interval_minutes})
    db.commit();return presentation(db,user,row)


@router.get('/{identity}/batches')
def batches(identity:str,user=Depends(actor),db=Depends(db_session)):
    row=locked_stream(db,user,identity)
    if not row.import_stream:return []
    return [batch_meta(batch) for batch in db.scalars(select(ImportBatch).where(ImportBatch.tenant_id==user['tenant_id'],ImportBatch.stream==row.import_stream).order_by(ImportBatch.updated_at.desc()))]


@router.get('/{identity}/checkpoints')
def checkpoints(identity:str,user=Depends(actor),db=Depends(db_session)):
    locked_stream(db,user,identity)
    return [{'version':row.version,'actor':row.actor,'position':row.position,'created_at':row.created_at} for row in db.scalars(select(StreamCheckpoint).where(StreamCheckpoint.tenant_id==user['tenant_id'],StreamCheckpoint.stream_id==identity).order_by(StreamCheckpoint.version))]


@router.put('/{identity}/checkpoint')
def checkpoint(identity:str,body:CheckpointInput,user=Depends(actor),db=Depends(db_session)):
    row=locked_stream(db,user,identity,write=True)
    if not row.active:raise HTTPException(422,'Запись потока выключена')
    if row.checkpoint_version!=body.version:raise HTTPException(409,'Контрольная точка уже изменилась')
    if body.cursor_kind=='batch':linked_batch(db,user,row,body.cursor_value)
    previous=row.checkpoint
    backwards=False
    if previous:
        backwards=previous['cursor_kind']!=body.cursor_kind or utc(datetime.fromisoformat(previous['declared_as_of']))>body.declared_as_of
        if body.cursor_kind==previous['cursor_kind'] and body.cursor_kind in {'page','offset','date'}:
            old=previous['cursor_value'];new=body.cursor_value
            backwards=backwards or (int(new)<int(old) if body.cursor_kind!='date' else new<old)
    if backwards and not body.reset:raise HTTPException(422,'Движение назад или смена курсора требует явного сброса с основанием')
    data=body.model_dump(mode='json',exclude={'version'});data['config_version']=row.version
    changed=db.execute(update(StreamDefinition).where(StreamDefinition.id==row.id,StreamDefinition.tenant_id==user['tenant_id'],StreamDefinition.checkpoint_version==body.version).values(checkpoint_version=body.version+1,checkpoint=data),execution_options={'synchronize_session':False})
    if not changed.rowcount:raise HTTPException(409,'Контрольная точка уже изменилась')
    db.add(StreamCheckpoint(tenant_id=user['tenant_id'],stream_id=row.id,version=body.version+1,actor=user['id'],position=data))
    log(db,user,'stream.checkpoint_recorded',{'stream_id':row.id,'version':body.version+1,'cursor_kind':body.cursor_kind,'reset':body.reset})
    db.commit();db.refresh(row);return presentation(db,user,row)


@router.post('/{identity}/reprocess',status_code=201)
def request_reprocess(identity:str,body:ReprocessInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    stream=locked_stream(db,user,identity,write=True)
    digest=hashlib.sha256(json.dumps({'stream_id':identity,**body.model_dump(mode='json')},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    previous=db.scalar(select(StreamReprocessRequest).where(StreamReprocessRequest.tenant_id==user['tenant_id'],StreamReprocessRequest.idempotency_key==body.idempotency_key))
    if previous:
        if previous.request_hash!=digest:raise HTTPException(409,'Ключ запроса уже использован с другими параметрами')
        response.status_code=200;return request_dict(previous)
    if not stream.active:raise HTTPException(422,'Запись потока выключена')
    if stream.version!=body.version:raise HTTPException(409,'Настройки потока изменились')
    baseline=linked_batch(db,user,stream,body.batch_id,lock=True)
    require_period(baseline,body.start,body.end,TEMPLATES[stream.template_key]['financial'])
    snapshot={key:getattr(stream,key) for key in ('id','template_key','account_scope','import_stream','version','checkpoint_version','checkpoint')}
    row=StreamReprocessRequest(tenant_id=user['tenant_id'],stream_id=identity,idempotency_key=body.idempotency_key,request_hash=digest,
        start=body.start,end=body.end,reason=body.reason,requester=user['id'],stream_snapshot=snapshot,batch_baseline=batch_meta(baseline))
    db.add(row)
    try:
        db.flush();exception_task(db,user['tenant_id'],'stream_reprocess',row.id,'Повторно загрузить источник: '+stream.name,'admin')
        log(db,user,'stream.reprocess_requested',{'id':row.id,'stream_id':identity,'baseline_batch_id':baseline.id,'baseline_revision':baseline.revision});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Запрос уже создан; обновите очередь')
    return request_dict(row)
