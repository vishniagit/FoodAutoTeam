"""Explicit manual operational annotations. No authoritative master-data writes."""
from ..security import effective_roles
from datetime import datetime,date,timezone
from hashlib import sha256
import json
from uuid import UUID,uuid4
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictBool,StrictStr,field_validator
from sqlalchemy import select,update,case,cast,String,LargeBinary,func
from sqlalchemy.orm import load_only
from sqlalchemy.orm.attributes import set_committed_value
from ..models import SKU
from ..security import permissions
from ..sku_attribute_models import SKUAttribute as Attribute,SKUAttributeHistory as History

KEYS={
 'package_length_mm':{'label':'Длина упаковки, мм','value_type':'integer','owner_role':'product_manager','min':1,'max':100000},
 'package_width_mm':{'label':'Ширина упаковки, мм','value_type':'integer','owner_role':'product_manager','min':1,'max':100000},
 'package_height_mm':{'label':'Высота упаковки, мм','value_type':'integer','owner_role':'product_manager','min':1,'max':100000},
 'package_weight_g':{'label':'Масса брутто, г','value_type':'integer','owner_role':'product_manager','min':1,'max':100000000},
 'dispatch_lead_days':{'label':'Заявленный срок подготовки к отправке, дни','value_type':'integer','owner_role':'buyer','min':0,'max':365},
 'sale_pack_units':{'label':'Заявленное количество в продаваемом комплекте','value_type':'integer','owner_role':'marketplace_manager','min':1,'max':10000},
 'pallet_capacity_units':{'label':'Заявленная вместимость паллеты, единицы','value_type':'integer','owner_role':'logistician','min':1,'max':100000},
 'fragile_handling':{'label':'Пометка о бережном обращении','value_type':'boolean','owner_role':'logistician'},
 'handling_note':{'label':'Примечание по обращению с товаром','value_type':'text','owner_role':'logistician','max_length':500},
 'visual_brief':{'label':'Примечание для оформления','value_type':'text','owner_role':'designer','max_length':500},
 'positioning_note':{'label':'Примечание о позиционировании','value_type':'text','owner_role':'product_manager','max_length':500}}
SOURCES={'manual':'Ручная запись','company_register':'Реестр компании','supplier_document':'Документ поставщика','onec_export':'Ручная выгрузка 1С','wb_export':'Ручная выгрузка WB','ozon_export':'Ручная выгрузка Ozon'}
LIMITATIONS=['Операционные примечания: не заменяют поля SKU, пищевую спецификацию, BOM или данные ERP.',
 'Источник и значение заявлены пользователем, внешняя проверка не выполнена.',
 'Фиксированные роли владельцев являются временной политикой приложения, а не принятым RACI компании.']

def now():return datetime.now(timezone.utc)
def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
def digest(data):return sha256(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=2147483646)
    sku_version:StrictInt=Field(ge=1,le=2147483647)
    value:StrictInt|StrictBool|StrictStr
    owner_role:StrictStr=Field(min_length=1,max_length=40)
    source_kind:StrictStr=Field(min_length=1,max_length=40)
    source_ref:StrictStr=Field(min_length=3,max_length=200)
    effective_on:date
    idempotency_key:StrictStr

    @field_validator('source_ref')
    @classmethod
    def plain_reference(cls,value):
        value=value.strip()
        if len(value)<3 or any(ord(c)<32 for c in value) or any(s in value.lower() for s in ('://','www.','?','@','password','bearer','token','api_key','secret')):
            raise ValueError('Plain human reference required; URLs and credentials are unsupported')
        return value

    @field_validator('idempotency_key')
    @classmethod
    def uuid_key(cls,value):
        try:return str(UUID(value))
        except ValueError:raise ValueError('UUID request key required') from None

def definition(key):
    if key not in KEYS:raise HTTPException(404,'Неизвестное операционное поле')
    return KEYS[key]

def authorize(user,key):
    config=definition(key)
    if 'catalog.read' not in permissions(user) or not effective_roles(user) & {config['owner_role'],'head','admin'}:
        raise HTTPException(403,'Изменять поле может назначенная роль владельца или руководитель')

def owned_sku(db,user,identity,lock=False):
    query=select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==identity).options(load_only(SKU.id,SKU.tenant_id,SKU.code,SKU.name,SKU.version,SKU.status))
    if lock:query=query.with_for_update()
    row=db.scalar(query)
    if row is None:raise HTTPException(404,'Товар не найден')
    return row

def bytes_size(db,column):
    text=cast(column,String)
    return func.octet_length(text) if db.get_bind().dialect.name=='postgresql' else func.length(cast(text,LargeBinary))

def bounded_row(db,query,model,column,cap):
    columns=[item for item in model.__table__.columns if item.name!=column.key and not (model is Attribute and item.name=='source_ref')]
    query=query.options(load_only(*(getattr(model,item.key) for item in columns))).add_columns(case((bytes_size(db,column)<=cap,column),else_=None))
    if model is Attribute:query=query.add_columns(case((bytes_size(db,Attribute.source_ref)<=1024,Attribute.source_ref),else_=None))
    result=db.execute(query).first()
    if result is None:return None
    record,value=result[0],result[1]
    if value is None:raise HTTPException(409,'Размер сохранённого основания превышает предел чтения')
    set_committed_value(record,column.key,value)
    if model is Attribute:
        if result[2] is None:raise HTTPException(409,'Ссылка на основание превышает предел чтения')
        set_committed_value(record,'source_ref',result[2])
    return record

def history_row(db,query):return bounded_row(db,query,History,History.snapshot,16384)

def row(db,user,sku,key):
    record=bounded_row(db,select(Attribute).where(Attribute.tenant_id==user['tenant_id'],Attribute.sku_id==sku,Attribute.key==key),Attribute,Attribute.value,4096)
    if record is not None and (len(record.source_ref.encode())>1024 or len(record.source_ref)>200):raise HTTPException(409,'Ссылка на основание превышает предел чтения')
    return record

def fields(record):
    return {**{key:getattr(record,key) for key in ('key','version','sku_version','value','owner_role','source_kind','source_ref')},
        'effective_on':record.effective_on.isoformat(),'created_at':utc(record.created_at).isoformat(),'updated_at':utc(record.updated_at).isoformat()}

def present(record,sku):
    if record is None:raise ValueError('Use missing() with explicit key')
    return {**fields(record),'configured':True,'source_current':record.sku_version==sku.version,'externally_verified':False}

def missing(key):
    return {'key':key,'configured':False,'version':0,'sku_version':None,'value':None,'source_kind':None,'source_ref':None,'owner_role':None,
        'effective_on':None,'created_at':None,'updated_at':None,'source_current':None,'externally_verified':False}

def history_payload(record):
    return {'tenant_id':record.tenant_id,'sku_id':record.sku_id,'key':record.key,'version':record.version,'snapshot':record.snapshot,
        'previous_hash':record.previous_hash,'request_hash':record.request_hash,'id':record.id,'created_at':utc(record.created_at).isoformat()}

def history_present(record,sku):
    if digest(history_payload(record))!=record.fingerprint:raise HTTPException(409,'Целостность истории поля нарушена')
    return {'id':record.id,'sku_id':record.sku_id,**record.snapshot,'immutable':True,'fingerprint':record.fingerprint,
        'source_current':record.snapshot['sku_version']==sku.version,'externally_verified':False}

def save(db,user,sku_id,key,body):
    authorize(user,key);config=definition(key);value=body.value
    if body.owner_role!=config['owner_role'] or body.source_kind not in SOURCES:raise HTTPException(422,'Проверьте владельца и тип источника')
    if not date(2000,1,1)<=body.effective_on<=now().date():raise HTTPException(422,'Дата основания должна быть известной прошедшей или текущей датой')
    if config['value_type']=='integer' and (type(value) is not int or not config['min']<=value<=config['max']):raise HTTPException(422,'Требуется целое число в пределах поля')
    if config['value_type']=='boolean' and type(value) is not bool:raise HTTPException(422,'Требуется явное логическое значение')
    if config['value_type']=='text':
        if not isinstance(value,str) or not 3<=len(value.strip())<=500 or any(ord(c)<32 for c in value):raise HTTPException(422,'Требуется текст от 3 до 500 символов')
        value=value.strip()
    request_hash=digest({'actor':user['id'],'sku':sku_id,'key':key,'body':body.model_dump(mode='json')})
    original=history_row(db,select(History).where(History.tenant_id==user['tenant_id'],History.idempotency_key==body.idempotency_key))
    if original:
        if original.request_hash!=request_hash:raise HTTPException(409,'Ключ запроса уже использован с другими параметрами')
        sku=owned_sku(db,user,sku_id)
        current=row(db,user,sku_id,key)
        return {**history_present(original,sku),'source_current':original.snapshot['sku_version']==sku.version and current is not None and current.version==original.version,'unchanged':True}
    # SKU first, including initial creation: no-op CAS takes actual SQLite write
    # lease / PostgreSQL row lock before reading either SKU or attribute sources.
    result=db.execute(update(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id,SKU.version==body.sku_version)
        .values(version=SKU.version,updated_at=SKU.updated_at),execution_options={'synchronize_session':False})
    if result.rowcount!=1:
        owned_sku(db,user,sku_id);raise HTTPException(409,'Версия товара изменилась')
    sku=owned_sku(db,user,sku_id,True)
    if sku.status == 'archived': raise HTTPException(409,'Архивный товар нельзя изменять')
    original=history_row(db,select(History).where(History.tenant_id==user['tenant_id'],History.idempotency_key==body.idempotency_key))
    if original:
        if original.request_hash!=request_hash:raise HTTPException(409,'Ключ запроса уже использован с другими параметрами')
        current=row(db,user,sku_id,key)
        return {**history_present(original,sku),'source_current':original.snapshot['sku_version']==sku.version and current is not None and current.version==original.version,'unchanged':True}
    current=row(db,user,sku_id,key)
    if (current.version if current else 0)!=body.version:raise HTTPException(409,'Версия операционного поля изменилась')
    previous=history_row(db,select(History).where(History.tenant_id==user['tenant_id'],History.sku_id==sku_id,History.key==key).order_by(History.version.desc()).limit(1))
    if previous:
        history_present(previous,sku)
        if current is None or previous.version!=current.version or previous.snapshot!=fields(current):raise HTTPException(409,'Текущая запись расходится с историей')
    elif current is not None:raise HTTPException(409,'Нет неизменяемого основания текущей записи')
    at=now();values={'value':value,'owner_role':body.owner_role,'source_kind':body.source_kind,'source_ref':body.source_ref,
        'effective_on':body.effective_on,'sku_version':body.sku_version,'updated_at':at}
    if current:
        claimed=db.execute(update(Attribute).where(Attribute.tenant_id==user['tenant_id'],Attribute.id==current.id,Attribute.version==body.version)
            .values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if claimed.rowcount!=1:raise HTTPException(409,'Версия поля изменилась')
        db.refresh(current)
    else:
        current=Attribute(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,key=key,version=1,created_at=at,**values);db.add(current);db.flush()
    entry=History(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,key=key,version=current.version,
        sku_version=current.sku_version,owner_role=current.owner_role,source_kind=current.source_kind,effective_on=current.effective_on,
        idempotency_key=body.idempotency_key,request_hash=request_hash,previous_hash=previous.fingerprint if previous else None,snapshot=fields(current),created_at=at)
    entry.fingerprint=digest(history_payload(entry));db.add(entry);db.flush()
    return {**history_present(entry,sku),'configured':True,'unchanged':False}
