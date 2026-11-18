"""Manual declarations, frozen grounds, no physical stock mutation or commits."""
from ..security import effective_roles
from datetime import date,datetime,timezone
from hashlib import sha256
import json
from typing import Literal
from uuid import UUID,uuid4
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,StrictInt,StrictStr,StrictBool,Field,field_validator,model_validator
from sqlalchemy import select,update,cast,func,String,LargeBinary
from ..models import SKU
from ..security import permissions
from ..shipment_models import ShipmentPlan as Plan,ShipmentEvidence as Evidence
from zoneinfo import ZoneInfo
MAX_BYTES=16384
FIELDS=('id','sku_id','sku_version','version','channel','account_label','origin_label','destination_label','declared_slot','planned_on','planned_units','sent_units','accepted_units','accepted_final','cancelled','source_ref','source_note','task_id')
def now():return datetime.now(timezone.utc)
def digest(value):return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def size(db,column):return func.octet_length(cast(column,String)) if db.get_bind().dialect.name=='postgresql' else func.length(cast(cast(column,String),LargeBinary))
def authorize(user,write=False):
    if not {'catalog.read','procurement.read'}<=permissions(user):raise HTTPException(403,'Нет доступа к внутренним поставкам')
    if write and ('procurement.write' not in permissions(user) or not effective_roles(user)&{'logistician','head','admin'}):raise HTTPException(403,'Ручные факты поставки записывает логист или руководитель')
class Grounds(BaseModel):
    model_config=ConfigDict(extra='forbid')
    sku_version:StrictInt=Field(ge=1,le=2147483647)
    source_ref:StrictStr=Field(min_length=3,max_length=200)
    source_note:StrictStr=Field(min_length=3,max_length=2000)
    idempotency_key:UUID
    @field_validator('source_ref','source_note')
    @classmethod
    def plain(cls,value):
        if value!=value.strip() or any(ord(c)<32 for c in value):raise ValueError('Нужен простой текст без управляющих символов')
        if any(x in value.casefold() for x in ('://','www.','?','@','bearer','password','api_key','secret','token=')):raise ValueError('Не сохраняйте ссылки с учётными данными')
        return value
class PlanInput(Grounds):
    sku_id:StrictStr=Field(min_length=1,max_length=100)
    channel:Literal['WB','Ozon']
    account_label:StrictStr=Field(min_length=1,max_length=120)
    origin_label:StrictStr=Field(min_length=1,max_length=200)
    destination_label:StrictStr=Field(min_length=1,max_length=200)
    declared_slot:StrictStr|None=Field(default=None,min_length=1,max_length=200)
    planned_on:date
    planned_units:StrictInt=Field(ge=1,le=10000000)
    @field_validator('account_label','origin_label','destination_label','declared_slot')
    @classmethod
    def label(cls,value):return None if value is None else Grounds.plain(value)
    @field_validator('planned_on')
    @classmethod
    def day(cls,value):
        if not 2000<=value.year<=2100:raise ValueError('Дата вне поддерживаемого диапазона')
        return value
class ReviseInput(PlanInput):version:StrictInt=Field(ge=1,le=2147483646)
class FactInput(Grounds):
    version:StrictInt=Field(ge=1,le=2147483646)
    units:StrictInt=Field(ge=0,le=10000000)
    observed_on:date
    accepted_final:StrictBool=False
    acknowledge_historical_basis:StrictBool=False
    @field_validator('observed_on')
    @classmethod
    def day(cls,value):
        if not date(2000,1,1)<=value<=now().astimezone(ZoneInfo('Europe/Moscow')).date():raise ValueError('Ручной факт не может быть из будущего')
        return value
    @model_validator(mode='after')
    def positive(self):
        if self.units==0 and not self.accepted_final:raise ValueError('Нужно количество или явное окончание приёмки')
        return self
class CancelInput(Grounds):version:StrictInt=Field(ge=1,le=2147483646)
def data(row):return {k:getattr(row,k).isoformat() if isinstance(getattr(row,k),date) else getattr(row,k) for k in FIELDS}
def metadata(row):return {k:getattr(row,k) for k in ('id','sku_id','version','sku_version','channel','planned_on','planned_units','sent_units','accepted_units','accepted_final','cancelled','created_at')}|{'manual_declarations':True,'external_verified':False}
def sku(db,user,identity,expected=None,lock=False):
    if lock:
        changed=db.execute(update(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==identity,SKU.version==expected).values(version=SKU.version),execution_options={'synchronize_session':False})
        if changed.rowcount!=1:raise HTTPException(409,'Редакция SKU изменилась или недоступна')
    row=db.execute(select(SKU.id,SKU.code,SKU.name,SKU.version,SKU.status).where(SKU.tenant_id==user['tenant_id'],SKU.id==identity)).mappings().first()
    if row is None:raise HTTPException(404,'SKU не найден')
    return dict(row)
def owned(db,user,identity,lock=False):
    query=select(Plan).where(Plan.tenant_id==user['tenant_id'],Plan.id==identity,func.length(Plan.source_ref)<=200,func.length(Plan.source_note)<=2000,func.length(Plan.origin_label)<=200,func.length(Plan.destination_label)<=200,func.length(Plan.account_label)<=120).execution_options(populate_existing=True)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row is None:raise HTTPException(404,'План не найден или превышает предел')
    tail_id=db.scalar(select(Evidence.id).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==row.id,Evidence.version==row.version))
    if tail_id is None:raise HTTPException(409,'Основание текущей редакции отсутствует')
    tail=evidence(db,user,tail_id)
    if tail.fingerprint!=row.head_hash or tail.snapshot.get('plan')!=data(row):raise HTTPException(409,'Редакция плана отличается от сохранённого основания')
    return row
def evidence(db,user,identity):
    row=db.scalar(select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.id==identity,size(db,Evidence.snapshot)<=MAX_BYTES))
    if row is None:raise HTTPException(404,'Факт не найден или превышает предел')
    value={'plan':row.snapshot,'action':row.action,'version':row.version,'previous_hash':row.previous_hash}
    if not isinstance(row.snapshot,dict) or not isinstance(row.snapshot.get('plan'),dict) or row.snapshot['plan'].get('id')!=row.plan_id or row.snapshot['plan'].get('version')!=row.version:raise HTTPException(409,'Некорректное основание факта')
    if digest(value)!=row.fingerprint:raise HTTPException(409,'Целостность факта нарушена')
    if row.version>1:
        previous=db.execute(select(Evidence.fingerprint).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==row.plan_id,Evidence.version==row.version-1)).scalar_one_or_none()
        if previous!=row.previous_hash:raise HTTPException(409,'Предыдущий факт не подтверждён')
    return row
def present(db,user,row):
    current=owned(db,user,row.plan_id);source=sku(db,user,current.sku_id)
    return {'id':row.id,'plan_id':row.plan_id,'version':row.version,'action':row.action,'snapshot':row.snapshot,'created_at':row.created_at,'immutable':True,
        'source_current':source['version']==row.snapshot['plan']['sku_version'] and source['status']!='archived' and current.version==row.version,
        'basis':'manual_internal_declaration_not_marketplace_verification','external_writes':0,'physical_stock_changed':False}
def replay(db,user,key,request_hash):
    head=db.execute(select(Evidence.id,Evidence.request_hash).where(Evidence.tenant_id==user['tenant_id'],Evidence.idempotency_key==key)).first()
    if head is None:return None
    if head.request_hash!=request_hash:raise HTTPException(409,'UUID использован с другим содержимым')
    return evidence(db,user,head.id)
def append(db,user,row,action,body,source,request_hash):
    snapshot={'plan':data(row),'sku':source,'declaration':{k:body[k] for k in ('units','observed_on','accepted_final','acknowledge_historical_basis') if k in body},'source_ref':body['source_ref'],'source_note':body['source_note'],'basis':'manual_internal_declaration','marketplace_verified':False,'physical_stock_changed':False}
    if any(len(json.dumps(snapshot,ensure_ascii=ascii_mode).encode())>MAX_BYTES for ascii_mode in (True,False)):raise HTTPException(422,'Снимок превышает предел')
    prior=row.head_hash or None
    fact=Evidence(id=str(uuid4()),tenant_id=user['tenant_id'],plan_id=row.id,version=row.version,action=action,idempotency_key=body['idempotency_key'],request_hash=request_hash,
        previous_hash=prior,fingerprint=digest({'plan':snapshot,'action':action,'version':row.version,'previous_hash':prior}),actor_hash=digest({'tenant':user['tenant_id'],'actor':user.get('id')}),snapshot=snapshot,created_at=now())
    row.head_hash=fact.fingerprint;row.updated_at=now();db.add(fact);db.flush();return fact

def save(db,user,action,body,identity=None):
    authorize(user,True)
    if db.get_bind().dialect.name=='sqlite':db.execute(update(Plan).where(False).values(version=Plan.version))
    request_hash=digest({'action':action,'id':identity,'body':body});old=replay(db,user,body['idempotency_key'],request_hash)
    if old:return old,True
    if action=='create':
        source=sku(db,user,body['sku_id'],body['sku_version'],True)
        if source['status']=='archived':raise HTTPException(422,'Архивный SKU не используется для нового плана')
        row=Plan(id=str(uuid4()),tenant_id=user['tenant_id'],version=1,sent_units=0,accepted_units=0,accepted_final=False,cancelled=False,task_id=None,head_hash='',created_at=now(),updated_at=now(),**{k:date.fromisoformat(body[k]) if k=='planned_on' else body[k] for k in ('sku_id','sku_version','channel','account_label','origin_label','destination_label','declared_slot','planned_on','planned_units','source_ref','source_note')})
        old=replay(db,user,body['idempotency_key'],request_hash)
        if old:return old,True
        db.add(row)
    else:
        identity_row=db.execute(select(Plan.sku_id).where(Plan.tenant_id==user['tenant_id'],Plan.id==identity)).first()
        if identity_row is None:raise HTTPException(404,'План не найден')
        source=sku(db,user,identity_row.sku_id,body['sku_version'],True);row=owned(db,user,identity,True)
        old=replay(db,user,body['idempotency_key'],request_hash)
        if old:return old,True
        if row.version!=body['version']:raise HTTPException(409,'Редакция плана изменилась')
        if row.cancelled or row.accepted_final:raise HTTPException(409,'План отменён или приёмка завершена')
        source_current=source['version']==row.sku_version and source['status']!='archived'
        if action=='accepted':
            if not source_current and not body['acknowledge_historical_basis']:raise HTTPException(409,'Явно подтвердите историческое основание отправки')
            if row.sent_units<=0 or row.accepted_units+body['units']>row.sent_units:raise HTTPException(422,'Приёмка превышает заявленную отправку')
            row.accepted_units+=body['units'];row.accepted_final=body['accepted_final']
            if row.accepted_final and row.accepted_units<row.sent_units:
                from .operations import exception_task
                task=exception_task(db,user['tenant_id'],'shipment_declared_gap',row.id,f'Ручная итоговая приёмка: заявлено отправлено {row.sent_units}, заявлено принято {row.accepted_units}; сверить основания','logistician')
                db.flush();row.task_id=task.id
        elif action=='sent':
            if not source_current:raise HTTPException(409,'Перед отправкой обновите исходную редакцию плана')
            if body['accepted_final'] or body['units']<=0 or row.sent_units+body['units']>row.planned_units:raise HTTPException(422,'Количество отправки превышает план или некорректно')
            row.sent_units+=body['units']
        elif action=='revise':
            if row.sent_units or source['status']=='archived' or body['sku_id']!=row.sku_id:raise HTTPException(409,'План изменяется только до отправки и для того же SKU')
            for key in ('sku_version','channel','account_label','origin_label','destination_label','declared_slot','planned_units','source_ref','source_note'):setattr(row,key,body[key])
            row.planned_on=date.fromisoformat(body['planned_on'])
        elif action=='cancel':
            if row.sent_units:raise HTTPException(409,'Отправленный план нельзя отменить')
            row.cancelled=True
        else:raise HTTPException(422,'Неизвестное действие')
        row.version+=1
    return append(db,user,row,action,body,source,request_hash),False
