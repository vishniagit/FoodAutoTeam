"""Database queue with per-event savepoints; no broker or external metrics."""
from collections import defaultdict
from datetime import timedelta,timezone
import re
from fastapi import HTTPException
from sqlalchemy import select,update,or_,and_,text,func
from sqlalchemy.exc import DBAPIError,IntegrityError
from sqlalchemy.orm import Session
from ..models import SKU,Task,Rule,now
from ..workspace_models import OutboxEvent,Employee,IntegrationAccount
from ..queue_models import QueueSettings,QueueDelivery,WorkerCycle

DEFAULTS={'batch_size':100,'max_attempts':5,'max_requeues':3,'retry_seconds':30,'retry_cap_seconds':300,'heartbeat_stale_seconds':90}
ERROR_CODES={'DOMAIN_VALIDATION','INVALID_EVENT','DATA_CONFLICT','DATABASE_ERROR','HANDLER_ERROR','WORKER_ERROR'}


def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def error_code(error):
    if isinstance(error,HTTPException):return 'DOMAIN_VALIDATION'
    if isinstance(error,(ValueError,TypeError,KeyError)):return 'INVALID_EVENT'
    if isinstance(error,IntegrityError):return 'DATA_CONFLICT'
    if isinstance(error,DBAPIError):return 'DATABASE_ERROR'
    return 'HANDLER_ERROR'


def settings_dict(row):
    return {**{key:getattr(row,key) if row else value for key,value in DEFAULTS.items()},'version':row.version if row else 0}


def event_type(value):return value if re.fullmatch(r'[a-z][a-z0-9_.]{0,79}',value or '') else 'unclassified'


def process_batch(db,handler,instant=None,limit=100):
    instant=utc(instant or now());limit=min(100,max(1,limit))
    if db.bind.dialect.name=='postgresql':db.execute(text('SELECT pg_advisory_xact_lock(734560321)'))
    candidates=list(db.scalars(select(OutboxEvent).outerjoin(QueueDelivery,and_(
        QueueDelivery.event_id==OutboxEvent.id,QueueDelivery.tenant_id==OutboxEvent.tenant_id))
        .where(OutboxEvent.processed_at.is_(None),or_(QueueDelivery.id.is_(None),and_(
            QueueDelivery.state.in_(['pending','retry']),or_(QueueDelivery.next_attempt_at.is_(None),QueueDelivery.next_attempt_at<=instant))))
        .order_by(OutboxEvent.created_at,OutboxEvent.id).limit(limit).with_for_update(of=OutboxEvent,skip_locked=True)))
    configs={};tenant_counts=defaultdict(int);totals={'processed':0,'failed':0,'dead':0,'selected':len(candidates)}
    by_tenant=defaultdict(lambda:{'processed':0,'failed':0,'dead':0})
    for event in candidates:
        if event.tenant_id not in configs:
            configs[event.tenant_id]=settings_dict(db.scalar(select(QueueSettings).where(QueueSettings.tenant_id==event.tenant_id)))
        config=configs[event.tenant_id]
        if tenant_counts[event.tenant_id]>=config['batch_size']:continue
        tenant_counts[event.tenant_id]+=1
        delivery=db.scalar(select(QueueDelivery).where(QueueDelivery.tenant_id==event.tenant_id,
            QueueDelivery.event_id==event.id).with_for_update())
        if delivery is None:
            delivery=QueueDelivery(tenant_id=event.tenant_id,event_id=event.id);db.add(delivery);db.flush()
        if delivery.attempts>=config['max_attempts']:
            delivery.state='dead';delivery.next_attempt_at=None;delivery.version+=1
            totals['dead']+=1;by_tenant[event.tenant_id]['dead']+=1
            continue
        try:
            with db.begin_nested():
                won=db.execute(update(OutboxEvent).where(OutboxEvent.id==event.id,OutboxEvent.tenant_id==event.tenant_id,
                    OutboxEvent.processed_at.is_(None)).values(processed_at=instant),execution_options={'synchronize_session':False})
                if not won.rowcount:continue
                handler(db,event)
                db.flush()
        except Exception as error:
            if isinstance(error,DBAPIError) and error.connection_invalidated:raise
            delivery.attempts+=1;delivery.total_attempts+=1;delivery.version+=1
            delivery.last_error_code=error_code(error)
            delivery.state='dead' if delivery.attempts>=config['max_attempts'] else 'retry'
            delivery.next_attempt_at=None if delivery.state=='dead' else instant+timedelta(seconds=min(
                config['retry_cap_seconds'],config['retry_seconds']*2**(delivery.attempts-1)))
            totals['failed']+=1;by_tenant[event.tenant_id]['failed']+=1
            if delivery.state=='dead':totals['dead']+=1;by_tenant[event.tenant_id]['dead']+=1
        else:
            delivery.attempts+=1;delivery.total_attempts+=1;delivery.version+=1
            delivery.state='processed';delivery.next_attempt_at=None;delivery.last_error_code=''
            totals['processed']+=1;by_tenant[event.tenant_id]['processed']+=1
    return {**totals,'tenants':dict(by_tenant),'global_candidate_cap':100,
        'fairness':'Oldest eligible first; the global candidate cap can delay other tenants under a large backlog'}


def begin_cycle(engine,tenant_ids=None,instant=None):
    instant=utc(instant or now())
    with Session(engine) as db:
        if tenant_ids is None:
            tenant_ids=set()
            from ..digest_models import DigestSchedule
            for model in (SKU,Task,Rule,OutboxEvent,Employee,IntegrationAccount,QueueSettings,DigestSchedule):
                tenant_ids.update(db.scalars(select(model.tenant_id).distinct()))
        result={}
        for tenant in sorted(set(tenant_ids)):
            row=WorkerCycle(tenant_id=tenant,started_at=instant);db.add(row);db.flush();result[tenant]=row.id
        db.commit();return result


def finish_cycle(engine,cycles,success,error=None,tenant_summaries=None,instant=None):
    instant=utc(instant or now())
    code=error_code(error) if isinstance(error,Exception) else error if error in ERROR_CODES else 'WORKER_ERROR'
    with Session(engine) as db:
        for tenant,identity in cycles.items():
            row=db.scalar(select(WorkerCycle).where(WorkerCycle.id==identity,WorkerCycle.tenant_id==tenant,
                WorkerCycle.status=='running').with_for_update())
            if not row:continue
            row.finished_at=instant;row.status='succeeded' if success else 'failed';row.error_code='' if success else code
            provided=(tenant_summaries or {}).get(tenant,{})
            row.summary={key:value for key,value in provided.items() if key in {'processed','failed','dead'}
                and isinstance(value,int) and value>=0}
        db.commit()


def health(db,tenant,instant=None):
    instant=utc(instant or now());config=settings_dict(db.scalar(select(QueueSettings).where(QueueSettings.tenant_id==tenant)))
    cycles=list(db.scalars(select(WorkerCycle).where(WorkerCycle.tenant_id==tenant).order_by(WorkerCycle.started_at.desc(),WorkerCycle.id).limit(10)))
    latest=cycles[0] if cycles else None
    beat=utc(latest.finished_at or latest.started_at) if latest else None
    age=max(0,int((instant-beat).total_seconds())) if beat else None
    conditions=[OutboxEvent.tenant_id==tenant,OutboxEvent.processed_at.is_(None)]
    joined=and_(QueueDelivery.event_id==OutboxEvent.id,QueueDelivery.tenant_id==OutboxEvent.tenant_id)
    pending_count=db.scalar(select(func.count()).select_from(OutboxEvent).where(*conditions))
    oldest=db.scalar(select(func.min(OutboxEvent.created_at)).where(*conditions))
    types=list(db.execute(select(OutboxEvent.event_type,func.count()).where(*conditions)
        .group_by(OutboxEvent.event_type).order_by(OutboxEvent.event_type).limit(101)))
    by_type=defaultdict(int)
    for kind,count in types[:100]:by_type[event_type(kind)]+=count
    retry=db.scalar(select(func.count()).select_from(OutboxEvent).join(QueueDelivery,joined)
        .where(*conditions,QueueDelivery.state=='retry'))
    dead_count=db.scalar(select(func.count()).select_from(OutboxEvent).join(QueueDelivery,joined)
        .where(*conditions,QueueDelivery.state=='dead'))
    dead_rows=list(db.execute(select(QueueDelivery,OutboxEvent.event_type).join(OutboxEvent,joined)
        .where(*conditions,QueueDelivery.state=='dead').order_by(QueueDelivery.created_at,QueueDelivery.id).limit(100)))
    dead=[{'id':delivery.id,'event_id':delivery.event_id,'event_type':event_type(kind),
        'attempts':delivery.attempts,'total_attempts':delivery.total_attempts,'error_code':delivery.last_error_code,
        'requeues':delivery.requeues,'version':delivery.version} for delivery,kind in dead_rows]
    return {'settings':config,'as_of':instant.isoformat(),'backend':'database_local_subscriber','worker':{
        'status':'unknown' if latest is None else 'stale' if age>config['heartbeat_stale_seconds'] else latest.status,
        'age_seconds':age,'latest_error_code':latest.error_code if latest else None,
        'cycles':[{'id':row.id,'started_at':row.started_at,'finished_at':row.finished_at,'status':row.status,
            'error_code':row.error_code,'summary':row.summary} for row in cycles]},
        'outbox':{'pending':pending_count,'retry':retry,'dead':dead_count,
            'oldest_age_seconds':max(0,int((instant-utc(oldest)).total_seconds())) if oldest else None,
            'by_type':dict(sorted(by_type.items())),'event_types_truncated':len(types)>100,'dead_letters':dead,'dead_letters_truncated':dead_count>100},
        'limitations':'Local database queue; global candidate cap 100, oldest eligible first, no guaranteed tenant fairness. Heartbeat is a recorded cycle across worker instances, not proof of host liveness. No Redis/Celery or external monitoring. Worker cycle metadata is retained without automatic deletion; configure technical retention before sustained large-scale operation (about 5760 cycles/day/tenant at 15-second cadence).'}
