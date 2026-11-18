"""Manual bindings to actual core SKU fields. Never accepts replacement values."""
from ..security import effective_roles
from datetime import datetime,date,timezone
from hashlib import sha256
import json
from uuid import UUID,uuid4
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictStr,field_validator
from fastapi import HTTPException
from sqlalchemy import String,LargeBinary,case,cast,func,select,update,or_
from sqlalchemy.orm import load_only
from sqlalchemy.orm.attributes import set_committed_value
from ..models import SKU
from ..security import ROLES,permissions
from ..core_field_provenance_models import CoreFieldProvenance as Binding,CoreFieldHistory as History

KEYS={'code':('Артикул',64),'name':('Название',200),'category':('Категория',100),'brand':('Бренд',120),'ean':('EAN-13',13),'channels':('Площадки',4096)}
SOURCES={'manual':'Ручное основание','company_register':'Реестр компании','onec':'Ручное основание из 1С','wb':'Ручное основание WB','ozon':'Ручное основание Ozon','ym':'Основание Яндекс Маркета'}
OWNERS={key:value for key,value in ROLES.items() if key!='viewer'}
def now():return datetime.now(timezone.utc)
def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
def digest(data):return sha256(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def size(db,column):
    text=cast(column,String)
    return func.octet_length(text) if db.get_bind().dialect.name=='postgresql' else func.length(cast(text,LargeBinary))
def definition(key):
    if key not in KEYS:raise HTTPException(404,'Поле основного SKU не поддерживается')
    return KEYS[key]
def manager(user):return bool(effective_roles(user) & {'head','admin'})
def may_write(user,owner):return 'catalog.read' in permissions(user) and (manager(user) or owner is not None and owner in effective_roles(user))
def may_assign(user):return manager(user) and 'team.write' in permissions(user)

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=2147483646)
    sku_version:StrictInt=Field(ge=1,le=2147483647)
    field_value_hash:StrictStr=Field(pattern='^[0-9a-f]{64}$')
    owner_role:StrictStr|None
    source_system:StrictStr|None
    source_ref:StrictStr|None=Field(max_length=200)
    effective_on:date|None
    idempotency_key:StrictStr
    @field_validator('idempotency_key')
    @classmethod
    def key(cls,value):
        try:return str(UUID(value))
        except ValueError:raise ValueError('UUID required') from None
    @field_validator('source_ref')
    @classmethod
    def reference(cls,value):
        if value is None:return value
        value=value.strip()
        if len(value)<3 or any(ord(c)<32 for c in value) or any(token in value.casefold() for token in ('://','www.','?','@','password','bearer','token','api_key','secret')):raise ValueError('Plain reference without URLs or credentials required')
        return value

def valid_value(key,value):
    if key=='channels':return isinstance(value,list) and len(value)<=3 and all(type(v) is str and v in ('WB','Ozon','Яндекс Маркет') for v in value) and len(set(value))==len(value)
    return value is None and key=='ean' or isinstance(value,str) and len(value)<=KEYS[key][1]

def actual(db,user,sku_id,key):
    definition(key);column=getattr(SKU,key);valid=or_(column.is_(None),size(db,column)<=4096)
    result=db.execute(select(SKU.id,SKU.version,case((valid,column),else_=None).label('value'),valid.label('bounded')).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id)).mappings().first()
    if result is None:raise HTTPException(404,'Товар не найден')
    value=result['value'];available=bool(result['bounded']);reason=None
    if available:available=valid_value(key,value)
    if not available:value=None;reason='invalid_or_oversized_core_source'
    state='unavailable' if not available else 'missing' if value is None or value=='' else 'empty_list' if value==[] else 'present'
    return {'sku_id':result['id'],'sku_version':result['version'],'field_key':key,'actual_value':value,'field_state':state,
        'field_value_hash':digest({'field':key,'value':value}) if available else None,'missing_reason':reason}

def bounded_record(db,query,model,column,maximum):
    fields=[getattr(model,key.name) for key in model.__table__.columns if key.name!=column.key and not(model is Binding and key.name=='source_ref')]
    valid=or_(column.is_(None),size(db,column)<=maximum)
    query=query.options(load_only(*fields)).add_columns(case((valid,column),else_=None),valid)
    if model is Binding:
        ref_valid=or_(Binding.source_ref.is_(None),size(db,Binding.source_ref)<=1024)
        query=query.add_columns(case((ref_valid,Binding.source_ref),else_=None),ref_valid)
    result=db.execute(query).first()
    if result is None:return None
    if not result[2] or model is History and not isinstance(result[1],dict) or model is Binding and not result[4]:raise HTTPException(409,'Сохранённое основание превышает предел или повреждено')
    record=result[0];set_committed_value(record,column.key,result[1])
    if model is Binding:set_committed_value(record,'source_ref',result[3])
    return record
def binding(db,user,sku_id,key):
    record=bounded_record(db,select(Binding).where(Binding.tenant_id==user['tenant_id'],Binding.sku_id==sku_id,Binding.field_key==key),Binding,Binding.captured_value,4096)
    if record and (not valid_value(key,record.captured_value) or digest({'field':key,'value':record.captured_value})!=record.field_value_hash):raise HTTPException(409,'Значение в основании не соответствует поддержанному полю')
    return record
def history(db,query):return bounded_record(db,query,History,History.snapshot,16384)
def fields(record):
    return {**{key:getattr(record,key) for key in ('field_key','version','sku_version','field_value_hash','captured_value','owner_role','source_system','source_ref')},
        'captured_field_state':'missing' if record.captured_value is None or record.captured_value=='' else 'empty_list' if record.captured_value==[] else 'present',
        'effective_on':record.effective_on.isoformat() if record.effective_on else None,'created_at':utc(record.created_at).isoformat(),'updated_at':utc(record.updated_at).isoformat()}
def hash_payload(entry):
    return {**{key:getattr(entry,key) for key in ('id','tenant_id','sku_id','field_key','version','sku_version','field_value_hash','owner_role','source_system','request_hash','previous_hash','snapshot')},
        'effective_on':entry.effective_on.isoformat() if entry.effective_on else None,'created_at':utc(entry.created_at).isoformat()}
def statuses(snapshot,source,current_version):
    parent=snapshot['sku_version']==source['sku_version'];field=source['field_value_hash'] is not None and snapshot['field_value_hash']==source['field_value_hash']
    return {'parent_current':parent,'field_current':field,'source_current':parent and field and snapshot['version']==current_version,'externally_verified':False}
def exact_entry(db,user,entry):
    if digest(hash_payload(entry))!=entry.fingerprint:raise HTTPException(409,'Целостность истории происхождения нарушена')
    definition(entry.field_key)
    if entry.snapshot.get('field_key')!=entry.field_key or not valid_value(entry.field_key,entry.snapshot.get('captured_value')) or digest({'field':entry.field_key,'value':entry.snapshot.get('captured_value')})!=entry.field_value_hash:raise HTTPException(409,'История не соответствует фактическому полю')
    source=actual(db,user,entry.sku_id,entry.field_key)
    version=db.scalar(select(Binding.version).where(Binding.tenant_id==user['tenant_id'],Binding.sku_id==entry.sku_id,Binding.field_key==entry.field_key))
    return {'id':entry.id,'sku_id':entry.sku_id,**entry.snapshot,**statuses(entry.snapshot,source,version),'immutable':True,'fingerprint':entry.fingerprint}
def current(db,user,sku_id,key):
    source=actual(db,user,sku_id,key);record=binding(db,user,sku_id,key)
    if record:
        return {**source,'binding':{'id':record.id,'sku_id':sku_id,**fields(record),**statuses(fields(record),source,record.version),'configured':True,
            'may_update_source':may_write(user,record.owner_role),'may_assign_owner':may_assign(user)}}
    return {**source,'binding':{'id':None,'sku_id':sku_id,'field_key':key,'configured':False,'version':0,'owner_role':None,'source_system':None,
        'source_ref':None,'effective_on':None,'captured_value':None,'parent_current':None,'field_current':None,'source_current':None,'externally_verified':False,
        'may_update_source':may_write(user,None),'may_assign_owner':may_assign(user)}}

def save(db,user,sku_id,key,body):
    definition(key)
    if body.owner_role is not None and body.owner_role not in OWNERS:raise HTTPException(422,'Неизвестная роль владельца')
    if body.source_system is None:
        if body.source_ref is not None or body.effective_on is not None:raise HTTPException(422,'Неизвестный источник требует пустой ссылки и даты')
    elif body.source_system not in SOURCES or body.source_ref is None or body.effective_on is None or not date(2000,1,1)<=body.effective_on<=now().date():raise HTTPException(422,'Укажите известный источник, ссылку и прошедшую или текущую дату')
    request_hash=digest({'actor':user['id'],'sku':sku_id,'field':key,'body':body.model_dump(mode='json')})
    def original():return history(db,select(History).where(History.tenant_id==user['tenant_id'],History.idempotency_key==body.idempotency_key))
    def replay(entry):
        record=binding(db,user,sku_id,key)
        if not may_write(user,record.owner_role if record else None):raise HTTPException(403,'Нет права изменять источник этого поля')
        if entry.request_hash!=request_hash:raise HTTPException(409,'Ключ запроса уже использован с другими параметрами')
        if entry.snapshot.get('owner_assignment') and not may_assign(user):raise HTTPException(403,'Нет права повторить назначение владельца')
        return {**exact_entry(db,user,entry),'unchanged':True}
    entry=original()
    if entry:return replay(entry)
    claimed=db.execute(update(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id,SKU.version==body.sku_version)
        .values(version=SKU.version,updated_at=SKU.updated_at),execution_options={'synchronize_session':False})
    if claimed.rowcount!=1:actual(db,user,sku_id,key);raise HTTPException(409,'Версия SKU изменилась')
    entry=original()
    if entry:return replay(entry)
    source=actual(db,user,sku_id,key);record=binding(db,user,sku_id,key)
    owner=record.owner_role if record else None
    if not may_write(user,owner):raise HTTPException(403,'Источник меняет текущий владелец поля или руководитель')
    if body.owner_role!=owner and not may_assign(user):raise HTTPException(403,'Владельца назначает руководитель с team.write')
    if (record.version if record else 0)!=body.version or source['field_value_hash']!=body.field_value_hash:raise HTTPException(409,'Поле или версия происхождения изменились')
    if source['field_value_hash'] is None:raise HTTPException(409,'Нет допустимого текущего значения для привязки')
    previous=history(db,select(History).where(History.tenant_id==user['tenant_id'],History.sku_id==sku_id,History.field_key==key).order_by(History.version.desc()).limit(1))
    if previous:
        if digest(hash_payload(previous))!=previous.fingerprint or record is None or {key:previous.snapshot.get(key) for key in fields(record)}!=fields(record):raise HTTPException(409,'Текущая запись расходится с историей')
    elif record:raise HTTPException(409,'Нет неизменяемой истории текущего основания')
    at=now();values={'sku_version':source['sku_version'],'field_value_hash':source['field_value_hash'],'captured_value':source['actual_value'],
        'owner_role':body.owner_role,'source_system':body.source_system,'source_ref':body.source_ref,'effective_on':body.effective_on,'updated_at':at}
    if record:
        claim=db.execute(update(Binding).where(Binding.id==record.id,Binding.tenant_id==user['tenant_id'],Binding.version==body.version).values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if claim.rowcount!=1:raise HTTPException(409,'Основание изменилось')
        db.refresh(record)
    else:record=Binding(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,field_key=key,version=1,created_at=at,**values);db.add(record);db.flush()
    entry=History(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,field_key=key,version=record.version,sku_version=record.sku_version,
        field_value_hash=record.field_value_hash,owner_role=record.owner_role,source_system=record.source_system,effective_on=record.effective_on,
        idempotency_key=body.idempotency_key,request_hash=request_hash,previous_hash=previous.fingerprint if previous else None,snapshot={**fields(record),'owner_assignment':body.owner_role!=owner},created_at=at)
    entry.fingerprint=digest(hash_payload(entry));db.add(entry);db.flush();return {**exact_entry(db,user,entry),'unchanged':False}
