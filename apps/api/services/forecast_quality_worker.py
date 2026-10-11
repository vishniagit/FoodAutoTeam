"""Unmounted opt-in weekly job preparation; caller integration is separate.

One job atomically saves quality evidence, its delivery reference and one head
notification. Manual policy.enabled never independently enables this worker.
"""
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from time import monotonic
from math import isfinite
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator
from sqlalchemy import select,update,text,or_
from sqlalchemy.orm import Session
from ..forecast_quality_job_models import ForecastQualityJob,ForecastQualityJobDelivery
from ..forecast_quality_models import ForecastQualityPolicy,ForecastQualityEvidence
from ..calendar_models import BusinessCalendar
from ..models import Notification
from . import forecast_quality_runtime as runtime,forecast_quality as pure
from .scoped_forecast import Scope
from .audit import log
from .pagination import utc
from .queue_health import error_code

MIN_INTERVAL_SECONDS=3600

class JobConfig(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=2147483646)
    manual_policy_version:StrictInt=Field(ge=1,le=2147483647)
    auto_enabled:StrictBool=False
    weekday:StrictInt=Field(default=0,ge=0,le=6)
    minute:StrictInt=Field(default=540,ge=0,le=1439)
    source_note:str=Field(min_length=3,max_length=500)
    @field_validator('source_note')
    @classmethod
    def source(cls,value):
        value=value.strip();pure.text(value,500)
        if len(value)<3:raise ValueError('Manual schedule source required')
        return value

@contextmanager
def transaction(engine):
    with engine.connect() as connection:
        if connection.dialect.name=='postgresql':connection=connection.execution_options(isolation_level='READ COMMITTED')
        previous_timeout=None
        with Session(connection) as db:
            try:
                if connection.dialect.name=='sqlite':
                    previous_timeout=db.scalar(text('PRAGMA busy_timeout'))
                    db.execute(text('PRAGMA busy_timeout=1000'));db.execute(text('BEGIN IMMEDIATE'))
                else:
                    db.execute(text("SET LOCAL lock_timeout='1000ms'"));db.execute(text("SET LOCAL statement_timeout='5000ms'"))
                    db.execute(text('LOCK TABLE skus,business_calendars,forecast_decisions,sales_days IN SHARE MODE'))
                yield db;db.commit()
            except Exception:db.rollback();raise
            finally:
                if previous_timeout is not None:connection.exec_driver_sql(f'PRAGMA busy_timeout={int(previous_timeout)}')

def present(row):
    if row is None:return {'configured':False,'version':0,'auto_enabled':False,'weekday':0,'minute':540,'source_note':None}
    return {'configured':True,**{k:getattr(row,k) for k in ('id','sku_id','version','auto_enabled','weekday','minute','source_note')},
        'manual_policy_id':row.manual_policy_id,'configured_timezone':row.configured_timezone,'calendar_version':row.calendar_version,
        'last_attempt_at':utc(row.last_attempt_at).isoformat() if row.last_attempt_at else None,'external_writes':0,'notification_role':'head'}

def configure(engine,user,sku,scope,body):
    runtime.access(user,True);pure.scope_data(scope)
    with transaction(engine) as db:
        runtime.owned_sku(db,user,sku);policy=runtime.policy_row(db,user,sku,scope,True)
        if policy is None or policy.version!=body.manual_policy_version:raise HTTPException(409,'Настройки ручной оценки изменились')
        if body.auto_enabled and not policy.enabled:raise HTTPException(409,'Сначала включите ручную оценку порога')
        row=db.scalar(select(ForecastQualityJob).where(ForecastQualityJob.tenant_id==user['tenant_id'],ForecastQualityJob.sku_id==sku,
            ForecastQualityJob.scope_hash==runtime.scope_hash(scope)).with_for_update())
        if (row.version if row else 0)!=body.version:raise HTTPException(409,'Расписание изменилось')
        calendar=db.execute(select(BusinessCalendar.timezone,BusinessCalendar.version).where(BusinessCalendar.tenant_id==user['tenant_id'])).first()
        zone=calendar.timezone if calendar else 'Europe/Moscow'
        if zone not in ('UTC','Europe/Moscow'):raise HTTPException(422,'Неподдерживаемый календарь')
        values={key:getattr(body,key) for key in ('auto_enabled','weekday','minute','source_note')}
        values.update(configured_timezone=zone,calendar_version=calendar.version if calendar else None)
        if row is None:
            row=ForecastQualityJob(tenant_id=user['tenant_id'],sku_id=sku,scope_hash=runtime.scope_hash(scope),manual_policy_id=policy.id,**values);db.add(row)
        else:
            changed=db.execute(update(ForecastQualityJob).where(ForecastQualityJob.id==row.id,ForecastQualityJob.tenant_id==user['tenant_id'],ForecastQualityJob.version==body.version)
                .values(**values,version=body.version+1,last_attempt_at=None,manual_policy_id=policy.id))
            if changed.rowcount!=1:raise HTTPException(409,'Расписание изменилось')
            db.refresh(row)
        db.flush();log(db,user,'forecast_quality.job_configured',{'id':row.id,'version':row.version,'auto_enabled':row.auto_enabled})
        instant=datetime.now(timezone.utc)
        status='disabled' if not row.auto_enabled else 'ready' if due(row,zone,instant) else 'waiting_for_schedule'
        return {**present(row),'scope':pure.scope_data(scope),'manual_policy_version':policy.version,'manual_policy_enabled':policy.enabled,
            'business_timezone':zone,'calendar_changed':False,'as_of':instant.isoformat(),'status':status}

def get_config(engine,user,sku,scope,instant=None):
    runtime.access(user);pure.scope_data(scope);instant=pure.instant(instant or datetime.now(timezone.utc))
    with runtime.transaction(engine) as db:
        runtime.owned_sku(db,user,sku)
        policy=runtime.policy_row(db,user,sku,scope)
        row=db.scalar(select(ForecastQualityJob).where(ForecastQualityJob.tenant_id==user['tenant_id'],ForecastQualityJob.sku_id==sku,
            ForecastQualityJob.scope_hash==runtime.scope_hash(scope)))
        calendar=db.execute(select(BusinessCalendar.timezone,BusinessCalendar.version).where(BusinessCalendar.tenant_id==user['tenant_id'])).first()
        zone=calendar.timezone if calendar else 'Europe/Moscow';version=calendar.version if calendar else None
        changed=row is not None and (row.configured_timezone!=zone or row.calendar_version!=version)
        status='disabled'
        if row and row.auto_enabled:
            status='manual_policy_unavailable' if policy is None or not policy.enabled else 'calendar_changed' if changed else 'ready' if due(row,zone,instant) else 'waiting_for_schedule'
        return {**present(row),'scope':pure.scope_data(scope),'manual_policy_version':policy.version if policy else 0,
            'manual_policy_enabled':policy.enabled if policy else False,'business_timezone':zone,'calendar_changed':changed,
            'as_of':instant.isoformat(),'status':status,'notification_role':'head','external_writes':0}


def due(row,zone,instant):
    if not row.auto_enabled:return False
    if type(row.weekday) is not int or not 0<=row.weekday<=6 or type(row.minute) is not int or not 0<=row.minute<=1439:raise ValueError('Invalid weekly schedule')
    if zone not in ('UTC','Europe/Moscow'):raise ValueError('Unsupported schedule timezone')
    local=instant.astimezone(ZoneInfo(zone))
    return local.weekday()>row.weekday or local.weekday()==row.weekday and local.hour*60+local.minute>=row.minute

def process(engine,candidate,instant):
    user={'id':'system:forecast-quality','tenant_id':candidate['tenant_id'],'roles':['head']}
    with transaction(engine) as db:
        policy=db.scalar(select(ForecastQualityPolicy).where(ForecastQualityPolicy.tenant_id==candidate['tenant_id'],
            ForecastQualityPolicy.id==candidate['manual_policy_id']).with_for_update().execution_options(populate_existing=True))
        row=db.scalar(select(ForecastQualityJob).where(ForecastQualityJob.tenant_id==candidate['tenant_id'],ForecastQualityJob.id==candidate['id'])
            .with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if row is None or not row.auto_enabled or row.version!=candidate['version'] or (utc(row.last_attempt_at) if row.last_attempt_at else None)!=candidate['last_attempt_at']:
            return 'skipped'
        if policy is None or policy.sku_id!=row.sku_id or policy.scope_hash!=row.scope_hash or not policy.enabled:
            row.last_attempt_at=instant;return 'manual_policy_unavailable'
        scope=Scope(**policy.scope)
        if runtime.scope_hash(scope)!=row.scope_hash:raise ValueError('Invalid policy scope')
        calendar=db.execute(select(BusinessCalendar.timezone,BusinessCalendar.version).where(BusinessCalendar.tenant_id==row.tenant_id)).first()
        zone=calendar.timezone if calendar else 'Europe/Moscow';calendar_version=calendar.version if calendar else None
        if row.configured_timezone!=zone or row.calendar_version!=calendar_version:
            row.last_attempt_at=instant;return 'calendar_changed'
        row.last_attempt_at=instant
        if not due(row,zone,instant):return 'not_due'
        context=pure.Context(row.tenant_id,row.sku_id,scope,zone,instant);week,_=pure.closed_week(context)
        prior=db.scalar(select(ForecastQualityJobDelivery.id).where(ForecastQualityJobDelivery.tenant_id==row.tenant_id,
            ForecastQualityJobDelivery.sku_id==row.sku_id,ForecastQualityJobDelivery.scope_hash==row.scope_hash,ForecastQualityJobDelivery.week_start==week))
        if prior is not None:return 'already_delivered'
        captured=runtime.calculate(db,user,row.sku_id,SimpleNamespace(scope=policy.scope,basis='weekly_forecast'),instant,True)
        if captured['policy']['version']!=policy.version or not captured['policy']['enabled'] or captured['report']['period']['from']!=week.isoformat():
            raise HTTPException(409,'Источники или ручная политика изменились')
        # Claim schedule version even on engines that ignore SELECT FOR UPDATE.
        changed=db.execute(update(ForecastQualityJob).where(ForecastQualityJob.id==row.id,ForecastQualityJob.tenant_id==row.tenant_id,
            ForecastQualityJob.version==candidate['version'],ForecastQualityJob.auto_enabled==True).values(last_attempt_at=instant))
        if changed.rowcount!=1:raise HTTPException(409,'Расписание изменилось')
        captured={**captured,'origin':'scheduled_weekly_job','auto_schedule_used':True}
        evidence_id=str(uuid4());notification_id=str(uuid4());delivery_id=str(uuid4())
        key='weekly-job:'+pure.canonical({'tenant':row.tenant_id,'sku':row.sku_id,'scope':row.scope_hash,'week':week.isoformat()})
        evidence=ForecastQualityEvidence(id=evidence_id,tenant_id=row.tenant_id,sku_id=row.sku_id,scope_hash=row.scope_hash,scope=policy.scope,
            basis='weekly_forecast',week_start=week,policy_version=policy.version,actor=user['id'],idempotency_key=key,
            request_hash=pure.canonical({'job_id':row.id,'week_start':week.isoformat(),'source_hash':captured['source_hash']}),
            source_hash=captured['source_hash'],preview_hash=captured['preview_hash'],snapshot=captured,created_at=instant)
        db.add(evidence)
        db.add(ForecastQualityJobDelivery(id=delivery_id,tenant_id=row.tenant_id,sku_id=row.sku_id,scope_hash=row.scope_hash,week_start=week,
            job_id=row.id,job_version=row.version,policy_version=policy.version,evidence_id=evidence_id,notification_id=notification_id,
            source_hash=captured['source_hash'],created_at=instant))
        db.add(Notification(id=notification_id,tenant_id=row.tenant_id,kind='forecast.quality.weekly',object_ref=evidence_id,role='head',
            title='Сохранён недельный срез качества прогноза: проверьте источники',created_at=instant))
        db.flush();log(db,user,'forecast_quality.weekly_delivered',{'id':delivery_id,'job_id':row.id,'evidence_id':evidence_id,'policy_version':policy.version})
        return 'created'

def tick(engine,instant=None,limit=10,budget_seconds=10,clock=monotonic):
    if type(limit) is not int or not 1<=limit<=25:raise ValueError('Weekly batch limit1..25 required')
    if type(budget_seconds) is not int or not 1<=budget_seconds<=30:raise ValueError('Cooperative budget1..30 seconds required')
    instant=pure.instant(instant or datetime.now(timezone.utc));started=clock()
    if not isinstance(started,(int,float)) or isinstance(started,bool) or not isfinite(started):raise ValueError('Invalid budget clock')
    cutoff=instant-timedelta(seconds=MIN_INTERVAL_SECONDS)
    with Session(engine) as db:
        candidates=db.execute(select(ForecastQualityJob.id,ForecastQualityJob.tenant_id,ForecastQualityJob.version,ForecastQualityJob.manual_policy_id,
            ForecastQualityJob.last_attempt_at).where(ForecastQualityJob.auto_enabled==True,or_(ForecastQualityJob.last_attempt_at.is_(None),ForecastQualityJob.last_attempt_at<=cutoff))
            .order_by(ForecastQualityJob.last_attempt_at.asc().nullsfirst(),ForecastQualityJob.id).limit(limit+1)).mappings().all()
    results={};errors={};attempted=0;failed=0;budget_exhausted=False
    for item in candidates[:limit]:
        elapsed=clock()-started
        if not isfinite(elapsed) or elapsed<0:raise ValueError('Invalid budget clock')
        if elapsed>=budget_seconds:budget_exhausted=True;break
        candidate={**item,'last_attempt_at':utc(item['last_attempt_at']) if item['last_attempt_at'] else None};attempted+=1
        try:
            state=process(engine,candidate,instant);results[state]=results.get(state,0)+1
        except Exception as error:
            failed+=1;code=error_code(error);errors[code]=errors.get(code,0)+1
            # Business effects rolled back; cooldown metadata is a separate CAS.
            try:
                with Session(engine) as db:
                    if db.get_bind().dialect.name=='postgresql':
                        db.execute(text("SET LOCAL lock_timeout='500ms'"));db.execute(text("SET LOCAL statement_timeout='1000ms'"))
                    prior=ForecastQualityJob.last_attempt_at.is_(None) if candidate['last_attempt_at'] is None else ForecastQualityJob.last_attempt_at==candidate['last_attempt_at']
                    db.execute(update(ForecastQualityJob).where(ForecastQualityJob.id==candidate['id'],ForecastQualityJob.tenant_id==candidate['tenant_id'],
                        ForecastQualityJob.version==candidate['version'],ForecastQualityJob.auto_enabled==True,prior).values(last_attempt_at=instant));db.commit()
            except Exception as mark_error:
                mark=error_code(mark_error);errors[mark]=errors.get(mark,0)+1
    return {'selected':min(len(candidates),limit),'attempted':attempted,'created':results.get('created',0),'failed':failed,
        'outcomes':results,'error_codes':errors,'has_more':len(candidates)>limit or budget_exhausted,'budget_exhausted':budget_exhausted,
        'cooperative_budget_seconds':budget_seconds,'limit':limit,'minimum_interval_seconds':MIN_INTERVAL_SECONDS,'external_writes':0}
