"""Explicit manual operational conditions, no commercial price or ERP precedence."""
from ..security import effective_roles
from datetime import date,datetime,timezone
from hashlib import sha256
import json
from typing import Literal
from uuid import UUID,uuid4,uuid5
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictStr,field_validator,model_validator
from sqlalchemy import select,update,cast,func,String,LargeBinary,case
from sqlalchemy.orm import load_only
from sqlalchemy.exc import DBAPIError
from ..models import SKU
from ..workspace_models import Supplier,Quote
from ..contract_models import SupplierContract
from ..supplier_sku_models import SupplierSKUCondition as Binding,SupplierSKUConditionHistory as History
from ..security import permissions
from zoneinfo import ZoneInfo

MAX_BYTES=16384
FIELDS=('id','sku_id','supplier_id','version','sku_version','supplier_version','assignment','state','lead_days','moq','pack_units','conditions','source_ref','effective_on','reference_kind','reference_id','reference_version','reference_hash')
def now():return datetime.now(timezone.utc)
def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
def digest(value):return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def authorize(user,write=False):
    if 'catalog.read' not in permissions(user) or not permissions(user)&{'suppliers.read','procurement.read'}:raise HTTPException(403,'Нет доступа к условиям поставщика для SKU')
    if write and ('suppliers.write' not in permissions(user) or not effective_roles(user)&{'buyer','head','admin'}):raise HTTPException(403,'Условия назначает закупщик или руководитель')
class Replacement(BaseModel):
    model_config=ConfigDict(extra='forbid')
    binding_id:StrictStr=Field(min_length=1,max_length=100)
    version:StrictInt=Field(ge=1,le=2147483646)
class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=2147483646)
    sku_version:StrictInt=Field(ge=1,le=2147483647)
    supplier_version:StrictInt=Field(ge=1,le=2147483647)
    assignment:Literal['primary','reserve','unassigned']
    state:Literal['active','suspended']
    lead_days:StrictInt|None=Field(default=None,ge=0,le=365)
    moq:StrictInt|None=Field(default=None,ge=1,le=10000000)
    pack_units:StrictInt|None=Field(default=None,ge=1,le=10000000)
    conditions:StrictStr=Field(default='',max_length=2000)
    source_ref:StrictStr=Field(min_length=3,max_length=200)
    effective_on:date
    reference_kind:Literal['contract','quote']|None=None
    reference_id:StrictStr|None=Field(default=None,min_length=1,max_length=100)
    reference_version:StrictInt|None=Field(default=None,ge=1,le=2147483647)
    reference_hash:StrictStr|None=Field(default=None,pattern='^[0-9a-f]{64}$')
    replace_primary:Replacement|None=None
    idempotency_key:UUID
    @field_validator('source_ref')
    @classmethod
    def plain(cls,value):
        if value!=value.strip() or any(ord(c)<32 for c in value):raise ValueError('Plain trimmed text required')
        if any(p in value.casefold() for p in ('://','www.','?','@','bearer','password','api_key','secret','token=')):raise ValueError('Plain operational reference without credentials required')
        return value
    @field_validator('conditions')
    @classmethod
    def condition_text(cls,value):
        if value!=value.strip() or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError('Plain operational conditions required')
        return value
    @field_validator('effective_on',mode='before')
    @classmethod
    def date_only(cls,value):
        if type(value) is date:return value
        if isinstance(value,str) and len(value)==10:
            try:return date.fromisoformat(value)
            except ValueError:pass
        raise ValueError('ISO date required')
    @model_validator(mode='after')
    def pairs(self):
        if bool(self.reference_kind)!=bool(self.reference_id) or bool(self.reference_kind)!=bool(self.reference_hash):raise ValueError('Reference kind/ID/hash supplied together')
        if (self.reference_kind=='contract')!=(self.reference_version is not None):raise ValueError('Only contract has required registered version; quote has no version')
        if self.replace_primary and (self.assignment!='primary' or self.state!='active'):raise ValueError('Replacement only for active primary assignment')
        return self

def parents(db,user,sku_id,supplier_id,body=None):
    tenant=user['tenant_id']
    if body:
        claimed=db.execute(update(SKU).where(SKU.tenant_id==tenant,SKU.id==sku_id,SKU.version==body.sku_version).values(version=SKU.version,updated_at=SKU.updated_at),execution_options={'synchronize_session':False})
        if claimed.rowcount!=1:
            if not db.scalar(select(SKU.id).where(SKU.tenant_id==tenant,SKU.id==sku_id)):raise HTTPException(404,'SKU не найден')
            raise HTTPException(409,'Версия SKU изменилась')
        claimed=db.execute(update(Supplier).where(Supplier.tenant_id==tenant,Supplier.id==supplier_id,Supplier.version==body.supplier_version).values(version=Supplier.version,updated_at=Supplier.updated_at),execution_options={'synchronize_session':False})
        if claimed.rowcount!=1:
            if not db.scalar(select(Supplier.id).where(Supplier.tenant_id==tenant,Supplier.id==supplier_id)):raise HTTPException(404,'Поставщик не найден')
            raise HTTPException(409,'Версия поставщика изменилась')
    sku=db.execute(select(SKU.id,SKU.code,SKU.name,SKU.version,SKU.status).where(SKU.tenant_id==tenant,SKU.id==sku_id)).mappings().first()
    supplier=db.execute(select(Supplier.id,Supplier.name,Supplier.version,Supplier.status).where(Supplier.tenant_id==tenant,Supplier.id==supplier_id)).mappings().first()
    if sku is None or supplier is None:raise HTTPException(404,'SKU или поставщик не найден')
    return dict(sku),dict(supplier)

def source_lock(db,query):
    # Legacy domains use both Supplier->SKU and SKU->Supplier. Never wait on
    # an inverse source while holding SKU: rollback the entire attempt instead.
    return _execute_source_lock(db,query.with_for_update(nowait=True))

def _execute_source_lock(db,statement,**kwargs):
    try:return db.execute(statement,**kwargs)
    except DBAPIError as error:
        if db.get_bind().dialect.name=='postgresql' and getattr(error.orig,'sqlstate',None)=='55P03':
            db.rollback()
            raise HTTPException(409,'Источник занят другим действием; перечитайте условия и повторите попытку') from None
        raise

def lock_sources(db,user,sku_id,supplier_id,body):
    # SKU serializes assignments; Supplier/Contract locks are nonblocking.
    tenant=user['tenant_id']
    claim=_execute_source_lock(db,update(SKU).where(SKU.tenant_id==tenant,SKU.id==sku_id,SKU.version==body.sku_version).values(version=SKU.version,updated_at=SKU.updated_at),execution_options={'synchronize_session':False})
    if claim.rowcount!=1:
        if not db.scalar(select(SKU.id).where(SKU.tenant_id==tenant,SKU.id==sku_id)):raise HTTPException(404,'SKU не найден')
        raise HTTPException(409,'Версия SKU изменилась')
    old=db.execute(select(Binding.id,Binding.supplier_id).where(Binding.tenant_id==tenant,Binding.sku_id==sku_id,Binding.assignment=='primary',Binding.state=='active')).first()
    ids={supplier_id}
    if old:ids.add(old.supplier_id)
    for identity in sorted(ids):
        row=source_lock(db,select(Supplier.id,Supplier.version).where(Supplier.tenant_id==tenant,Supplier.id==identity)).first()
        if row is None:raise HTTPException(404,'Поставщик не найден')
        if identity==supplier_id and row.version!=body.supplier_version:raise HTTPException(409,'Версия поставщика изменилась')

def reference(db,user,kind,identity,supplier_id,sku_id,lock=False):
    if kind is None:return None
    if kind=='contract':
        query=select(SupplierContract.id,SupplierContract.supplier_id,SupplierContract.version,SupplierContract.status).where(SupplierContract.tenant_id==user['tenant_id'],SupplierContract.id==identity)
    else:query=select(Quote.id,Quote.supplier_id,Quote.sku_id).where(Quote.tenant_id==user['tenant_id'],Quote.id==identity)
    row=(source_lock(db,query) if lock else db.execute(query)).mappings().first()
    if row is None:raise HTTPException(404,'Основание не найдено')
    if row['supplier_id']!=supplier_id or kind=='quote' and row['sku_id']!=sku_id:raise HTTPException(422,'Основание относится к другому поставщику или SKU')
    return dict(row)

def owned(db,user,identity):
    row=db.scalar(select(Binding).where(Binding.tenant_id==user['tenant_id'],Binding.id==identity,func.length(Binding.conditions)<=2000,func.length(Binding.source_ref)<=200).execution_options(populate_existing=True))
    if row is None:raise HTTPException(404,'Связь не найдена или источник недопустим')
    return row
def data(row):return {key:(str(getattr(row,key)) if key=='effective_on' else getattr(row,key)) for key in FIELDS}
def payload(row):return {'binding_id':row.binding_id,'version':row.version,'action':row.action,'sku_id':row.sku_id,'supplier_id':row.supplier_id,'request_hash':row.request_hash,'previous_hash':row.previous_hash,'actor_hash':row.actor_hash,'snapshot':row.snapshot,'created_at':utc(row.created_at).isoformat()}
def bounded(db,query):
    value=cast(History.snapshot,String);size=func.octet_length(value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(value,LargeBinary))
    raw=db.execute(query.with_only_columns(History.id,case((size<=MAX_BYTES,History.snapshot),else_=None).label('bounded'))).first()
    if raw is None:return None
    if not isinstance(raw.bounded,dict):raise HTTPException(409,'Основание истории превышает предел или недоступно')
    row=db.scalar(query.options(load_only(History.id,History.tenant_id,History.binding_id,History.sku_id,History.supplier_id,History.version,History.action,History.idempotency_key,History.request_hash,History.previous_hash,History.fingerprint,History.actor_hash,History.created_at,raiseload=True)))
    from sqlalchemy.orm.attributes import set_committed_value
    set_committed_value(row,'snapshot',raw.bounded)
    if digest(payload(row))!=row.fingerprint:raise HTTPException(409,'Целостность истории нарушена')
    return row
def latest(db,user,row):
    entry=bounded(db,select(History).where(History.tenant_id==user['tenant_id'],History.binding_id==row.id,History.version==row.version))
    if entry is None or entry.fingerprint!=row.head_hash or entry.snapshot.get('binding')!=data(row):raise HTTPException(409,'Текущие условия не совпадают с историей')
    check_chain_link(db,user,entry)
    return entry
def check_chain_link(db,user,row):
    if row.version==1:
        if row.previous_hash is not None:raise HTTPException(409,'Начало истории повреждено')
    else:
        previous=bounded(db,select(History).where(History.tenant_id==user['tenant_id'],History.binding_id==row.binding_id,History.version==row.version-1))
        if previous is None or previous.fingerprint!=row.previous_hash:raise HTTPException(409,'Предыдущее основание отсутствует или повреждено')
def current(db,user,row):
    try:
        sku,supplier=parents(db,user,row.sku_id,row.supplier_id)
        ref=reference(db,user,row.reference_kind,row.reference_id,row.supplier_id,row.sku_id)
        return sku['version']==row.sku_version and supplier['version']==row.supplier_version and (digest(ref)==row.reference_hash if ref is not None else row.reference_hash is None)
    except HTTPException as error:
        if error.status_code not in (404,422):raise
        return False
def present(db,user,row):
    latest(db,user,row)
    return {**data(row),'source_current':current(db,user,row),'created_at':utc(row.created_at).isoformat(),'updated_at':utc(row.updated_at).isoformat(),'conditions_basis':'manual_sku_specific_not_supplier_defaults','external_verified':False,'legal_approval':False}
def evidence(db,user,row):
    check_chain_link(db,user,row)
    binding=owned(db,user,row.binding_id)
    return {'id':row.id,'binding_id':row.binding_id,'sku_id':row.sku_id,'supplier_id':row.supplier_id,'version':row.version,'action':row.action,'snapshot':row.snapshot,'created_at':utc(row.created_at).isoformat(),'immutable':True,'source_current':binding.version==row.version and current(db,user,binding),'external_verified':False,'legal_approval':False}
def append(db,user,row,action,key,request_hash,previous,sku,supplier,replaced_id=None):
    snapshot={'binding':data(row),'sku':sku,'supplier':supplier,'replaced_history_id':replaced_id,'conditions_basis':'manual_sku_specific_not_supplier_defaults','external_verified':False,'legal_approval':False}
    if max(len(json.dumps(snapshot,ensure_ascii=False).encode()),len(json.dumps(snapshot,ensure_ascii=True).encode()))>MAX_BYTES:raise HTTPException(422,'Основание условий превышает 16 КиБ')
    entry=History(id=str(uuid4()),tenant_id=user['tenant_id'],binding_id=row.id,sku_id=row.sku_id,supplier_id=row.supplier_id,version=row.version,action=action,idempotency_key=key,request_hash=request_hash,previous_hash=previous,actor_hash=digest({'tenant':user['tenant_id'],'actor':user['id']}),snapshot=snapshot,created_at=now(),fingerprint='pending')
    entry.fingerprint=digest(payload(entry));row.head_hash=entry.fingerprint;db.add(entry);db.flush();return entry
def save(db,user,sku_id,supplier_id,body):
    authorize(user,True)
    request_hash=digest({'actor':user['id'],'sku_id':sku_id,'supplier_id':supplier_id,'body':body.model_dump(mode='json')})
    replay=bounded(db,select(History).where(History.tenant_id==user['tenant_id'],History.idempotency_key==str(body.idempotency_key)))
    if replay:
        if replay.request_hash!=request_hash or replay.sku_id!=sku_id or replay.supplier_id!=supplier_id:raise HTTPException(409,'Ключ использован с другими условиями')
        return {**evidence(db,user,replay),'unchanged':True}
    if not date(2000,1,1)<=body.effective_on<=now().astimezone(ZoneInfo('Europe/Moscow')).date():raise HTTPException(422,'Дата источника не может быть будущей')
    lock_sources(db,user,sku_id,supplier_id,body)
    sku,supplier=parents(db,user,sku_id,supplier_id,body)
    if sku['status']=='archived' or supplier['status']=='blocked':raise HTTPException(422,'Архивный SKU или заблокированный поставщик не назначаются')
    ref=reference(db,user,body.reference_kind,body.reference_id,supplier_id,sku_id,True)
    if ref is not None and (digest(ref)!=body.reference_hash or body.reference_kind=='contract' and ref['version']!=body.reference_version):raise HTTPException(409,'Основание договора или КП изменилось')
    row=db.scalar(select(Binding).where(Binding.tenant_id==user['tenant_id'],Binding.sku_id==sku_id,Binding.supplier_id==supplier_id).with_for_update().execution_options(populate_existing=True))
    previous=None
    if row:
        if row.version!=body.version:raise HTTPException(409,'Версия условий изменилась')
        previous=latest(db,user,row).fingerprint
    elif body.version!=0:raise HTTPException(409,'Новая связь требует версии 0')
    primary=db.scalar(select(Binding).where(Binding.tenant_id==user['tenant_id'],Binding.sku_id==sku_id,Binding.assignment=='primary',Binding.state=='active').with_for_update())
    replaced=None
    replacing=body.assignment=='primary' and body.state=='active' and primary is not None and (row is None or primary.id!=row.id)
    if replacing:
        if body.replace_primary is None or body.replace_primary.binding_id!=primary.id or body.replace_primary.version!=primary.version:raise HTTPException(409,'Нужна текущая версия прежнего основного поставщика')
        prior=latest(db,user,primary).fingerprint
        claimed=db.execute(update(Binding).where(Binding.tenant_id==user['tenant_id'],Binding.id==primary.id,Binding.version==body.replace_primary.version).values(assignment='reserve',version=Binding.version+1,updated_at=now()),execution_options={'synchronize_session':False})
        if claimed.rowcount!=1:raise HTTPException(409,'Прежний основной поставщик изменился')
        db.refresh(primary)
        old_sku,old_supplier=parents(db,user,primary.sku_id,primary.supplier_id)
        replaced=append(db,user,primary,'primary_replaced',str(uuid5(body.idempotency_key,'demoted:'+primary.id)),request_hash,prior,old_sku,old_supplier)
    elif body.replace_primary is not None:raise HTTPException(409,'Прежний основной поставщик не совпал')
    values=body.model_dump(exclude={'version','replace_primary','idempotency_key','reference_hash'})
    if row is None:
        row=Binding(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,supplier_id=supplier_id,version=1,head_hash='pending',created_at=now(),updated_at=now(),reference_hash=body.reference_hash,**values);db.add(row)
    else:
        claimed=db.execute(update(Binding).where(Binding.tenant_id==user['tenant_id'],Binding.id==row.id,Binding.version==body.version).values(version=Binding.version+1),execution_options={'synchronize_session':False})
        if claimed.rowcount!=1:raise HTTPException(409,'Условия изменены одновременно')
        db.refresh(row)
        for key,value in values.items():setattr(row,key,value)
        row.reference_hash=body.reference_hash;row.updated_at=now()
    db.flush();entry=append(db,user,row,'conditions',str(body.idempotency_key),request_hash,previous,sku,supplier,replaced.id if replaced else None)
    return {**evidence(db,user,entry),'unchanged':False}
