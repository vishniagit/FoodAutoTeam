"""Future43 preparation: isolated job metadata, no mounted worker or company jobs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import pytest
from fastapi import HTTPException,FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from apps.api.models import Base,Notification,Audit
from apps.api.calendar_models import BusinessCalendar
from apps.api.forecast_quality_models import ForecastQualityEvidence
from apps.api.forecast_quality_job_models import JobBase,ForecastQualityJob,ForecastQualityJobDelivery
from apps.api.domains.forecast_quality_automation import router,AutomationInput
from apps.api.services import forecast_quality_worker as worker,forecast_quality_runtime as runtime
from apps.api.services.scoped_forecast import Scope
from apps.api.security import actor
from test_forecast_quality_runtime import engine,AT,START,HEAD,LOG,SCOPE,policy  # noqa:F401

@pytest.fixture
def jobs(engine):
    JobBase.metadata.create_all(engine)
    return engine

def config(**extra):return worker.JobConfig(**{'version':0,'manual_policy_version':1,'source_note':'Explicit weekly schedule source','minute':0,**extra})
def setup(jobs,auto=True):
    runtime.set_policy(jobs,HEAD,'onesku',policy())
    return worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(auto_enabled=auto))
def counts(jobs):
    with Session(jobs) as db:return [db.scalar(select(func.count()).select_from(model)) for model in (ForecastQualityJobDelivery,ForecastQualityEvidence,Notification)]
def candidate(jobs):
    with Session(jobs) as db:
        row=db.scalar(select(ForecastQualityJob))
        return {'id':row.id,'tenant_id':row.tenant_id,'version':row.version,'manual_policy_id':row.manual_policy_id,'last_attempt_at':None}

def test_job_tables_registered_only_after_root_release_go():
    assert JobBase is Base
    assert {'forecast_quality_jobs','forecast_quality_job_deliveries'}<=set(Base.metadata.tables)


def test_manual_enabled_is_not_auto_optin_and_default_is_disabled(jobs):
    runtime.set_policy(jobs,HEAD,'onesku',policy())
    current=worker.get_config(jobs,LOG,'onesku',Scope(**SCOPE),AT)
    assert not current['configured'] and not current['auto_enabled'] and current['manual_policy_enabled']
    assert worker.tick(jobs,AT)['selected']==0 and counts(jobs)==[0,0,0]
    setup_result=worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config())
    assert not setup_result['auto_enabled'] and worker.tick(jobs,AT)['selected']==0

def test_weekly_atomic_reference_notification_and_policy_revision_dedup(jobs):
    setup(jobs);first=worker.tick(jobs,AT);assert first['created']==1 and counts(jobs)==[1,1,1]
    runtime.set_policy(jobs,HEAD,'onesku',policy(version=1,threshold_pct='29'))
    worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(version=1,manual_policy_version=2,auto_enabled=True))
    again=worker.tick(jobs,AT+timedelta(hours=1))
    assert again['outcomes']['already_delivered']==1 and counts(jobs)==[1,1,1]
    with Session(jobs) as db:
        delivery=db.scalar(select(ForecastQualityJobDelivery));evidence=runtime.owned_evidence(db,HEAD,delivery.evidence_id)
        assert delivery.policy_version==1 and runtime.replay(evidence)['matches']
        assert evidence.snapshot['origin']=='scheduled_weekly_job' and evidence.snapshot['auto_schedule_used']
        notice=db.scalar(select(Notification))
        assert notice.role=='head' and notice.object_ref==evidence.id
        assert 'Private' not in notice.title and 'manual' not in notice.title and '30' not in notice.title

@pytest.mark.parametrize('enabled',[False,True])
def test_manual_disable_blocks_future_auto_without_implicitly_changing_either_switch(jobs,enabled):
    setup(jobs,auto=enabled)
    runtime.set_policy(jobs,HEAD,'onesku',policy(version=1,enabled=False))
    result=worker.tick(jobs,AT)
    assert counts(jobs)==[0,0,0]
    if enabled:assert result['outcomes']['manual_policy_unavailable']==1
    with Session(jobs) as db:assert db.scalar(select(ForecastQualityJob)).auto_enabled is enabled

def test_missing_disabled_stale_manual_policy_and_job_cas_rejected(jobs):
    with pytest.raises(HTTPException) as error:worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(auto_enabled=True))
    assert error.value.status_code==409
    runtime.set_policy(jobs,HEAD,'onesku',policy(enabled=False))
    with pytest.raises(HTTPException):worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(auto_enabled=True))
    runtime.set_policy(jobs,HEAD,'onesku',policy(version=1))
    with pytest.raises(HTTPException):worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(auto_enabled=True))
    worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(manual_policy_version=2,auto_enabled=True))
    with pytest.raises(HTTPException):worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(manual_policy_version=2,auto_enabled=True))

def test_calendar_change_blocks_until_explicit_schedule_reconfirmation(jobs):
    setup(jobs)
    with Session(jobs) as db:db.add(BusinessCalendar(tenant_id='one',timezone='UTC'));db.commit()
    assert worker.tick(jobs,AT)['outcomes']['calendar_changed']==1 and counts(jobs)==[0,0,0]
    current=worker.get_config(jobs,LOG,'onesku',Scope(**SCOPE),AT)
    assert current['status']=='calendar_changed' and current['calendar_changed'] and current['configured_timezone']=='Europe/Moscow'
    worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(version=1,auto_enabled=True))
    assert worker.tick(jobs,AT)['created']==1

def test_weekday_minute_and_closed_week_year_boundary_are_server_business_zone(jobs):
    setup(jobs)
    # Monday local00:00 hasn't reached configured540minute.
    worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(version=1,auto_enabled=True,minute=540))
    before=datetime(2026,1,4,21,tzinfo=timezone.utc)
    assert worker.tick(jobs,before)['outcomes']['not_due']==1 and counts(jobs)==[0,0,0]
    assert worker.tick(jobs,before+timedelta(hours=9))['created']==1
    with Session(jobs) as db:
        row=db.scalar(select(ForecastQualityJobDelivery));assert row.week_start.isoformat()=='2025-12-29'
        assert runtime.owned_evidence(db,HEAD,row.evidence_id).snapshot['report']['weekly_unreliable'] is None

def test_poison_job_business_rollback_and_separate_cooldown_no_repeat(jobs,monkeypatch):
    setup(jobs)
    def fail(*args):raise RuntimeError('PRIVATE failing source text')
    monkeypatch.setattr(worker,'log',fail)
    result=worker.tick(jobs,AT)
    assert result['failed']==1 and result['error_codes']=={'HANDLER_ERROR':1} and counts(jobs)==[0,0,0]
    assert 'PRIVATE' not in str(result)
    with Session(jobs) as db:assert db.scalar(select(ForecastQualityJob)).last_attempt_at is not None
    assert worker.tick(jobs,AT+timedelta(seconds=1))['selected']==0

def test_process_full_rollback_including_attempt_on_failure(jobs,monkeypatch):
    setup(jobs)
    def fail(*args):raise RuntimeError('Injected post-flush audit failure')
    monkeypatch.setattr(worker,'log',fail)
    with pytest.raises(RuntimeError):worker.process(jobs,candidate(jobs),AT)
    assert counts(jobs)==[0,0,0]
    with Session(jobs) as db:assert db.scalar(select(ForecastQualityJob)).last_attempt_at is None

def test_concurrent_scanners_one_delivery_and_evidence(jobs):
    setup(jobs)
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:worker.tick(jobs,AT),range(2)))
    assert sum(r['created'] for r in results)==1 and counts(jobs)==[1,1,1]

def test_stale_candidate_after_configuration_change_skips_without_side_effect(jobs):
    setup(jobs);old=candidate(jobs)
    worker.configure(jobs,HEAD,'onesku',Scope(**SCOPE),config(version=1,auto_enabled=False))
    assert worker.process(jobs,old,AT)=='skipped' and counts(jobs)==[0,0,0]

def test_limit_and_cooperative_budget_stop_before_next_job(jobs):
    setup(jobs);runtime.set_policy(jobs,{**HEAD,'tenant_id':'two'},'twosku',policy())
    worker.configure(jobs,{**HEAD,'tenant_id':'two'},'twosku',Scope(**SCOPE),config(auto_enabled=True))
    clock=iter([0,0,10])
    result=worker.tick(jobs,AT,limit=2,budget_seconds=10,clock=lambda:next(clock))
    assert result['created']==1 and result['budget_exhausted'] and result['has_more'] and counts(jobs)==[1,1,1]
    result=worker.tick(jobs,AT,limit=1)
    assert result['created']==1 and counts(jobs)==[2,2,2]

@pytest.mark.parametrize('kwargs',[{'limit':True},{'limit':0},{'limit':26},{'budget_seconds':True},{'budget_seconds':0},{'budget_seconds':31}])
def test_bounded_parameters_reject_bool_and_out_of_range(jobs,kwargs):
    with pytest.raises(ValueError):worker.tick(jobs,AT,**kwargs)

@pytest.mark.parametrize('clock',[lambda:float('nan'),lambda:float('inf')])
def test_invalid_clock_fails_closed_without_any_business_work(jobs,clock):
    setup(jobs)
    with pytest.raises(ValueError):worker.tick(jobs,AT,clock=clock)
    assert counts(jobs)==[0,0,0]

def test_permissions_and_cross_tenant_settings(jobs):
    setup(jobs)
    with pytest.raises(HTTPException) as error:worker.configure(jobs,LOG,'onesku',Scope(**SCOPE),config())
    assert error.value.status_code==403
    with pytest.raises(HTTPException) as error:worker.get_config(jobs,{**LOG,'tenant_id':'two'},'onesku',Scope(**SCOPE),AT)
    assert error.value.status_code==404

def test_http_settings_history_detail_safe_and_finance_free(jobs):
    setup(jobs);worker.tick(jobs,AT)
    app=FastAPI();app.state.engine=jobs;app.include_router(router);app.dependency_overrides[actor]=lambda:LOG
    with TestClient(app) as http:
        current=http.get('/forecast-quality/onesku/automation',params={'channel':'WB','manual_account_label':'manual'})
        assert current.status_code==200 and current.json()['auto_enabled']
        page=http.get('/forecast-quality/onesku/automation/history',params={'channel':'WB','manual_account_label':'manual','limit':1})
        assert len(page.json()['items'])==1 and not page.json()['has_more']
        row=page.json()['items'][0]
        detail=http.get('/forecast-quality/automation-deliveries/'+row['id'])
        assert detail.status_code==200 and 'source' not in detail.json()['report'] and 'PRIVATE' not in detail.text
        assert http.put('/forecast-quality/onesku/automation',json={**config().model_dump(),'scope':SCOPE}).status_code==403
        assert http.get('/forecast-quality/onesku/automation?manual_account_label=manual').status_code==422

def test_job_delivery_orm_immutable(jobs):
    setup(jobs);worker.tick(jobs,AT)
    with Session(jobs) as db:
        row=db.scalar(select(ForecastQualityJobDelivery));row.source_hash='a'*64
        with pytest.raises(ValueError,match='append-only'):db.commit()


def test_forged_delivery_policy_binding_rejected_by_exact_read(jobs):
    from uuid import uuid4
    from test_forecast_quality_runtime import body,record_body
    setup(jobs)
    preview=runtime.preview(jobs,HEAD,'onesku',body());evidence=runtime.record(jobs,HEAD,'onesku',record_body(preview))
    identity=str(uuid4())
    with Session(jobs) as db:
        job=db.scalar(select(ForecastQualityJob))
        db.add(ForecastQualityJobDelivery(id=identity,tenant_id='one',sku_id='onesku',scope_hash=job.scope_hash,week_start=START,
            job_id=job.id,job_version=job.version,policy_version=2,evidence_id=evidence['id'],notification_id='forged-reference',
            source_hash=evidence['source_hash'],created_at=AT));db.commit()
    app=FastAPI();app.state.engine=jobs;app.include_router(router);app.dependency_overrides[actor]=lambda:LOG
    with TestClient(app) as http:assert http.get('/forecast-quality/automation-deliveries/'+identity).status_code==409
