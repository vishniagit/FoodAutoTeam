"""Prepared local manual surveys and immutable monthly summaries; no scheduler."""
from ..security import effective_roles
from collections import defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, DBAPIError
from sqlalchemy.orm import Session
from ..calendar_models import BusinessCalendar
from ..effort_models import TaskEffort
from ..models import Task
from ..monthly_adoption_models import MonthlyAdoptionReport, MonthlySurveyEvidence
from ..norm_models import TaskTimeNorm
from ..security import permissions
from . import adoption_report as pure
from .audit import log


def now():return datetime.now(timezone.utc)


def digest(value):return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def bounded_body(body):
    value=body.model_dump(mode='json')
    if len(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode())>pure.MAX_BYTES:raise HTTPException(413,'Тело анкеты или отчёта превышает2MiB')
    return value


def finish_auth_reads(db):
    if db.new or db.dirty or db.deleted:raise RuntimeError('Authentication session contains pending writes')
    db.rollback()


def own_role(user,role,write=False):
    if role not in effective_roles(user) or role not in pure.ROLES:raise HTTPException(403,'Можно ответить только за свою текущую роль')
    if write and ('tasks.write' not in permissions(user) or role=='viewer'):raise HTTPException(403,'Роль не может записывать анкету')
    if role=='finance' and 'finance.read' not in permissions(user):raise HTTPException(403,'Нет доступа к финансовой роли')


def manager(user):
    if not effective_roles(user)&{'head','admin'} or 'finance.read' not in permissions(user):raise HTTPException(403,'Месячный отчёт доступен руководителю или администратору с финансовым доступом')


@contextmanager
def transaction(engine,write=False):
    with engine.connect() as connection:
        if connection.dialect.name=='postgresql':connection=connection.execution_options(isolation_level='REPEATABLE READ')
        with Session(connection) as db:
            try:
                if connection.dialect.name=='sqlite':db.execute(text('BEGIN IMMEDIATE' if write else 'BEGIN'))
                yield db
                if write:db.commit()
                else:db.rollback()
            except IntegrityError:
                db.rollback();raise HTTPException(409,'Конкурентная запись: обновите историю и повторите с тем же ключом') from None
            except DBAPIError as error:
                db.rollback()
                if getattr(error.orig,'sqlstate',None) in {'40001','40P01'}:raise HTTPException(409,'Конкурентное изменение источников: повторите запрос с тем же ключом') from None
                raise
            except Exception:
                db.rollback();raise


def context(db,tenant,month,instant,lock=False):
    if lock and db.bind.dialect.name=='postgresql':
        # Stable default calendar too; first calendar creation is a source change.
        db.execute(text('LOCK TABLE business_calendars IN SHARE MODE'))
    row=db.execute(select(BusinessCalendar.timezone,BusinessCalendar.version).where(BusinessCalendar.tenant_id==tenant)).first()
    zone=row.timezone if row else 'Europe/Moscow'
    try:pure.freeze(month,zone,instant)
    except ValueError as error:raise HTTPException(422,str(error)) from None
    return zone,{'timezone':zone,'version':row.version if row else None}


def parse_survey(value):
    return pure.SurveyEvidence(**{**value,'business_month':date.fromisoformat(value['business_month']),
        'reported_at':datetime.fromisoformat(value['reported_at']),
        'subjective_saved_hours':Decimal(value['subjective_saved_hours']) if value['subjective_saved_hours'] is not None else None})


def survey_present(row):
    value=dict(row.evidence);value.pop('actor_ref',None)
    return {'id':row.id,'revision':row.revision,'evidence_hash':row.evidence_hash,'created_at':row.created_at.isoformat(),'answer':value,
        'timezone':row.timezone,'calendar_version':row.calendar_version,
        'basis':'own_role_manual_self_report_not_company_or_financial_verification'}


def submit(engine,user,body):
    own_role(user,body.role,True);request=bounded_body(body);request_hash=digest(request)
    with transaction(engine,True) as db:
        old=db.scalar(select(MonthlySurveyEvidence).where(MonthlySurveyEvidence.tenant_id==user['tenant_id'],
            MonthlySurveyEvidence.actor==user['id'],MonthlySurveyEvidence.idempotency_key==body.idempotency_key))
        if old:
            if old.request_hash!=request_hash:raise HTTPException(409,'Ключ уже использован для другой анкеты')
            return {**survey_present(old),'unchanged':True}
        instant=now();zone,calendar=context(db,user['tenant_id'],body.business_month,instant,True)
        if db.bind.dialect.name=='postgresql':
            key=int(digest([user['tenant_id'],user['id'],body.role,body.business_month.isoformat()])[:16],16)
            db.execute(text('SELECT pg_advisory_xact_lock(:key)'),{'key':key if key<2**63 else key-2**64})
        latest=db.scalar(select(MonthlySurveyEvidence).where(MonthlySurveyEvidence.tenant_id==user['tenant_id'],
            MonthlySurveyEvidence.actor==user['id'],MonthlySurveyEvidence.role==body.role,MonthlySurveyEvidence.business_month==body.business_month)
            .order_by(MonthlySurveyEvidence.revision.desc()).limit(1))
        if body.expected_revision!=(latest.revision if latest else 0) or body.previous_hash!=(latest.evidence_hash if latest else None):raise HTTPException(409,'Исправление требует текущую ревизию и её хеш')
        evidence=pure.SurveyEvidence(str(uuid4()),'actor:'+sha256(user['id'].encode()).hexdigest(),body.role,body.business_month,
            body.expected_revision+1,body.previous_hash,body.reported_at or instant,body.used_platform,body.usefulness,
            body.subjective_saved_hours,body.source_ref,body.note,body.correction_reason)
        try:
            pure.validate_survey(evidence,body.business_month,instant,zone)
            if latest and evidence.reported_at<parse_survey(latest.evidence).reported_at:raise ValueError('Correction observation precedes earlier evidence')
        except ValueError as error:raise HTTPException(422,str(error)) from None
        frozen=pure.freeze(body.business_month,zone,instant,surveys=[evidence] if latest is None else (),source_complete=True)
        value=pure._primitive(pure.asdict(evidence)) if latest else frozen['inputs']['surveys'][0]
        row=MonthlySurveyEvidence(id=evidence.id,tenant_id=user['tenant_id'],actor=user['id'],role=body.role,business_month=body.business_month,
            timezone=zone,calendar_version=calendar['version'],
            revision=evidence.revision,previous_hash=body.previous_hash,evidence_hash=pure.evidence_hash(evidence),request_hash=request_hash,
            idempotency_key=body.idempotency_key,evidence=value,created_at=instant)
        db.add(row);log(db,user,'monthly_adoption.survey_recorded',{'id':row.id,'role':row.role,'month':body.business_month.isoformat(),'revision':row.revision})
        return {**survey_present(row),'unchanged':False}


def capture_source(db,user,body,instant,lock=False):
    tenant=user['tenant_id'];month=body.business_month;zone,calendar=context(db,tenant,month,instant,lock)
    try:
        pure.freeze(month,zone,instant,expected_roles=tuple(body.expected_roles),role_scope_source=body.role_scope_source)
        keys=set()
        for count in body.normative_counts:
            pure._role(count.role);pure._opaque(count.type_code,80);pure._text(count.source_ref,3,500)
            key=(count.role,count.type_code)
            if key in keys:raise ValueError('Ambiguous repeated normative count')
            keys.add(key)
    except ValueError as error:raise HTTPException(422,str(error)) from None
    end=date(month.year+int(month.month==12),1 if month.month==12 else month.month+1,1)
    surveys=db.execute(select(MonthlySurveyEvidence.id,MonthlySurveyEvidence.evidence_hash,MonthlySurveyEvidence.evidence,
        MonthlySurveyEvidence.timezone,MonthlySurveyEvidence.calendar_version)
        .where(MonthlySurveyEvidence.tenant_id==tenant,MonthlySurveyEvidence.business_month==month)
        .order_by(MonthlySurveyEvidence.id).limit(1001)).all()
    columns=(TaskEffort.id,TaskEffort.task_id,TaskEffort.role,TaskEffort.type_code,TaskEffort.worked_on,TaskEffort.minutes,
        TaskEffort.final_for_task,TaskEffort.baseline_snapshot,TaskEffort.version,Task.status.label('task_status'),Task.version.label('task_version'))
    rows=db.execute(select(*columns).outerjoin(Task,(Task.id==TaskEffort.task_id)&(Task.tenant_id==tenant))
        .where(TaskEffort.tenant_id==tenant,TaskEffort.status=='active',TaskEffort.worked_on>=month,TaskEffort.worked_on<end)
        .order_by(TaskEffort.id).limit(1001)).all()
    complete=len(surveys)+len(rows)+len(body.normative_counts)<=1000;points=[];norms=[];versions={'calendar':calendar,'effort':[],'surveys':[],'norms':[],
        'blockers':[] if complete else ['monthly_source_record_limit_exceeded'],
        'declared_normative_counts':[count.model_dump(mode='json') for count in body.normative_counts]}
    if complete:
        task_ids={row.task_id for row in rows}
        all_ops=db.execute(select(TaskEffort.id,TaskEffort.task_id).where(TaskEffort.tenant_id==tenant,TaskEffort.status=='active',TaskEffort.task_id.in_(task_ids))
            .order_by(TaskEffort.id).limit(1001)).all() if task_ids else []
        if len(all_ops)>1000:complete=False;versions['blockers'].append('task_operation_source_limit_exceeded')
        groups=defaultdict(list)
        for row in rows:groups[row.task_id].append(row)
        for identity,group in groups.items():
            first=group[0]
            if any((r.role,r.type_code)!=(first.role,first.type_code) for r in group):complete=False;versions['blockers'].append('inconsistent_effort_role_type');continue
            baseline=first.baseline_snapshot;amount=None;period=None;basis=None
            if baseline:
                try:
                    amount=Decimal(baseline['minutes_per_task']);period=date.fromisoformat(baseline['period_end']);basis=baseline['basis']
                    if not amount.is_finite() or not 0<=amount<=100000:raise ValueError('Invalid baseline')
                except (KeyError,ValueError,TypeError,ArithmeticError):amount=None;period=None;basis=None
            points.append(pure.MeasuredTaskPoint(identity,first.role,first.type_code,month,min(r.worked_on for r in group),max(r.worked_on for r in group),
                sum((r.minutes for r in group),Decimal(0)),{r.id for r in group}=={r.id for r in all_ops if r.task_id==identity},
                first.task_status=='done' and any(r.final_for_task for r in group),all(r.baseline_snapshot==baseline for r in group),
                amount,period,basis,'registered_effort_record',max(r.version for r in group)))
        versions['effort']=[[r.id,r.version,r.task_status,r.task_version] for r in rows]
        versions['surveys']=[[r.id,r.evidence_hash,r.timezone,r.calendar_version] for r in surveys]
        codes={r.type_code for r in body.normative_counts}
        norm_rows={r.code:r for r in db.execute(select(TaskTimeNorm.id,TaskTimeNorm.code,TaskTimeNorm.minutes,TaskTimeNorm.enabled,TaskTimeNorm.version)
            .where(TaskTimeNorm.tenant_id==tenant,TaskTimeNorm.code.in_(codes)).limit(1001))} if codes else {}
        for count in body.normative_counts:
            row=norm_rows.get(count.type_code)
            if row is None or not row.enabled:complete=False;versions['blockers'].append('unavailable_current_norm');continue
            norms.append(pure.NormativeEstimate(row.id+':'+count.role,count.role,count.type_code,month,count.operation_count,row.minutes,row.version,'manually_declared',count.source_ref))
            versions['norms'].append([row.id,row.version])
    try:
        snapshot=pure.freeze(month,zone,instant,surveys=[parse_survey(r.evidence) for r in surveys] if complete else (),measurements=points,norms=norms,
            expected_roles=tuple(body.expected_roles),role_scope_source=body.role_scope_source,source_complete=complete)
    except (ValueError,TypeError,KeyError,ArithmeticError):
        versions['blockers'].append('invalid_registered_source')
        snapshot=pure.freeze(month,zone,instant,expected_roles=tuple(body.expected_roles),role_scope_source=body.role_scope_source,source_complete=False)
    versions['blockers']=sorted(set(versions['blockers']))
    # Private source versions never become public hashes for ordinary survey authors.
    source_hash=digest({'inputs':snapshot['inputs'],'source_versions':versions})
    return snapshot,versions,source_hash


def report_present(row):
    return {'id':row.id,'business_month':row.business_month.isoformat(),'timezone':row.timezone,'captured_at':row.created_at.isoformat(),
        'source_hash':row.source_hash,'report':row.snapshot['result'],'replay':pure.replay(row.snapshot),'company_accepted':False,
        'source_status':{'complete':row.snapshot['inputs']['source_complete'],'blockers':row.source_versions['blockers']},
        'source_basis':'registered_effort_current_task_status_and_manual_surveys_not_historical_completion_timestamp'}


def preview(engine,user,body):
    manager(user);bounded_body(body)
    with transaction(engine) as db:
        snapshot,versions,source_hash=capture_source(db,user,body,now())
        return {'business_month':body.business_month.isoformat(),'timezone':snapshot['inputs']['timezone'],'source_hash':source_hash,
            'report':snapshot['result'],'company_accepted':False,'captured_at':snapshot['validation_as_of_utc'],
            'source_status':{'complete':snapshot['inputs']['source_complete'],'blockers':versions['blockers']}}


def record(engine,user,body):
    manager(user);request=bounded_body(body);request_hash=digest(request)
    with transaction(engine,True) as db:
        row=db.scalar(select(MonthlyAdoptionReport).where(MonthlyAdoptionReport.tenant_id==user['tenant_id'],MonthlyAdoptionReport.idempotency_key==body.idempotency_key))
        if row:
            if row.request_hash!=request_hash:raise HTTPException(409,'Ключ уже использован для другого отчёта')
            return {**report_present(row),'unchanged':True}
        instant=now();snapshot,versions,source_hash=capture_source(db,user,body,instant,True)
        if source_hash!=body.expected_source_hash:raise HTTPException(409,'Источники отчёта изменились: обновите предпросмотр')
        if len(json.dumps({'snapshot':snapshot,'versions':versions},ensure_ascii=False).encode())>pure.MAX_BYTES:raise HTTPException(422,'Замороженные источники превышают2MiB')
        row=MonthlyAdoptionReport(id=str(uuid4()),tenant_id=user['tenant_id'],actor=user['id'],business_month=body.business_month,
            timezone=snapshot['inputs']['timezone'],idempotency_key=body.idempotency_key,request_hash=request_hash,source_hash=source_hash,
            snapshot=snapshot,source_versions=versions,created_at=instant)
        db.add(row);log(db,user,'monthly_adoption.report_recorded',{'id':row.id,'month':body.business_month.isoformat(),'state':snapshot['result']['state']})
        return {**report_present(row),'unchanged':False}
