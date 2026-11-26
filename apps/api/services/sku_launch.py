"""Authored internal launch requests; never external code registration/activation."""
from . import product_policy_defaults
from ..security import effective_roles
from uuid import UUID,uuid4
import hashlib
import json
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,field_validator
from sqlalchemy import LargeBinary,String,case,cast,func,select,update
from sqlalchemy.exc import IntegrityError
from ..domains.catalog import ProductInput
from ..models import SKU,Task,now
from ..workspace_models import Idea
from ..sku_launch_models import SKULaunchRequest as Request,SKULaunchEvidence as Evidence
from ..security import permissions
from .audit import log
from .pagination import utc
from .catalog_code_reservation import guard_codes,lock_codes,writer_lease

MAX_BYTES=65536


class AuthoredProduct(ProductInput):
    model_config=ConfigDict(extra='forbid')
    @field_validator('price','cost',mode='before')
    @classmethod
    def exact_money(cls,value):
        if isinstance(value,(bool,float)):raise ValueError('Денежные значения задаются точными десятичными строками')
        return value
    @field_validator('stock',mode='before')
    @classmethod
    def initial_stock(cls,value):
        if type(value) is not int or value!=0:raise ValueError('Создаётся только черновик с начальным учётным остатком 0')
        return value


class Create(BaseModel):
    model_config=ConfigDict(extra='forbid')
    idea_id:str=Field(min_length=1,max_length=100)
    idea_version:StrictInt=Field(ge=1)
    product:AuthoredProduct
    source_note:str=Field(min_length=3,max_length=2000)
    price_source_ref:str=Field(min_length=3,max_length=500)
    cost_source_ref:str=Field(min_length=3,max_length=500)
    idempotency_key:UUID
    @field_validator('source_note','price_source_ref','cost_source_ref')
    @classmethod
    def manual_source(cls,value):
        value=value.strip()
        if len(value)<3 or any(ord(c)<32 for c in value):raise ValueError('Укажите текстовый источник без управляющих символов')
        return value


class Action(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=1)
    action:Literal['approve','reject','create_draft']
    reason:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID
    @field_validator('reason')
    @classmethod
    def meaningful(cls,value):
        if len(value.strip())<3 or any(ord(c)<32 for c in value):raise ValueError('Укажите причину внутреннего действия')
        return value.strip()


def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def digest(value):return hashlib.sha256(encoded(value)).hexdigest()


def authorize(user,write=False):
    rights=permissions(user)
    if not {'catalog.read','ideas.read'}<=rights:raise HTTPException(403,'Нет доступа к заявкам SKU')
    if write and ('catalog.write' not in rights or not effective_roles(user)&{'product_manager','head','admin'}):
        raise HTTPException(403,'Заявку ведёт продакт-менеджер или руководитель с доступом к каталогу')


def lease(db):
    writer_lease(db)


def byte_length(db,column):
    value=cast(column,String)
    return func.octet_length(value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(value,LargeBinary))


def idea_source(db,user,identity,lock=False):
    query=select(Idea.id,*(case((func.length(getattr(Idea,key))<=limit,getattr(Idea,key)),else_=None).label(key) for key,limit in [('title',200),('concept',4000),('reason',2000)]),Idea.status,Idea.version).where(Idea.tenant_id==user['tenant_id'],Idea.id==identity)
    if lock:query=query.with_for_update()
    row=db.execute(query).mappings().first()
    if row is None:raise HTTPException(404,'Идея не найдена')
    value=dict(row)
    if any(not isinstance(value[key],str) or len(value[key])>limit for key,limit in [('title',200),('concept',4000),('reason',2000)]):
        raise HTTPException(422,'Основание идеи некорректно')
    return value


def owned(db,user,identity,lock=False):
    query=select(Request).where(Request.tenant_id==user['tenant_id'],Request.id==identity,byte_length(db,Request.grounds)+byte_length(db,Request.product)<=MAX_BYTES)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    if row is None:
        if db.scalar(select(Request.id).where(Request.tenant_id==user['tenant_id'],Request.id==identity)):
            raise HTTPException(409,'Сохранённые основания превышают предел; действие запрещено')
        raise HTTPException(404,'Заявка не найдена')
    return row


def source_current(db,user,row):
    try:
        source=idea_source(db,user,row.idea_id)
        return source['status']=='approved' and source['version']==row.idea_version and digest(source)==row.source_hash
    except HTTPException:return False


def valid_evidence(row):
    if row is None:return False
    snapshot=row.snapshot
    try:
        if not isinstance(snapshot,dict) or set(snapshot)!={'idea_id','idea_version','internal_code','source_hash','grounds','product','status','sku_id','reason','company_accepted','external_writes','stock_basis'}:return False
        grounds=snapshot['grounds']
        if not isinstance(grounds,dict) or set(grounds)!={'idea','source_note','price_source_ref','cost_source_ref','values_basis'}:return False
        if grounds['values_basis']!='manual_authored_not_verified_estimates':return False
        if any(not isinstance(grounds[key],str) or not 3<=len(grounds[key])<=bound for key,bound in [('source_note',2000),('price_source_ref',500),('cost_source_ref',500)]):return False
        idea=grounds['idea']
        if not isinstance(idea,dict) or set(idea)!={'id','title','concept','reason','status','version'} or idea['status']!='approved' or type(idea['version']) is not int or idea['version']!=snapshot['idea_version'] or idea['id']!=snapshot['idea_id'] or digest(idea)!=snapshot['source_hash']:return False
        product=AuthoredProduct.model_validate(snapshot['product'])
        if product.model_dump(mode='json')!=snapshot['product'] or product.code!=snapshot['internal_code']:return False
        if snapshot['status'] not in {'pending','approved','rejected','draft_created'}:return False
        if (snapshot['status']=='draft_created')!=(isinstance(snapshot['sku_id'],str) and bool(snapshot['sku_id'])):return False
        return snapshot['company_accepted'] is False and type(snapshot['external_writes']) is int and snapshot['external_writes']==0 and snapshot['stock_basis']=='initialized_registered_zero_not_verified_physical_stock' and len(encoded(snapshot))<=MAX_BYTES and digest({
            'id':row.id,'tenant_id':row.tenant_id,'request_id':row.request_id,'version':row.version,'action':row.action,
            'actor':row.actor,'request_hash':row.request_hash,'previous_hash':row.previous_hash,'snapshot':snapshot,
            'created_at':utc(row.created_at).isoformat()})==row.fingerprint
    except (ValueError,TypeError,UnicodeError):return False


def latest(db,row):
    entry=db.scalar(select(Evidence).where(Evidence.tenant_id==row.tenant_id,Evidence.request_id==row.id,byte_length(db,Evidence.snapshot)<=MAX_BYTES).order_by(Evidence.version.desc()).limit(1))
    if entry is None or not valid_evidence(entry) or entry.version!=row.version or entry.snapshot['status']!=row.status or entry.snapshot['sku_id']!=row.sku_id or entry.snapshot['product']!=row.product or entry.snapshot['grounds']!=row.grounds or entry.snapshot['source_hash']!=row.source_hash:
        raise HTTPException(409,'Сохранённые основания заявки не согласованы с историей')
    return entry


def bounded_evidence(db,query):
    identity=db.scalar(query.with_only_columns(Evidence.id))
    if identity is None:return None
    row=db.scalar(query.where(byte_length(db,Evidence.snapshot)<=MAX_BYTES))
    if row is None:raise HTTPException(409,'Сохранённое основание превышает предел; повтор запрещён')
    return row


def append(db,user,row,action,key,request_hash,reason,previous=None):
    snapshot={'idea_id':row.idea_id,'idea_version':row.idea_version,'internal_code':row.internal_code,'source_hash':row.source_hash,
        'grounds':row.grounds,'product':row.product,'status':row.status,'sku_id':row.sku_id,'reason':reason,
        'company_accepted':False,'external_writes':0,'stock_basis':'initialized_registered_zero_not_verified_physical_stock'}
    if len(encoded(snapshot))>MAX_BYTES:raise HTTPException(422,'Основание заявки превышает 64 КиБ')
    at=now();identity=str(uuid4());prior=previous.fingerprint if previous else None
    fingerprint=digest({'id':identity,'tenant_id':user['tenant_id'],'request_id':row.id,'version':row.version,'action':action,
        'actor':user['id'],'request_hash':request_hash,'previous_hash':prior,'snapshot':snapshot,'created_at':at.isoformat()})
    entry=Evidence(id=identity,tenant_id=user['tenant_id'],request_id=row.id,version=row.version,action=action,actor=user['id'],
        idempotency_key=key,request_hash=request_hash,previous_hash=prior,fingerprint=fingerprint,snapshot=snapshot,created_at=at)
    db.add(entry)
    try:db.flush()
    except IntegrityError:raise HTTPException(409,'Ключ действия или версия основания уже использованы') from None
    log(db,user,'sku_launch.'+action,{'request_id':row.id,'version':row.version,'evidence_id':entry.id,'sku_id':row.sku_id})
    return entry


def financial(user):return bool(permissions(user)&{'finance.read','catalog.write'})


def present(db,user,row):
    authorize(user)
    return {'id':row.id,'idea_id':row.idea_id,'idea_version':row.idea_version,'internal_code':row.internal_code,
        'status':row.status,'version':row.version,'sku_id':row.sku_id,'created_at':utc(row.created_at).isoformat(),
        'source_current':source_current(db,user,row),'reservation_scope':'registered_catalog_csv_xlsx_and_launch_writers',
        'company_accepted':False,'external_writes':0}


def evidence_present(db,user,row,entry):
    authorize(user)
    if not valid_evidence(entry):raise HTTPException(409,'Целостность основания заявки нарушена')
    if entry.version==1:
        if entry.previous_hash is not None:raise HTTPException(409,'Начало цепочки оснований некорректно')
    else:
        previous=db.scalar(select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.request_id==row.id,Evidence.version==entry.version-1,byte_length(db,Evidence.snapshot)<=MAX_BYTES))
        if not valid_evidence(previous) or previous.fingerprint!=entry.previous_hash:raise HTTPException(409,'Предыдущее основание отсутствует или повреждено')
    snapshot=json.loads(encoded(entry.snapshot))
    if not financial(user):
        for key in ('price','cost'):snapshot['product'].pop(key,None)
        for key in ('price_source_ref','cost_source_ref'):snapshot['grounds'].pop(key,None)
    return {**present(db,user,row),'evidence_id':entry.id,'evidence_version':entry.version,'action':entry.action,
        'snapshot':snapshot,'immutable':True,'is_current_version':entry.version==row.version,
        'fingerprint':entry.fingerprint if financial(user) else None,'financials_visible':financial(user),
        'integrity_checked':'selected_evidence_and_predecessor_not_full_chain'}


def create(db,user,body):
    authorize(user,True);lease(db)
    key=str(body.idempotency_key);request_hash=digest({'actor':user['id'],'body':body.model_dump(mode='json')})
    replay_id=db.scalar(select(Request.id).where(Request.tenant_id==user['tenant_id'],Request.idempotency_key==key))
    if replay_id:
        replay=owned(db,user,replay_id)
        if replay.request_hash!=request_hash:raise HTTPException(409,'Ключ заявки использован для другого тела')
        entry=bounded_evidence(db,select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.request_id==replay.id,Evidence.version==1))
        latest(db,replay)
        return {**evidence_present(db,user,replay,entry),'unchanged':True}
    guard_codes(db,user['tenant_id'],[body.product.code])
    source=idea_source(db,user,body.idea_id,True)
    if source['status']!='approved' or source['version']!=body.idea_version:raise HTTPException(409,'Нужна текущая утверждённая версия идеи')
    from .committee_admission import launch_guard
    launch_guard(db, user, body.idea_id)
    if db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.code==body.product.code)):raise HTTPException(409,'Внутренний код уже занят товаром')
    product=body.product.model_dump(mode='json');grounds={'idea':source,'source_note':body.source_note,
        'price_source_ref':body.price_source_ref,'cost_source_ref':body.cost_source_ref,'values_basis':'manual_authored_not_verified_estimates'}
    row=Request(id=str(uuid4()),tenant_id=user['tenant_id'],idea_id=body.idea_id,idea_version=body.idea_version,
        internal_code=product['code'],actor=user['id'],idempotency_key=key,request_hash=request_hash,source_hash=digest(source),
        grounds=grounds,product=product,status='pending',version=1,created_at=now(),updated_at=now())
    db.add(row)
    try:db.flush()
    except IntegrityError:raise HTTPException(409,'Код или утверждённая версия идеи уже зарезервированы') from None
    entry=append(db,user,row,'created',key,request_hash,body.source_note)
    return {**evidence_present(db,user,row,entry),'unchanged':False}


def complete_sku_task(db,user,row):
    """Register the result and task transition in the draft's own transaction."""
    from .task_transitions import change_status
    tasks=db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],
        Task.source=='idea_sku_request',Task.object_ref==row.idea_id,
        Task.status.not_in(['done','cancelled'])).with_for_update().execution_options(populate_existing=True))
    for task in tasks:
        change_status(db,task,task.version,'done',mode='domain_condition',
            source_kind='sku_launch.draft_created',actor=user['id'])
        log(db,user,'idea.sku_task_completed',{'task_id':task.id,'idea_id':row.idea_id,
            'launch_request_id':row.id,'sku_id':row.sku_id})


def action(db,user,identity,body):
    authorize(user,True);lease(db)
    initial=owned(db,user,identity)
    lock_codes(db,user['tenant_id'],[initial.internal_code])
    source=idea_source(db,user,initial.idea_id,True)
    row=owned(db,user,identity,True);previous=latest(db,row)
    key=str(body.idempotency_key);request_hash=digest({'actor':user['id'],'request_id':identity,'body':body.model_dump(mode='json')})
    replay=bounded_evidence(db,select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.idempotency_key==key))
    if replay:
        if replay.request_id!=identity or replay.request_hash!=request_hash:raise HTTPException(409,'Ключ действия использован для другого тела')
        return {**evidence_present(db,user,row,replay),'unchanged':True}
    if source['status']!='approved' or source['version']!=row.idea_version or digest(source)!=row.source_hash:
        raise HTTPException(409,'Основание идеи изменилось; действие запрещено')
    expected={'approve':'pending','reject':'pending','create_draft':'approved'}[body.action]
    if row.version!=body.version or row.status!=expected:raise HTTPException(409,'Версия или состояние заявки изменились')
    claimed=db.execute(update(Request).where(Request.tenant_id==user['tenant_id'],Request.id==identity,Request.version==body.version)
        .values(version=Request.version+1,updated_at=now()),execution_options={'synchronize_session':False})
    if claimed.rowcount!=1:raise HTTPException(409,'Заявка изменена другим участником')
    db.refresh(row)
    if body.action in ('approve', 'create_draft'):
        from .committee_admission import launch_guard
        launch_guard(db, user, row.idea_id)
    if body.action=='create_draft':
        guard_codes(db,user['tenant_id'],[row.internal_code],owner_request_id=row.id)
        validated=AuthoredProduct.model_validate(row.product)
        # SKU tenant/code/EAN unique constraints remain final authority. Legacy
        # catalog writers do not yet participate in the standalone reservation.
        sku=product_policy_defaults.initialize(db, SKU(tenant_id=user['tenant_id'],**validated.model_dump(),status='draft',version=1))
        db.add(sku)
        try:db.flush()
        except IntegrityError:raise HTTPException(409,'Код или EAN уже занят; черновик не создан') from None
        row.sku_id=sku.id;row.status='draft_created'
        log(db,user,'catalog.created',{'id':sku.id,'code':sku.code,'launch_request_id':row.id})
        complete_sku_task(db,user,row)
        from .committee_launch import plan_for_idea, set_milestone
        # Only committee-managed ideas have a launch plan; legacy approvals keep their route untouched.
        idea = db.get(Idea, row.idea_id)
        plan = (plan_for_idea(db, row.tenant_id, row.idea_id, row.idea_version, lock=True)
                if idea is not None and idea.committee_managed else None)
        if plan:
            set_milestone(db, user, plan, 'sku', status='done')
    else:row.status='approved' if body.action=='approve' else 'rejected'
    db.flush();entry=append(db,user,row,body.action,key,request_hash,body.reason,previous)
    return {**evidence_present(db,user,row,entry),'unchanged':False}
