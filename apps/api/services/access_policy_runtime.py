"""Independent manual policy declarations; not active API row-scope enforcement."""
import json
from hashlib import sha256
from datetime import datetime,timezone
from typing import Literal,Annotated
from uuid import UUID,uuid4
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictStr,field_validator
from sqlalchemy import select,update,cast,func,String,LargeBinary,text
from ..workspace_models import Employee
from ..access_policy_models import AccessPolicy as Policy,AccessPolicyEvidence as Evidence
from . import access_policy as pure
CONFIG_BYTES=65536
EVIDENCE_BYTES=131072
FIELDS=('id','subject_hash','version','configuration','configuration_hash','identity_source','source_ref','source_note')
def now():return datetime.now(timezone.utc)
def size(db,col):return func.octet_length(cast(col,String)) if db.get_bind().dialect.name=='postgresql' else func.length(cast(cast(col,String),LargeBinary))
class EmployeeSource(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['employee']
    employee_id:StrictStr=Field(min_length=1,max_length=100)
    version:StrictInt=Field(ge=1,le=2147483647)
class ManualSource(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['manual_verified_subject']
    subject:StrictStr=Field(min_length=1,max_length=4096)
    @field_validator('subject')
    @classmethod
    def noncredential(cls,value):
        if value!=value.strip() or any(ord(c)<32 for c in value) or any(x in value.casefold() for x in ('bearer ','password=','token=','api_key=','://')):raise ValueError('Identity subject only, no credentials')
        return value
class SourceInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    identity_source:Annotated[EmployeeSource|ManualSource,Field(discriminator='kind')]

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=2147483646)
    identity_source:Annotated[EmployeeSource|ManualSource,Field(discriminator='kind')]
    configuration:pure.Configuration
    source_ref:StrictStr=Field(min_length=3,max_length=200)
    source_note:StrictStr=Field(min_length=3,max_length=2000)
    idempotency_key:UUID
    @field_validator('source_ref','source_note')
    @classmethod
    def plain(cls,value):
        if value!=value.strip() or any(ord(c)<32 for c in value) or any(x in value.casefold() for x in ('://','www.','?','bearer ','password','api_key','secret','token=')):raise ValueError('Plain declared source without credentials required')
        return value
def payload(row):return {k:getattr(row,k) for k in FIELDS}
def evidence_payload(row):return {'tenant_id':row.tenant_id,'policy_id':row.policy_id,'subject_hash':row.subject_hash,'version':row.version,'previous_hash':row.previous_hash,'actor_hash':row.actor_hash,'request_hash':row.request_hash,'snapshot':row.snapshot}
def checked_evidence(row):
    snapshot=row.snapshot
    after=snapshot.get('after') if isinstance(snapshot,dict) else None
    try:valid_hash=pure.digest(evidence_payload(row))==row.fingerprint
    except (ValueError,TypeError):valid_hash=False
    if not isinstance(after,dict) or set(after)!=set(FIELDS) or after.get('id')!=row.policy_id or after.get('subject_hash')!=row.subject_hash or after.get('version')!=row.version or not valid_hash:
        raise HTTPException(409,'Целостность основания не подтверждена')
    if type(row.version) is not int or row.version<1 or row.version==1 and row.previous_hash is not None:
        raise HTTPException(409,'Начало истории повреждено')
    return row

def exact_evidence(db,user,identity):
    row=db.scalar(select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.id==identity,size(db,Evidence.snapshot)<=EVIDENCE_BYTES).execution_options(populate_existing=True))
    if row is None:raise HTTPException(404,'Основание не найдено или превышает предел')
    checked_evidence(row)
    if row.version>1:
        prior=db.scalar(select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.policy_id==row.policy_id,Evidence.version==row.version-1,size(db,Evidence.snapshot)<=EVIDENCE_BYTES).execution_options(populate_existing=True))
        if prior is None or checked_evidence(prior).fingerprint!=row.previous_hash or prior.subject_hash!=row.subject_hash:
            raise HTTPException(409,'Предыдущее основание отсутствует или повреждено')
    return row

def owned(db,user,subject,lock=False):
    query=select(Policy).where(Policy.tenant_id==user['tenant_id'],Policy.subject_hash==subject,size(db,Policy.configuration)<=CONFIG_BYTES,size(db,Policy.identity_source)<=CONFIG_BYTES,func.length(Policy.source_ref)<=200,func.length(Policy.source_note)<=2000).execution_options(populate_existing=True)
    if lock:query=query.with_for_update()
    row=db.scalar(query)
    if row is None:
        if db.scalar(select(Policy.id).where(Policy.tenant_id==user['tenant_id'],Policy.subject_hash==subject)):raise HTTPException(409,'Политика превышает предел; нельзя использовать исходные права')
        return None
    try:configuration=pure.Configuration.model_validate(row.configuration).model_dump(mode='json')
    except (TypeError,ValueError):raise HTTPException(409,'Политика повреждена; исходные права не применяются') from None
    if configuration!=row.configuration or pure.digest(configuration)!=row.configuration_hash:raise HTTPException(409,'Хэш политики не подтверждён')
    tail_id=db.scalar(select(Evidence.id).where(Evidence.tenant_id==user['tenant_id'],Evidence.policy_id==row.id,Evidence.version==row.version))
    if tail_id is None:raise HTTPException(409,'Основание текущей политики отсутствует')
    tail=exact_evidence(db,user,tail_id)
    if tail.fingerprint!=row.head_hash or tail.snapshot.get('after')!=payload(row):raise HTTPException(409,'Текущая политика отличается от неизменяемого основания')
    return row
def resolve(db,verified_actor):
    try:hashed=pure.subject_hash(verified_actor.get('id'))
    except ValueError:raise HTTPException(403,'Проверенная идентичность отсутствует') from None
    row=owned(db,verified_actor,hashed)
    from .role_policies import runtime_policies
    policies,version=runtime_policies(db,verified_actor)
    try:return pure.calculate(verified_actor,row.configuration if row else None,row.version if row else 0,policies,version)
    except (TypeError,ValueError):raise HTTPException(403,'Проверенный контекст прав недоступен') from None
def management(db,user):
    context=resolve(db,user)
    if 'admin' not in dict(context.role_bases).values() or 'team.write' not in context.permissions:raise HTTPException(403,'Нужна проверенная роль администратора и право управления командой')
    return context
def source(db,user,body,lock=False):
    value=body.identity_source
    if isinstance(value,ManualSource):return pure.subject_hash(value.subject),{'kind':'manual_verified_subject','verification':'operator_declared_not_identity_provider_proof'}
    query=select(Employee.id,Employee.version,Employee.active,func.substr(Employee.subject,1,4097).label('subject')).where(Employee.tenant_id==user['tenant_id'],Employee.id==value.employee_id)
    if lock:query=query.with_for_update()
    row=db.execute(query).mappings().first()
    if row is None:raise HTTPException(404,'Профиль сотрудника не найден')
    if not row['active'] or not row['subject'] or len(row['subject'])>4096:raise HTTPException(422,'Нужен активный профиль с явной связью идентичности')
    if row['version']!=value.version:raise HTTPException(409,'Версия профиля изменилась')
    return pure.subject_hash(row['subject']),{'kind':'employee','employee_id':row['id'],'employee_version':row['version'],'authority':'linked_subject_only_not_employee_roles'}
def writer_lease(db,user,subject):
    from .team_assignment import lock_team
    lock_team(db,user['tenant_id'])
    if db.get_bind().dialect.name=='sqlite':
        db.execute(update(Policy).where(False).values(version=Policy.version))
    elif db.get_bind().dialect.name=='postgresql':
        # Transaction locks protect absent policies too. Sorted caller/target locks
        # serialize permission revocation with writes without cross-admin deadlocks.
        subjects=sorted({subject,pure.subject_hash(user.get('id'))})
        for value in subjects:
            key=int.from_bytes(sha256(('access-policy:'+user['tenant_id']+':'+value).encode()).digest()[:8],signed=True)
            db.execute(text('SELECT pg_advisory_xact_lock(:key)'),{'key':key})
        db.execute(select(Policy.id).where(Policy.tenant_id==user['tenant_id'],Policy.subject_hash.in_(subjects)).order_by(Policy.subject_hash).with_for_update()).all()
    else:raise HTTPException(503,'Диалект политики не поддерживается')

def save(db,user,subject,body):
    writer_lease(db,user,subject)
    context=management(db,user);request_hash=pure.digest({'subject_hash':subject,'actor':context.subject_hash,'body':body.model_dump(mode='json')})
    replay=db.execute(select(Evidence.id,Evidence.request_hash).where(Evidence.tenant_id==user['tenant_id'],Evidence.idempotency_key==str(body.idempotency_key))).first()
    if replay:
        if replay.request_hash!=request_hash:raise HTTPException(409,'UUID использован с другим содержимым')
        return exact_evidence(db,user,replay.id),True
    row=owned(db,user,subject,True)
    if row is not None and row.version!=body.version or row is None and body.version!=0:raise HTTPException(409,'Редакция политики изменилась')
    # Policy->Employee matches existing team.edit; no Employee role becomes authority.
    hashed,identity_source=source(db,user,body,True)
    if hashed!=subject:raise HTTPException(422,'Источники идентичности не совпали с выбранной политикой')
    cfg=body.configuration.model_dump(mode='json')
    if context.subject_hash==subject and (cfg['blocked'] or 'team.write' in cfg['denies']):raise HTTPException(422,'Самоблокировка управления собственной политикой запрещена')
    from .role_policies import protect_personal_change
    protect_personal_change(db,user,subject,body.configuration)
    before=payload(row) if row else None;prior=row.head_hash if row else None
    if row is None:
        row=Policy(id=str(uuid4()),tenant_id=user['tenant_id'],subject_hash=subject,version=1,head_hash='',created_at=now(),updated_at=now());db.add(row)
    else:
        changed=db.execute(update(Policy).where(Policy.tenant_id==user['tenant_id'],Policy.id==row.id,Policy.version==body.version).values(version=Policy.version+1),execution_options={'synchronize_session':False})
        if changed.rowcount!=1:raise HTTPException(409,'Политика изменена параллельно')
        db.refresh(row)
    row.configuration=cfg;row.configuration_hash=pure.digest(cfg);row.identity_source=identity_source;row.source_ref=body.source_ref;row.source_note=body.source_note;row.updated_at=now()
    snapshot={'before':before,'after':payload(row),'row_scope_active':False,'identity_hash_is_pseudonymous_not_anonymous':True,'identity_provider_roles_changed':False}
    if any(len(json.dumps(snapshot,ensure_ascii=mode).encode())>EVIDENCE_BYTES for mode in (True,False)):raise HTTPException(422,'Основание политики превышает предел')
    event=Evidence(id=str(uuid4()),tenant_id=user['tenant_id'],policy_id=row.id,subject_hash=subject,version=row.version,idempotency_key=str(body.idempotency_key),request_hash=request_hash,previous_hash=prior,actor_hash=context.subject_hash,snapshot=snapshot,created_at=now(),fingerprint='')
    event.fingerprint=pure.digest(evidence_payload(event));row.head_hash=event.fingerprint;db.add(event);db.flush();return event,False
def present(row):return {'id':row.id,'policy_id':row.policy_id,'subject_hash':row.subject_hash,'version':row.version,'snapshot':row.snapshot,'created_at':row.created_at,'immutable':True,'row_scope_active':False,'identity_provider_roles_changed':False}
