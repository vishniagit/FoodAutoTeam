"""Factual task status timeline. No commits, inference or savings.

Instrumented writers call change_status in their actual business transaction.
Only instrumented pending inserts may call record_created. Existing Task dates
never establish an observed creation/open interval in this fact stream.
"""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from hashlib import sha256
import json
import re
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select,update,func,inspect
from ..models import Task
from ..security import ROLES
from ..task_transition_models import TaskTransitionFact
from .task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX, task_predicates

STATUSES={'open','in_progress','waiting','done','cancelled'}
TERMINAL={'done','cancelled'}
MODES={'manual','domain_condition','rule'}
MAX_DURATION=timedelta(days=3650)
MAX_SUMMARY_DURATIONS=10000


def now():return datetime.now(timezone.utc)

def instant(value):
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None or not 1970<=value.year<=2100:
        raise ValueError('Aware supported UTC event instant required')
    return value.astimezone(timezone.utc)

def stored_instant(value):return instant(value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value)

def canonical(value):return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def validate(mode,source,actor):
    if mode not in MODES or not isinstance(source,str) or not re.fullmatch(r'[a-z][a-z0-9_.:-]{0,79}',source):raise ValueError('Explicit task fact mode/source required')
    if actor is not None and (not isinstance(actor,str) or not actor):raise ValueError('Invalid internal actor reference')

def version(value):
    if type(value) is not int or not 1<=value<=2147483647:raise ValueError('Exact task version required')


def payload(row):
    fields=('id','tenant_id','task_id','kind','task_role','task_type_code','from_status','to_status','old_version','new_version','event_at','created_at','mode','source_kind',
        'actor_hash','previous_id','previous_hash','interval_start_at','interval_basis','duration_us','unknown_reason')
    return {k:stored_instant(getattr(row,k)).isoformat() if k in ('event_at','created_at','interval_start_at') and getattr(row,k) is not None else getattr(row,k) for k in fields}

def check(row):
    if canonical(payload(row))!=row.fingerprint:raise HTTPException(409,'Нарушена целостность факта перехода')


def latest(db,tenant,identity):
    return db.scalar(select(TaskTransitionFact).where(TaskTransitionFact.tenant_id==tenant,TaskTransitionFact.task_id==identity)
        .order_by(TaskTransitionFact.new_version.desc()).limit(1))


def append(db,task,kind,previous_status,old_version,mode,source_kind,actor,at):
    validate(mode,source_kind,actor);at=instant(at);version(task.version)
    if task.status not in STATUSES or (previous_status is not None and previous_status not in STATUSES):raise ValueError('Unsupported task status')
    prior=latest(db,task.tenant_id,task.id)
    if prior:check(prior)
    if prior and (prior.new_version>=task.version or stored_instant(prior.event_at)>at):raise HTTPException(409,'Версия или время факта устарели')
    start=None;basis='unknown';reason='no_observed_interval_start';duration=None
    if kind=='created' and task.status not in TERMINAL:start=at;basis='observed_creation';reason=None
    elif previous_status in TERMINAL and task.status not in TERMINAL:start=at;basis='observed_reopen';reason=None
    elif prior and prior.to_status==previous_status and prior.new_version==old_version:
        start=stored_instant(prior.interval_start_at) if prior.interval_start_at else None;basis=prior.interval_basis;reason=prior.unknown_reason
    elif prior:reason='status_tracking_gap' if prior.to_status!=previous_status else 'unobserved_version_gap'
    if task.status in TERMINAL and start is not None:
        elapsed=at-start
        if elapsed<timedelta(0):raise ValueError('Negative observed interval')
        if elapsed>MAX_DURATION:reason='observed_interval_outside_supported_range'
        else:duration=(elapsed.days*86400+elapsed.seconds)*1000000+elapsed.microseconds;reason=None
    elif task.status not in TERMINAL:reason='interval_not_closed' if start is not None else reason
    row=TaskTransitionFact(id=str(uuid4()),tenant_id=task.tenant_id,task_id=task.id,kind=kind,from_status=previous_status,to_status=task.status,
        task_role=task.role if task.role in ROLES else None,
        task_type_code=task.type_code if isinstance(task.type_code,str) and len(task.type_code)<=80 else None,
        old_version=old_version,new_version=task.version,event_at=at,created_at=at,mode=mode,source_kind=source_kind,
        actor_hash=canonical({'tenant':task.tenant_id,'actor':actor}) if actor is not None else None,
        previous_id=prior.id if prior else None,previous_hash=prior.fingerprint if prior else None,
        interval_start_at=start,interval_basis=basis,duration_us=duration,unknown_reason=reason)
    row.fingerprint=canonical(payload(row));db.add(row);db.flush();return row


def record_created(db,task,*,mode,source_kind,actor=None,at=None):
    if not inspect(task).pending or task not in db.new:raise ValueError('Only a pending instrumented Task insert may establish observed creation')
    event_at=instant(at or now());db.flush()
    if task.version!=1:raise ValueError('Instrumented task creation requires initial version1')
    return append(db,task,'created',None,0,mode,source_kind,actor,event_at)


def change_status(db,task,expected_version,to_status,*,mode,source_kind,actor=None,at=None,allow_blocked=False):
    version(expected_version)
    if expected_version==2147483647:raise ValueError('Task version limit reached')
    validate(mode,source_kind,actor);event_at=instant(at or now())
    if task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX) and (mode != 'domain_condition' or source_kind != task.source):
        raise HTTPException(409, 'Измените состояние в плане запуска')
    if to_status not in STATUSES or to_status==task.status:raise ValueError('An actual distinct task status is required')
    if task.approval_state == 'in_review':raise HTTPException(409,'Завершите цепочку согласований')
    from .task_collaboration import ensure_can_close, blocked
    if to_status == 'in_progress' and blocked(db, task) and not allow_blocked: raise HTTPException(409, 'Задача ждёт блокирующую. Подтвердите «Всё равно начать»')
    if task.parent_id and to_status not in TERMINAL:
        parent = db.scalar(select(Task).where(Task.tenant_id == task.tenant_id, Task.id == task.parent_id))
        if parent is None or parent.status in TERMINAL: raise HTTPException(409, 'Сначала откройте родительскую задачу')
    if to_status in TERMINAL: ensure_can_close(db, task)
    before=task.status
    changed=db.execute(update(Task).where(Task.tenant_id==task.tenant_id,Task.id==task.id,Task.version==expected_version,Task.status==before)
        .values(status=to_status,version=expected_version+1),execution_options={'synchronize_session':False})
    if changed.rowcount!=1:raise HTTPException(409,'Задача изменилась до перехода')
    db.refresh(task)
    fact = append(db,task,'status_changed',before,expected_version,mode,source_kind,actor,event_at)
    if to_status in TERMINAL:
        from .task_collaboration import completed
        completed(db, task)
    return fact


def presented(row):
    fields=('id','task_id','kind','task_role','task_type_code','from_status','to_status','old_version','new_version','mode','source_kind','interval_basis','unknown_reason')
    return {**{k:getattr(row,k) for k in fields},'event_at':stored_instant(row.event_at).isoformat(),
        'duration_seconds':format(Decimal(row.duration_us)/Decimal(1000000),'.6f') if row.duration_us is not None else None,
        'immutable':True,'first_ever_closure_known':False}


def visible_query(user):
    return select(TaskTransitionFact).join(Task,(Task.id==TaskTransitionFact.task_id)&(Task.tenant_id==TaskTransitionFact.tenant_id)).where(*task_predicates(user))


def window(since,until,as_of):
    try:
        as_of=instant(as_of);until=instant(until) if until else as_of;since=instant(since) if since else until-timedelta(days=30)
        if not since<until<=as_of or until-since>timedelta(days=366):raise ValueError('Invalid observed period')
    except ValueError:raise HTTPException(422,'Укажите период с часовым поясом: начало включительно, конец исключительно, не более366дней и не позднее текущего времени') from None
    return since,until


def filtered(user,task_id,mode,to_status,since,until):
    query=visible_query(user).where(TaskTransitionFact.event_at>=since,TaskTransitionFact.event_at<until)
    if task_id is not None:query=query.where(TaskTransitionFact.task_id==task_id)
    if mode is not None:query=query.where(TaskTransitionFact.mode==mode)
    if to_status is not None:query=query.where(TaskTransitionFact.to_status==to_status)
    return query


def summary(db,user,query,as_of,since,until):
    events=query.where(TaskTransitionFact.kind=='status_changed')
    completed=(TaskTransitionFact.to_status=='done')
    known=completed & TaskTransitionFact.duration_us.is_not(None)
    count,total_done,total_cancelled,manual,domain,rule,durations,created,reopened=db.execute(events.with_only_columns(
        func.count(TaskTransitionFact.id),func.count().filter(completed),func.count().filter(TaskTransitionFact.to_status=='cancelled'),
        func.count().filter(TaskTransitionFact.mode=='manual'),func.count().filter(TaskTransitionFact.mode=='domain_condition'),func.count().filter(TaskTransitionFact.mode=='rule'),
        func.count().filter(known),func.count().filter(known & (TaskTransitionFact.interval_basis=='observed_creation')),
        func.count().filter(known & (TaskTransitionFact.interval_basis=='observed_reopen')))).one()
    average=None;reason='no_known_observed_intervals' if not durations else None
    if durations>MAX_SUMMARY_DURATIONS:reason='duration_summary_source_limit_exceeded'
    elif durations:
        values=db.scalars(events.where(known).with_only_columns(TaskTransitionFact.duration_us).limit(MAX_SUMMARY_DURATIONS)).all()
        total=sum((Decimal(value) for value in values),Decimal(0))
        average=format((Decimal(total)/Decimal(durations)/Decimal(1000000)).quantize(Decimal('.000001')),'.6f')
    return {'observed_status_events':count,'observed_done_events':total_done,'observed_cancelled_events':total_cancelled,
        'manual_status_events':manual,'domain_condition_status_events':domain,'rule_status_events':rule,
        'done_duration':{'known_events':durations,'unknown_events':total_done-durations,'average_seconds':average,
            'from_creation_events':created,'from_reopen_events':reopened,'basis':'observed_interval_to_done','missing_reason':reason},
        'scope':{'since':since.isoformat(),'until':until.isoformat()},'as_of':as_of.isoformat(),'tracking_start_policy':'facts_only_no_backfill',
        'legacy_audit_history_included':False,'duration_basis':'UTC elapsed wall-clock, not active work',
        'company_accepted':False,'saved_hours':None}
