"""Manual scoped weekly quality policy and append-only evidence; no worker.

Read previews use one repeatable-read snapshot on PostgreSQL. Recording holds
source table SHARE locks before reads; SQLite serializes writes with IMMEDIATE.
Only registered demand counts are exposed, never financial scenario inputs.
"""
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..calendar_models import BusinessCalendar
from ..forecast_quality_models import ForecastQualityPolicy, ForecastQualityEvidence
from ..models import SKU
from ..security import permissions
from . import forecast_quality as pure, forecast_quality_source as adapter
from .scoped_forecast import Scope
from .audit import log


def now():return datetime.now(timezone.utc)

def finish_auth_reads(db):
    if db.new or db.dirty or db.deleted:raise RuntimeError('Authentication session has pending writes')
    db.rollback()


def access(user,write=False):
    if 'procurement.read' not in permissions(user):raise HTTPException(403,'Нет доступа к прогнозам закупок')
    if write and 'automation.write' not in permissions(user):raise HTTPException(403,'Нет права настройки автоматизации')


def scope_of(body):
    value=body.scope.model_dump() if hasattr(body.scope,'model_dump') else body.scope
    scope=Scope(**value);pure.scope_data(scope)
    return scope


def scope_hash(scope):return pure.canonical(pure.scope_data(scope))


@contextmanager
def transaction(engine,write=False):
    with engine.connect() as connection:
        if connection.dialect.name=='postgresql':connection=connection.execution_options(isolation_level='READ COMMITTED' if write else 'REPEATABLE READ')
        with Session(connection) as db:
            try:
                if connection.dialect.name=='sqlite':db.execute(text('BEGIN IMMEDIATE' if write else 'BEGIN'))
                elif write:
                    # Source writers finish before reads; no actor-wide snapshot or private data is returned.
                    db.execute(text('LOCK TABLE skus,business_calendars,forecast_decisions,sales_days IN SHARE MODE'))
                else:db.execute(text('SET TRANSACTION READ ONLY'))
                yield db
                if write:db.commit()
                else:db.rollback()
            except IntegrityError:
                db.rollback();raise HTTPException(409,'Конкурентная запись: повторите запрос с прежним ключом') from None
            except Exception:
                db.rollback();raise


def owned_sku(db,user,identity):
    row=db.execute(select(SKU.id,SKU.code,SKU.name).where(SKU.tenant_id==user['tenant_id'],SKU.id==identity)).first()
    if row is None:raise HTTPException(404,'Товар не найден')
    return row


def policy_row(db,user,sku,scope,lock=False):
    query=select(ForecastQualityPolicy).where(ForecastQualityPolicy.tenant_id==user['tenant_id'],ForecastQualityPolicy.sku_id==sku,
        ForecastQualityPolicy.scope_hash==scope_hash(scope))
    row=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is not None and row.scope!=pure.scope_data(scope):raise HTTPException(409,'Нарушена целостность области настроек')
    return row


def policy_present(row,scope):
    if row is None:return {'configured':False,'version':0,'enabled':False,'scope':pure.scope_data(scope),
        'threshold_pct':'30','min_samples':5,'source_note':None,'automation_active':False}
    return {'configured':True,**pure.policy_data(pure.Policy(row.version,row.source_note,row.enabled,row.threshold_pct,row.min_samples)),
        'scope':row.scope,'automation_active':False}


def get_policy(engine,user,sku,scope):
    access(user)
    with transaction(engine) as db:
        owned_sku(db,user,sku)
        return policy_present(policy_row(db,user,sku,scope),scope)


def set_policy(engine,user,sku,body):
    access(user,True);scope=scope_of(body)
    config=pure.policy_data(pure.Policy(max(1,body.version),body.source_note,body.enabled,body.threshold_pct,body.min_samples))
    with transaction(engine,True) as db:
        owned_sku(db,user,sku);row=policy_row(db,user,sku,scope,True)
        if (row.version if row else 0)!=body.version:raise HTTPException(409,'Настройки изменились: перечитайте версию')
        if row is None:
            row=ForecastQualityPolicy(tenant_id=user['tenant_id'],sku_id=sku,scope_hash=scope_hash(scope),scope=pure.scope_data(scope),
                enabled=body.enabled,threshold_pct=Decimal(config['threshold_pct']),min_samples=body.min_samples,source_note=config['source_note'])
            db.add(row)
        else:
            changed=db.execute(update(ForecastQualityPolicy).where(ForecastQualityPolicy.id==row.id,
                ForecastQualityPolicy.tenant_id==user['tenant_id'],ForecastQualityPolicy.version==body.version).values(
                    version=body.version+1,enabled=body.enabled,threshold_pct=Decimal(config['threshold_pct']),
                    min_samples=body.min_samples,source_note=config['source_note']))
            if changed.rowcount!=1:raise HTTPException(409,'Настройки изменились')
            db.refresh(row)
        db.flush();log(db,user,'forecast_quality.policy_saved',{'id':row.id,'sku_id':sku,'version':row.version,'enabled':row.enabled})
        return policy_present(row,scope)


def calculate(db,user,sku,body,instant,lock=False):
    scope=scope_of(body);owned_sku(db,user,sku);row=policy_row(db,user,sku,scope,lock)
    calendar=db.execute(select(BusinessCalendar.timezone,BusinessCalendar.version).where(BusinessCalendar.tenant_id==user['tenant_id'])).first()
    zone=calendar.timezone if calendar else 'Europe/Moscow'
    context=pure.Context(user['tenant_id'],sku,scope,zone,instant)
    policy=pure.Policy(row.version,row.source_note,row.enabled,row.threshold_pct,row.min_samples) if row else pure.Policy(1,'Настройки не сохранены',False)
    try:
        saved,metadata,labels=adapter.saved_source(db,context,body.basis)
        if body.basis=='weekly_forecast':
            actual,actual_metadata=adapter.actual_source(db,context,labels)
            report=pure.evaluate_week(context,policy,saved,actual)
        else:
            actual_metadata=None;report=pure.evaluate_backtest(context,policy,saved)
    except (ValueError,KeyError,TypeError,OverflowError):raise HTTPException(422,'Сохранённый источник не соответствует проверяемому формату') from None
    config=policy_present(row,scope)
    calendar_snapshot={'timezone':zone,'version':calendar.version if calendar else None}
    source_hash=pure.canonical({'tenant_id':user['tenant_id'],'sku_id':sku,'policy':config,
        'calendar':calendar_snapshot,'report_hash':report['evidence_hash'],
        'saved':metadata,'actual':actual_metadata})
    if row is None:report['reasons']=sorted(set(report['reasons']+['policy_not_configured']))
    preview_hash=pure.canonical({'source_hash':source_hash,'basis':body.basis,'period':report['period']})
    return {'sku_id':sku,'scope':pure.scope_data(scope),'basis':body.basis,'policy':config,'report':report,
        'sources':{'saved':metadata,'actual':actual_metadata},'source_context':{'calendar':calendar_snapshot},'source_hash':source_hash,'preview_hash':preview_hash,
        'as_of':instant.isoformat(),'read_only':True,'external_writes':0,'automation_active':False}


def sanitized(value):
    # Never expose raw registered labels, date-level source rows or private actor identity.
    report={key:item for key,item in value['report'].items() if key!='source'}
    return {**value,'report':report}


def preview(engine,user,sku,body):
    access(user)
    with transaction(engine) as db:return sanitized(calculate(db,user,sku,body,now()))


def record(engine,user,sku,body):
    access(user,True);scope=scope_of(body);request_hash=pure.canonical({'sku_id':sku,**body.model_dump(mode='json')})
    with transaction(engine,True) as db:
        owned_sku(db,user,sku)
        if db.get_bind().dialect.name=='postgresql':
            key=int(pure.canonical({'tenant':user['tenant_id'],'actor':user['id'],'key':body.idempotency_key})[:16],16)%(2**63)
            db.execute(text('SELECT pg_advisory_xact_lock(:key)'),{'key':key})
        prior=db.scalar(select(ForecastQualityEvidence).where(ForecastQualityEvidence.tenant_id==user['tenant_id'],
            ForecastQualityEvidence.actor==user['id'],ForecastQualityEvidence.idempotency_key==body.idempotency_key))
        if prior is not None:
            if prior.request_hash!=request_hash:raise HTTPException(409,'Ключ уже использован с другими параметрами')
            return present(db,user,owned_evidence(db,user,prior.id),True)
        captured=calculate(db,user,sku,body,now(),True)
        if not captured['policy']['configured'] or captured['policy']['version']!=body.policy_version:
            raise HTTPException(409,'Изменилась версия настроек')
        if captured['report']['period']['from']!=body.week_start.isoformat() or captured['preview_hash']!=body.preview_hash:
            raise HTTPException(409,'Изменились неделя или источники: повторите предпросмотр')
        evidence=ForecastQualityEvidence(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku,scope_hash=scope_hash(scope),
            scope=pure.scope_data(scope),basis=body.basis,week_start=body.week_start,policy_version=body.policy_version,
            actor=user['id'],idempotency_key=body.idempotency_key,request_hash=request_hash,source_hash=captured['source_hash'],
            preview_hash=captured['preview_hash'],snapshot=captured,created_at=now())
        db.add(evidence);db.flush()
        log(db,user,'forecast_quality.recorded',{'id':evidence.id,'sku_id':sku,'policy_version':body.policy_version,'source_hash':evidence.source_hash})
        return {**sanitized(captured),'id':evidence.id,'created_at':evidence.created_at.isoformat(),'immutable':True,
            'unchanged':False,'source_current':True,'read_only':False}


def owned_evidence(db,user,identity):
    row=db.scalar(select(ForecastQualityEvidence).where(ForecastQualityEvidence.tenant_id==user['tenant_id'],ForecastQualityEvidence.id==identity))
    if row is None:raise HTTPException(404,'Срез не найден')
    try:
        pure.canonical(row.snapshot)
        if pure.canonical(row.snapshot['scope'])!=row.scope_hash or row.snapshot['preview_hash']!=row.preview_hash or row.snapshot['source_hash']!=row.source_hash:
            raise HTTPException(409,'Нарушена целостность сохранённого среза')
        report=row.snapshot['report']
        expected=pure.canonical({'tenant_id':row.tenant_id,'sku_id':row.sku_id,**{k:v for k,v in report.items() if k!='evidence_hash'}})
        # Missing-policy records cannot be saved; configured pure hashes are reproducible.
        if row.policy_version!=report['policy']['version'] or row.week_start.isoformat()!=report['period']['from'] or report['scope']!=row.scope:
            raise HTTPException(409,'Нарушена привязка периода или настроек')
        if expected!=report['evidence_hash']:raise HTTPException(409,'Нарушена целостность отчёта')
        captured=row.snapshot
        expected_source=pure.canonical({'tenant_id':row.tenant_id,'sku_id':row.sku_id,'policy':captured['policy'],
            'calendar':captured['source_context']['calendar'],'report_hash':report['evidence_hash'],
            'saved':captured['sources']['saved'],'actual':captured['sources']['actual']})
        expected_preview=pure.canonical({'source_hash':expected_source,'basis':row.basis,'period':report['period']})
        if expected_source!=row.source_hash or expected_preview!=row.preview_hash or captured['sku_id']!=row.sku_id or captured['basis']!=row.basis:
            raise HTTPException(409,'Нарушена привязка источников среза')
    except (ValueError,KeyError,TypeError,AttributeError):
        raise HTTPException(409,'Неполный или повреждённый сохранённый срез') from None
    return row


def present(db,user,row,unchanged=False):
    from types import SimpleNamespace
    body=SimpleNamespace(scope=row.scope,basis=row.basis)
    try:current=calculate(db,user,row.sku_id,body,now())['preview_hash']==row.preview_hash
    except HTTPException:current=False
    return {**sanitized(row.snapshot),'id':row.id,'created_at':adapter.aware(row.created_at).isoformat(),
        'immutable':True,'unchanged':unchanged,'source_current':current,'read_only':True}


def replay(row):
    report=row.snapshot['report'];policy=report['policy'];source=report['source'];scope=Scope(**report['scope'])
    context=pure.Context(row.tenant_id,row.sku_id,scope,report['period']['timezone'],datetime.fromisoformat(row.snapshot['as_of']))
    config=pure.Policy(policy['version'],policy['source_note'],policy['enabled'],Decimal(policy['threshold_pct']),policy['min_samples'])
    if row.basis=='weekly_forecast':
        item=source.get('forecast');saved=None
        if item:saved=pure.SavedWeek(row.tenant_id,row.sku_id,scope,context.timezone,item['id'],item['source_hash'],datetime.fromisoformat(item['saved_at']),
            date.fromisoformat(item['training_until_exclusive']),tuple(pure.Prediction(date.fromisoformat(r[0]),Decimal(r[1])) for r in item['rows']),
            item['current'],item['complete'],report['manual_adjustment'])
        item=source.get('actual');actual=None
        if item:actual=pure.ActualSource(row.tenant_id,row.sku_id,scope,context.timezone,item['source_hash'],tuple(pure.Actual(date.fromisoformat(r[0]),r[1],r[2],r[3]) for r in item['rows']),item['current'],item['complete'])
        result=pure.evaluate_week(context,config,saved,actual)
    else:
        saved=None
        if source:saved=pure.SavedBacktest(row.tenant_id,row.sku_id,scope,context.timezone,source['id'],source['source_hash'],datetime.fromisoformat(source['saved_at']),source['basis'],
            tuple(pure.BacktestRow(date.fromisoformat(r[0]),r[1],Decimal(r[2]),date.fromisoformat(r[3])) for r in source['rows']),source['current'],source['complete'])
        result=pure.evaluate_backtest(context,config,saved)
    return {'id':row.id,'matches':result==report,'report':{k:v for k,v in result.items() if k!='source'},'frozen_sources_only':True,'external_writes':0}
