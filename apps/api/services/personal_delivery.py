"""Independent task-only personal queue. No external delivery or shared ack writes."""
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
import re
from uuid import UUID,uuid4
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from types import SimpleNamespace
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,StrictBool,StrictInt,Field,field_validator,model_validator
from sqlalchemy import select,update,func,cast,String,LargeBinary,and_,or_,exists
from sqlalchemy.orm import load_only
from ..models import Notification,Task
from ..workspace_models import Employee
from ..security import ROLES,permissions,effective_roles
from ..personal_delivery_models import PersonalDeliveryPolicy as Policy,PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from .sla import halfway_reached

KINDS=('task.halfway','task.overdue','task.escalation')
SOURCES={'stock_low','design_review','contract_review','crm_followup','finance_payout_mismatch'}
FINANCIAL={'finance_payout_mismatch'}
MAX_RECIPIENTS=25
MAX_SOURCES=25
MAX_TRANSITIONS=100

def now():return datetime.now(timezone.utc)
def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
def digest(value):return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()).hexdigest()
def size(db,column):
    value=cast(column,String)
    return func.octet_length(value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(value,LargeBinary))
def role_set(value):
    return set(value) if isinstance(value,list) and len(value)<=10 and all(isinstance(role,str) and (role in ROLES or re.fullmatch(r'custom_[a-z0-9_]{1,73}',role)) for role in value) and len(set(value))==len(value) else set()
def lease(db):
    if db.get_bind().dialect.name=='sqlite':db.execute(update(Policy).where(False).values(version=Policy.version))

class Configure(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=1000000000)
    enabled:StrictBool
    kinds:list[str]=Field(min_length=1,max_length=3)
    timezone:str=Field(min_length=1,max_length=100)
    quiet_start:str|None=Field(default=None,pattern='^([01][0-9]|2[0-3]):[0-5][0-9]$')
    quiet_end:str|None=Field(default=None,pattern='^([01][0-9]|2[0-3]):[0-5][0-9]$')
    delay_minutes:StrictInt=Field(ge=0,le=1440)
    include_unassigned:StrictBool=False
    idempotency_key:UUID
    @field_validator('kinds')
    @classmethod
    def kinds_valid(cls,value):
        if len(set(value))!=len(value) or any(kind not in KINDS for kind in value):raise ValueError('Unsupported personal task notification kind')
        return sorted(value)
    @field_validator('timezone')
    @classmethod
    def timezone_valid(cls,value):
        try:ZoneInfo(value)
        except (ZoneInfoNotFoundError,ValueError):raise ValueError('IANA timezone required') from None
        return value
    @model_validator(mode='after')
    def quiet_pair(self):
        if (self.quiet_start is None)!=(self.quiet_end is None) or self.quiet_start is not None and self.quiet_start==self.quiet_end:raise ValueError('Distinct quiet boundaries required together')
        return self

class ReadInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=1,le=1000000000)
    idempotency_key:UUID

def employee(db,tenant,identity=None,subject=None,lock=False):
    query=select(Employee.id,Employee.subject,Employee.roles,Employee.active,Employee.version).where(Employee.tenant_id==tenant,size(db,Employee.roles)<=512,func.length(Employee.id)<=100,func.length(Employee.subject)<=200)
    query=query.where(Employee.id==identity) if identity is not None else query.where(Employee.subject==subject)
    row=db.execute(query.with_for_update() if lock else query).mappings().first()
    return dict(row) if row else None

def self_actor(db,user,lock=False):
    if user.get('demo') or not isinstance(user.get('id'),str) or not 1<=len(user['id'])<=200:raise HTTPException(403,'Персональная очередь требует отдельного подтверждённого subject, демо-роли недостаточно')
    row=employee(db,user['tenant_id'],subject=user['id'],lock=lock)
    roles=role_set(user.get('roles'))&role_set(row['roles']) if row and row['active'] else set()
    narrowed={**user,'roles':sorted(roles)}
    if not row or not roles or 'notifications.read' not in permissions(narrowed):raise HTTPException(403,'Нет активной личной привязки и текущих прав')
    return row,narrowed

def policy_query(db,tenant,employee_id):
    return select(Policy).where(Policy.tenant_id==tenant,Policy.employee_id==employee_id,size(db,Policy.trusted_roles)<=512,size(db,Policy.kinds)<=256,func.length(Policy.timezone)<=100,func.length(Policy.id)<=100,func.length(Policy.subject_hash)==64)

def valid_policy(row):
    if not role_set(row.trusted_roles) or not isinstance(row.kinds,list) or not row.kinds or len(row.kinds)>3 or any(kind not in KINDS for kind in row.kinds):return False
    try:ZoneInfo(row.timezone)
    except (ZoneInfoNotFoundError,ValueError):return False
    try:Configure(version=row.version,enabled=row.enabled,kinds=row.kinds,timezone=row.timezone,quiet_start=row.quiet_start,quiet_end=row.quiet_end,delay_minutes=row.delay_minutes,include_unassigned=row.include_unassigned,idempotency_key=UUID(int=0))
    except ValueError:return False
    return True

def policy_integrity(db,row):
    entry=bounded_event(db,select(Event).where(Event.tenant_id==row.tenant_id,Event.employee_id==row.employee_id,Event.policy_id==row.id,Event.policy_version==row.version,Event.action=='configured'))
    if entry is None:return False
    expected={key:getattr(row,key) for key in ('enabled','kinds','timezone','quiet_start','quiet_end','delay_minutes','include_unassigned')}
    snapshot=entry['snapshot']
    return snapshot.get('policy_id')==row.id and snapshot.get('version')==row.version and snapshot.get('subject_hash')==row.subject_hash and snapshot.get('settings')==expected and snapshot.get('trusted_roles')==row.trusted_roles

def current_policy(db,user):
    person,narrowed=self_actor(db,user)
    row=db.scalar(policy_query(db,user['tenant_id'],person['id']))
    if row is None:
        if db.scalar(select(Policy.id).where(Policy.tenant_id==user['tenant_id'],Policy.employee_id==person['id'])):raise HTTPException(409,'Подписка недоступна или превышает предел')
        return {'version':0,'enabled':False,'state':'not_configured','employee_id':person['id'],'personal_identity_verified':True,'supported_kinds':KINDS,'external_delivery':False}
    if not valid_policy(row) or not policy_integrity(db,row) or row.subject_hash!=digest(user['id']):raise HTTPException(409,'Настройки или личная привязка подписки невалидны')
    return {key:getattr(row,key) for key in ('id','version','enabled','kinds','timezone','quiet_start','quiet_end','delay_minutes','include_unassigned')}|{'state':'configured','employee_id':person['id'],'personal_identity_verified':True,'supported_kinds':KINDS,'external_delivery':False,'effective_roles':sorted(set(narrowed['roles'])&role_set(row.trusted_roles))}

def bounded_event(db,query):
    row=db.execute(query.with_only_columns(Event.id,Event.request_hash,Event.snapshot_hash,Event.financial,Event.snapshot).where(size(db,Event.snapshot)<=16384)).mappings().first()
    if row is None:return None
    if not isinstance(row['snapshot'],dict) or type(row['snapshot'].get('financial')) is not bool or row['snapshot']['financial']!=row['financial'] or digest(row['snapshot'])!=row['snapshot_hash']:raise HTTPException(409,'Целостность личного события нарушена')
    return dict(row)

def replay(db,tenant,employee_id,key,request_hash,allow_financial=False):
    query=select(Event).where(Event.tenant_id==tenant,Event.employee_id==employee_id,Event.idempotency_key==key)
    header=db.execute(query.with_only_columns(Event.id,Event.request_hash,Event.financial)).first()
    if header is None:return None
    if header.financial and not allow_financial:raise HTTPException(403,'Нет текущего доступа к финансовому личному основанию')
    row=bounded_event(db,query)
    if row is None or header.request_hash!=request_hash:raise HTTPException(409,'Ключ использован иначе или личное событие недоступно')
    return {'id':row['id'],'snapshot':row['snapshot'],'unchanged':True}

def append(db,policy,action,key,request_hash,snapshot,delivery_id=None,at=None,financial=False):
    snapshot={**snapshot,'financial':financial}
    if len(json.dumps(snapshot,ensure_ascii=True).encode())>16384:raise HTTPException(422,'Личное основание превышает предел')
    row=Event(id=str(uuid4()),tenant_id=policy.tenant_id,employee_id=policy.employee_id,policy_id=policy.id,policy_version=policy.version,delivery_id=delivery_id,action=action,financial=financial,idempotency_key=key,request_hash=request_hash,snapshot=snapshot,snapshot_hash=digest(snapshot),created_at=at or now())
    db.add(row);db.flush();return {'id':row.id,'snapshot':snapshot,'unchanged':False}

def configure(db,user,body):
    lease(db)
    # Lock subscription before Employee everywhere; no other user's routing rights.
    person,_=self_actor(db,user)
    row=db.scalar(policy_query(db,user['tenant_id'],person['id']).with_for_update().execution_options(populate_existing=True))
    person,narrowed=self_actor(db,user,True)
    request_hash=digest({'body':body.model_dump(mode='json'),'actor_hash':digest(user['id'])})
    previous=replay(db,user['tenant_id'],person['id'],str(body.idempotency_key),request_hash)
    if previous:return previous
    if row is None and db.scalar(select(Policy.id).where(Policy.tenant_id==user['tenant_id'],Policy.employee_id==person['id'])):raise HTTPException(409,'Сохранённая подписка не может быть заменена пустой')
    if (row.version if row else 0)!=body.version:raise HTTPException(409,'Версия личной подписки изменилась')
    values=body.model_dump(exclude={'version','idempotency_key'})
    at=now()
    if row is None:
        row=Policy(id=str(uuid4()),tenant_id=user['tenant_id'],employee_id=person['id'],subject_hash=digest(user['id']),version=1,trusted_roles=narrowed['roles'],created_at=at,updated_at=at,**values);db.add(row)
    else:
        if not valid_policy(row) or not policy_integrity(db,row) or row.subject_hash!=digest(user['id']):raise HTTPException(409,'Основание подписки недоступно')
        claim=db.execute(update(Policy).where(Policy.id==row.id,Policy.tenant_id==user['tenant_id'],Policy.version==body.version).values(version=Policy.version+1,trusted_roles=narrowed['roles'],updated_at=at,**values),execution_options={'synchronize_session':False})
        if claim.rowcount!=1:raise HTTPException(409,'Подписка изменилась одновременно')
        db.refresh(row)
    db.flush()
    return append(db,row,'configured',str(body.idempotency_key),request_hash,{'policy_id':row.id,'version':row.version,'subject_hash':row.subject_hash,'enabled':row.enabled,'settings':values,'trusted_roles':narrowed['roles'],'external_delivery':False})

def ready_at(at,policy):
    result=utc(at)+timedelta(minutes=policy.delay_minutes)
    if policy.quiet_start is None:return result
    zone=ZoneInfo(policy.timezone)
    def quiet(value):
        minute=value.astimezone(zone).strftime('%H:%M')
        return policy.quiet_start<=minute<policy.quiet_end if policy.quiet_start<policy.quiet_end else minute>=policy.quiet_start or minute<policy.quiet_end
    # Walk UTC, not naive local time, so both DST folds/gaps obey quiet hours.
    if not quiet(result):return result
    result=result.replace(second=0,microsecond=0)+timedelta(minutes=1)
    for _ in range(2880):
        if not quiet(result):return result
        result+=timedelta(minutes=1)
    raise ValueError('Quiet boundary exceeds bounded scheduling interval')

def worker_actor(db,policy,lock=False):
    from .access_policy_runtime import resolve,writer_lease
    from .access_policy import subject_hash
    from .access_scope_guard import bind_effective_actor,enforce
    # Access-policy writers lock AccessPolicy before Employee. Read identity
    # without a lock first, then acquire that same lease before Employee; the
    # locked reread must still match, so a changed subject cannot reuse it.
    person=employee(db,policy.tenant_id,identity=policy.employee_id,lock=False)
    if not valid_policy(policy) or not person or not person['active'] or not person['subject'] or person['subject'].startswith('demo:') or digest(person['subject'])!=policy.subject_hash:return None
    try:
        if not policy_integrity(db,policy):return None
    except HTTPException as error:
        if error.status_code!=409:raise
        return None
    roles=role_set(person['roles'])&role_set(policy.trusted_roles)
    if not roles:return None
    actor={'id':person['subject'],'tenant_id':policy.tenant_id,'roles':sorted(roles),'demo':False}
    if lock:
        writer_lease(db,actor,subject_hash(actor['id']))
        person=employee(db,policy.tenant_id,identity=policy.employee_id,lock=True)
        if not person or not person['active'] or person['subject']!=actor['id']:return None
        roles=role_set(person['roles'])&role_set(policy.trusted_roles)
        if not roles:return None
        actor['roles']=sorted(roles)
    try:
        context=resolve(db,actor)
        enforce(context,'GET','/personal-delivery/queue')
        narrowed=bind_effective_actor(actor,context)
        if 'notifications.read' not in permissions(narrowed):return None
    except HTTPException as error:
        if error.status_code not in {403,409}:raise
        return None
    return narrowed,person

def source(db,policy,narrowed,person,notification_id,lock=False,at=None):
    at=utc(at or now())
    meta=db.execute(select(Notification.id,Notification.object_ref,Notification.role,Notification.kind).where(Notification.tenant_id==policy.tenant_id,Notification.id==notification_id,func.length(Notification.object_ref)<=100,Notification.kind.in_(KINDS),Notification.role.in_(ROLES))).first()
    if meta is None or meta.kind not in policy.kinds or meta.role not in effective_roles(narrowed):return None
    query=select(Task.id,Task.role,Task.source,Task.status,Task.version,Task.assignee_id,Task.due_at,Task.created_at,Task.sla_snapshot).where(Task.tenant_id==policy.tenant_id,Task.id==meta.object_ref,Task.source.in_(SOURCES),Task.role.in_(ROLES),Task.status.in_(['open','in_progress','waiting']),size(db,Task.sla_snapshot)<=16384,or_(Task.assignee_id.is_(None),func.length(Task.assignee_id)<=100))
    task=db.execute(query.with_for_update() if lock else query).mappings().first()
    if task is None or task['role'] not in effective_roles(narrowed) and meta.kind!='task.escalation':return None
    if task['assignee_id']!=person['id'] and not (policy.include_unassigned and task['assignee_id'] is None and task['role'] in effective_roles(narrowed)):return None
    if (task['source'] in FINANCIAL or task['role']=='finance') and 'finance.read' not in permissions(narrowed):return None
    if not isinstance(task['sla_snapshot'],dict):return None
    try:sla_hash=digest(task['sla_snapshot'])
    except (ValueError,TypeError):return None
    if meta.kind=='task.halfway':
        if not halfway_reached(SimpleNamespace(**task),at):return None
    elif utc(task['due_at'])>=at:return None
    # Projection of bounded title occurs only after current role/source/finance ACL.
    query=select(Notification.id,Notification.kind,Notification.role,Notification.title,Notification.event_count,Notification.created_at,Notification.updated_at).where(Notification.tenant_id==policy.tenant_id,Notification.id==notification_id,Notification.object_ref==task['id'],Notification.kind==meta.kind,Notification.role==meta.role,Notification.resolved_at.is_(None),Notification.created_at<=at,Notification.updated_at<=at,size(db,Notification.title)<=1024)
    notification=db.execute(query.with_for_update() if lock else query).mappings().first()
    if not notification or not isinstance(notification['title'],str) or not notification['title'] or task['role'] not in ROLES or type(task['version']) is not int or not 1<=task['version']<=1000000000 or type(notification['event_count']) is not int or not 1<=notification['event_count']<=1000000:return None
    frozen={**{key:task[key] for key in ('id','role','source','status','version','assignee_id')},'due_at':utc(task['due_at']).isoformat(),'started_at':utc(task['created_at']).isoformat(),'sla_hash':sla_hash,'notification_id':notification['id'],'kind':notification['kind'],'notification_role':notification['role'],'title_hash':digest(notification['title']),'event_count':notification['event_count'],'notification_at':utc(notification['updated_at']).isoformat()}
    return {'hash':digest(frozen),'financial':task['source'] in FINANCIAL or task['role']=='finance','task_id':task['id'],'task_version':task['version'],'source_notification_at':notification['updated_at'],'title':notification['title'],'kind':notification['kind'],'created_at':notification['created_at']}

def transition(db,row,policy,state,reason,at):
    claim=db.execute(update(Delivery).where(Delivery.tenant_id==row.tenant_id,Delivery.id==row.id,Delivery.version==row.version).values(version=Delivery.version+1,state=state,updated_at=at),execution_options={'synchronize_session':False})
    if claim.rowcount!=1:raise HTTPException(409,'Версия личного сообщения изменилась')
    db.refresh(row)
    snapshot={'delivery_id':row.id,'policy_id':policy.id,'policy_version':row.policy_version,'source_hash':row.source_hash,'version':row.version,'state':state,'reason':reason,'external_delivery':False}
    return append(db,policy,state,row.id+':'+str(row.version),digest(snapshot),snapshot,row.id,at,financial=row.source_financial)

def tick(db,at=None,after_id=None,resume_id=None):
    """Caller commits one bounded tick atomically. Never touches role-shared ack."""
    at=utc(at or now());lease(db);counts={'recipients':0,'created':0,'available':0,'cancelled':0,'source_queries_bounded':True,'recipient_limit':MAX_RECIPIENTS,'source_limit_per_recipient':MAX_SOURCES,'transition_limit':MAX_TRANSITIONS,'external_delivery':False}
    if after_id is not None and resume_id is not None:raise ValueError('Choose exclusive continuation or inclusive resume')
    for value in (after_id,resume_id):
        if value is not None and (not isinstance(value,str) or not 1<=len(value)<=100):raise ValueError('Bounded policy continuation required')
    query=select(Policy.id).where(func.length(Policy.id)<=100)
    if after_id is not None:query=query.where(Policy.id>after_id)
    if resume_id is not None:query=query.where(Policy.id>=resume_id)
    ids=db.scalars(query.order_by(Policy.id).limit(MAX_RECIPIENTS+1)).all();counts['recipients_has_more']=len(ids)>MAX_RECIPIENTS
    counts['next_policy_id']=ids[MAX_RECIPIENTS-1] if len(ids)>MAX_RECIPIENTS else None
    counts['resume_current_policy']=False
    changes=0
    for identity in ids[:MAX_RECIPIENTS]:
        policy=db.scalar(select(Policy).where(Policy.id==identity,size(db,Policy.trusted_roles)<=512,size(db,Policy.kinds)<=256,func.length(Policy.timezone)<=100,func.length(Policy.subject_hash)==64).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if policy is None:continue
        counts['recipients']+=1;pair=worker_actor(db,policy,True)
        active=db.scalars(select(Delivery).where(Delivery.tenant_id==policy.tenant_id,Delivery.policy_id==policy.id,Delivery.state.in_(['pending','available'])).order_by(Delivery.id).limit(MAX_TRANSITIONS-changes)).all()
        for row in active:
            valid=source(db,policy,*pair,row.notification_id,True,at) if pair and policy.enabled and row.policy_version==policy.version else None
            if valid is None or valid['hash']!=row.source_hash:
                transition(db,row,policy,'cancelled','current_identity_policy_or_source_unavailable',at);counts['cancelled']+=1;changes+=1
            elif row.state=='pending' and utc(row.available_at)<=at and ready_at(at-timedelta(minutes=policy.delay_minutes),policy)<=at:
                transition(db,row,policy,'available','delay_and_quiet_boundary_reached',at);counts['available']+=1;changes+=1
        if changes>=MAX_TRANSITIONS:
            counts['next_policy_id']=identity;counts['resume_current_policy']=True;break
        if not pair or not policy.enabled:continue
        narrowed,person=pair
        known=exists(select(Delivery.id).where(Delivery.tenant_id==policy.tenant_id,Delivery.employee_id==person['id'],Delivery.notification_id==Notification.id,Delivery.source_notification_at==Notification.updated_at,Delivery.task_version==Task.version))
        assignment=Task.assignee_id==person['id']
        if policy.include_unassigned:assignment=or_(assignment,and_(Task.assignee_id.is_(None),Task.role.in_(narrowed['roles'])))
        query=select(Notification.id).join(Task,and_(Task.tenant_id==Notification.tenant_id,Task.id==Notification.object_ref)).where(Notification.tenant_id==policy.tenant_id,Notification.kind.in_(policy.kinds),Notification.role.in_(narrowed['roles']),Notification.resolved_at.is_(None),Task.source.in_(SOURCES),Task.status.not_in(['done','cancelled']),assignment,or_(Task.role.in_(narrowed['roles']),Notification.kind=='task.escalation'),~known)
        if 'finance.read' not in permissions(narrowed):query=query.where(Task.source.not_in(FINANCIAL),Task.role!='finance')
        candidates=db.scalars(query.order_by(Notification.created_at,Notification.id).limit(MAX_SOURCES)).all()
        for notification_id in candidates:
            if changes>=MAX_TRANSITIONS:break
            observed=source(db,policy,narrowed,person,notification_id,True,at)
            if not observed:continue
            if db.scalar(select(Delivery.id).where(Delivery.tenant_id==policy.tenant_id,Delivery.employee_id==person['id'],Delivery.notification_id==notification_id,Delivery.source_hash==observed['hash'])):continue
            availability=ready_at(at,policy);state='available' if availability<=at else 'pending'
            row=Delivery(id=str(uuid4()),tenant_id=policy.tenant_id,employee_id=person['id'],policy_id=policy.id,policy_version=policy.version,notification_id=notification_id,task_id=observed['task_id'],source_hash=observed['hash'],source_financial=observed['financial'],source_notification_at=observed['source_notification_at'],task_version=observed['task_version'],state=state,version=1,available_at=availability,created_at=at,updated_at=at)
            db.add(row);db.flush();snapshot={'delivery_id':row.id,'policy_id':policy.id,'policy_version':policy.version,'source_hash':row.source_hash,'state':state,'version':1,'external_delivery':False}
            append(db,policy,'queued',row.id+':1',digest(snapshot),snapshot,row.id,at,financial=row.source_financial);counts['created']+=1;changes+=1
        if changes>=MAX_TRANSITIONS:
            counts['next_policy_id']=identity;counts['resume_current_policy']=True;break
    counts['transition_budget_reached']=changes>=MAX_TRANSITIONS
    return counts

def visible_delivery(db,user,row,at=None):
    person,narrowed=self_actor(db,user)
    if row.tenant_id!=user['tenant_id'] or row.employee_id!=person['id']:raise HTTPException(404,'Личное сообщение не найдено')
    policy=db.scalar(policy_query(db,user['tenant_id'],person['id']))
    if policy is None or not valid_policy(policy) or not policy_integrity(db,policy) or policy.subject_hash!=digest(user['id']) or not policy.enabled or row.policy_version!=policy.version:return {'id':row.id,'version':row.version,'state':'unavailable','title':None}
    narrowed={**narrowed,'roles':sorted(set(narrowed['roles'])&role_set(policy.trusted_roles))}
    observed=source(db,policy,narrowed,person,row.notification_id)
    expected=delivery_hash(db,row,narrowed) if observed is not None else None
    valid=observed is not None and observed['hash']==expected
    return {'id':row.id,'version':row.version,'state':row.state if valid else 'unavailable','title':observed['title'] if valid and row.state in ('available','read') and utc(row.available_at)<=utc(at or now()) else None,'available_at':utc(row.available_at).isoformat(),'source_hash':expected if valid else None,'external_delivery':False,'shared_acknowledgement_unchanged':True}

def delivery_hash(db,row,narrowed):
    query=select(Delivery.source_hash).where(Delivery.tenant_id==narrowed['tenant_id'],Delivery.employee_id==row.employee_id,Delivery.id==row.id,func.length(Delivery.source_hash)==64)
    if 'finance.read' not in permissions(narrowed):query=query.where(Delivery.source_financial==False)
    return db.scalar(query)

def acknowledge(db,user,identity,body):
    lease(db);person,_=self_actor(db,user)
    policy=db.scalar(policy_query(db,user['tenant_id'],person['id']).with_for_update().execution_options(populate_existing=True))
    person,narrowed=self_actor(db,user,True)
    request_hash=digest({'action':'read','delivery_id':identity,'body':body.model_dump(mode='json')})
    previous=replay(db,user['tenant_id'],person['id'],str(body.idempotency_key),request_hash,allow_financial='finance.read' in permissions(narrowed))
    if previous:return previous
    row=db.scalar(select(Delivery).where(Delivery.tenant_id==user['tenant_id'],Delivery.employee_id==person['id'],Delivery.id==identity).options(load_only(*(getattr(Delivery,column.key) for column in Delivery.__table__.columns if column.key!='source_hash'),raiseload=True)).execution_options(populate_existing=True))
    if row is None:raise HTTPException(404,'Личное сообщение не найдено')
    if not policy or not policy.enabled or not valid_policy(policy) or not policy_integrity(db,policy) or policy.subject_hash!=digest(user['id']) or row.policy_version!=policy.version:raise HTTPException(409,'Подписка или источник изменилась')
    narrowed={**narrowed,'roles':sorted(set(narrowed['roles'])&role_set(policy.trusted_roles))}
    observed=source(db,policy,narrowed,person,row.notification_id,True)
    expected=delivery_hash(db,row,narrowed) if observed is not None else None
    if not observed or observed['hash']!=expected or row.state!='available' or utc(row.available_at)>now():raise HTTPException(409,'Сообщение недоступно для чтения')
    claim=db.execute(update(Delivery).where(Delivery.tenant_id==user['tenant_id'],Delivery.id==identity,Delivery.version==body.version,Delivery.state=='available').values(version=Delivery.version+1,state='read',updated_at=now()),execution_options={'synchronize_session':False})
    if claim.rowcount!=1:raise HTTPException(409,'Версия личного сообщения изменилась')
    db.refresh(row)
    return append(db,policy,'read',str(body.idempotency_key),request_hash,{'delivery_id':row.id,'version':row.version,'state':'read','source_hash':expected,'shared_acknowledgement_unchanged':True},row.id,financial=row.source_financial)
