"""Config CAS; runtime bookkeeping neither hashes nor versions config."""
import hashlib
import json
from fastapi import HTTPException
from sqlalchemy import Boolean,DateTime,Integer,String,LargeBinary,case,cast,column,func,select,table,update
from ..models import now
from ..rule_config_models import RuleConfigEvidence as Evidence
from ..security import permissions
from .pagination import utc

# Minimal Core projection separates configuration from runtime bookkeeping.
RULE=table('rules',column('id',String),column('tenant_id',String),column('kind',String),column('enabled',Boolean),
    column('threshold',Integer),column('schedule_minutes',Integer),column('config_version',Integer),
    column('next_run_at',DateTime(timezone=True)),column('last_run_at',DateTime(timezone=True)),column('updated_at',DateTime(timezone=True)))
CONFIG=('id','kind','enabled','threshold','schedule_minutes','config_version')
MAX_BYTES=16384


def encoded(value):
    try:return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
    except (ValueError,TypeError,UnicodeError):raise HTTPException(422,'Некорректное описание настройки правила') from None


def digest(value):return hashlib.sha256(encoded(value)).hexdigest()


def configuration(value):
    if not isinstance(value,dict) or set(value)!=set(CONFIG) or value['kind']!='stock_low' or not isinstance(value['id'],str) or not 1<=len(value['id'])<=100:return False
    return type(value['enabled']) is bool and type(value['threshold']) is int and 1<=value['threshold']<=1000000 and type(value['schedule_minutes']) is int and 0<=value['schedule_minutes']<=10080 and type(value['config_version']) is int and 1<=value['config_version']<=1000000000


def current(db,user,identity,lock=False):
    query=select(*(RULE.c[key] for key in CONFIG),RULE.c.next_run_at,RULE.c.last_run_at).where(RULE.c.tenant_id==user['tenant_id'],RULE.c.id==identity)
    if lock:query=query.with_for_update()
    row=db.execute(query).mappings().first()
    if row is None:raise HTTPException(404,'Правило не найдено')
    value={key:row[key] for key in CONFIG}
    if not configuration(value):raise HTTPException(422,'Зарегистрированная настройка правила требует проверки')
    return value,{'next_run_at':utc(row['next_run_at']).isoformat() if row['next_run_at'] else None,'last_run_at':utc(row['last_run_at']).isoformat() if row['last_run_at'] else None}


def metadata(row,current_version):
    return {'id':row.id,'rule_id':row.rule_id,'config_version':row.config_version,'action':row.action,'observed_at':utc(row.observed_at).isoformat(),
        'configured_at':utc(row.configured_at).isoformat() if row.configured_at else None,'source_note':row.source_note,
        'snapshot_hash':row.snapshot_hash,'request_hash':row.payload_hash,'is_current_version':row.config_version==current_version,
        'external_writes':0,'old_configuration_author_known':row.action!='observed_current'}


def valid(row):
    value=row.snapshot
    if not isinstance(value,dict) or set(value)!={'before','after','source_note','action','external_writes'} or value['action']!=row.action or value['source_note']!=row.source_note or value['external_writes']!=0:return False
    after=value['after'];before=value['before']
    if not configuration(after) or after['id']!=row.rule_id or after['config_version']!=row.config_version:return False
    if row.action=='observed_current':
        if before is not None or row.actor_hash is not None or row.configured_at is not None or row.config_version!=1:return False
    elif row.action=='configured':
        if not configuration(before) or before['id']!=row.rule_id or before['config_version']+1!=row.config_version or row.configured_at is None:return False
    else:return False
    return len(encoded(value))<=MAX_BYTES and digest(value)==row.snapshot_hash


def latest(db,tenant,identity):
    return evidence(db,tenant,identity)


def evidence(db,tenant,identity,evidence_id=None):
    from types import SimpleNamespace
    value=cast(Evidence.snapshot,String)
    size=func.octet_length(value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(value,LargeBinary))
    columns=[column for column in Evidence.__table__.columns if column.name!='snapshot']
    columns.append(case((size<=MAX_BYTES,Evidence.snapshot),else_=None).label('snapshot'))
    query=select(*columns).where(Evidence.tenant_id==tenant,Evidence.rule_id==identity)
    if evidence_id is not None:query=query.where(Evidence.id==evidence_id)
    row=db.execute(query.order_by(Evidence.config_version.desc()).limit(1)).mappings().first()
    return SimpleNamespace(**row) if row else None


def describe(db,user,identity):
    value,runtime=current(db,user,identity)
    last=latest(db,user['tenant_id'],identity)
    state=('not_recorded' if value['config_version']==1 else 'invalid_or_untracked') if last is None else 'available' if valid(last) and last.config_version==value['config_version'] and last.snapshot['after']==value else 'invalid_or_untracked'
    return {'configuration':value,'config_hash':digest(value),'runtime':runtime,'history_state':state,'latest_evidence_id':last.id if last and state=='available' else None,
        'configuration_version_basis':'explicit_config_only_runtime_bookkeeping_excluded','external_writes':0}


def append(db,user,value,before,body,action,at):
    note=body['source_note'] if action=='configured' else 'Observed existing configuration; original author and configured time unknown'
    snapshot={'before':before,'after':value,'source_note':note,'action':action,'external_writes':0}
    if len(encoded(snapshot))>MAX_BYTES or len(json.dumps(snapshot,ensure_ascii=True).encode())>MAX_BYTES:raise HTTPException(422,'Снимок настройки превышает 16 КиБ')
    actor=user.get('id')
    actor_hash=digest({'tenant':user['tenant_id'],'actor':actor}) if action=='configured' and isinstance(actor,str) and actor else None
    row=Evidence(tenant_id=user['tenant_id'],rule_id=value['id'],config_version=value['config_version'],action=action,actor_hash=actor_hash,
        observed_at=at,configured_at=at if action=='configured' else None,source_note=note,snapshot=snapshot,snapshot_hash=digest(snapshot),
        payload_hash=digest(body) if action=='configured' else None,idempotency_key=body['idempotency_key'] if action=='configured' else None)
    db.add(row);db.flush();return row


def save(db,user,identity,body):
    if 'automation.write' not in permissions(user):raise HTTPException(403,'Нет доступа к настройкам автоматизации')
    if db.get_bind().dialect.name=='sqlite':db.execute(update(RULE).where(False).values(threshold=RULE.c.threshold))
    before,_=current(db,user,identity,lock=True)
    prior=latest(db,user['tenant_id'],identity)
    if prior is not None and (not valid(prior) or prior.config_version!=before['config_version'] or prior.snapshot['after']!=before):raise HTTPException(409,'История настройки не соответствует текущему правилу')
    replay_id=db.scalar(select(Evidence.id).where(Evidence.tenant_id==user['tenant_id'],Evidence.rule_id==identity,Evidence.idempotency_key==body['idempotency_key']))
    replay=evidence(db,user['tenant_id'],identity,replay_id) if replay_id else None
    if replay:
        if not valid(replay) or replay.payload_hash!=digest(body):raise HTTPException(409,'Ключ настройки уже использован для другого запроса')
        return replay,True
    if before['config_version']!=body['version']:raise HTTPException(409,'Настройка правила изменилась; перечитайте актуальную версию')
    if before['config_version']>=1000000000:raise HTTPException(422,'Достигнут предел версии конфигурации')
    if prior is None and before['config_version']!=1:raise HTTPException(409,'Начальная версия настройки не зафиксирована')
    at=now()
    if prior is None:append(db,user,before,None,body,'observed_current',at)
    after={**before,'enabled':body['enabled'],'threshold':body['threshold'],'schedule_minutes':body['schedule_minutes'],'config_version':before['config_version']+1}
    if not configuration(after):raise HTTPException(422,'Некорректная настройка внутреннего правила')
    next_run=at if after['enabled'] and after['schedule_minutes'] else None
    changed=db.execute(update(RULE).where(RULE.c.tenant_id==user['tenant_id'],RULE.c.id==identity,RULE.c.config_version==body['version'])
        .values(enabled=after['enabled'],threshold=after['threshold'],schedule_minutes=after['schedule_minutes'],config_version=after['config_version'],next_run_at=next_run,updated_at=at))
    if changed.rowcount!=1:raise HTTPException(409,'Настройка правила изменилась во время сохранения')
    receipt=append(db,user,after,before,body,'configured',at)
    from .audit import log
    log(db,user,'automation.updated',{'rule_id':identity,'config_version':after['config_version'],'evidence_id':receipt.id})
    return receipt,False
