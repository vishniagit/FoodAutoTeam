from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import json
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,event,func,select
from sqlalchemy.orm import Session
from apps.api.models import Base,SKU,Audit
from apps.api.forecast_models import ForecastDecision
from apps.api.workspace_models import SalesDay
from apps.api.forecast_quality_models import ForecastQualityEvidence
from apps.api.domains.forecast_quality import router,PolicyInput,PreviewInput,RecordInput
from apps.api.security import actor
from apps.api.domains import paged_lists
from apps.api.services import forecast_quality_runtime as runtime
from apps.api.services.scoped_forecast import Scope

AT=datetime(2026,10,6,12,tzinfo=timezone.utc);START=date(2026,9,28)
HEAD={'id':'private-head','tenant_id':'one','roles':['head']}
BUYER={'id':'buyer','tenant_id':'one','roles':['buyer']}
LOG={'id':'log','tenant_id':'one','roles':['logistician']}
SCOPE={'channel':'WB','manual_account_label':'manual'}

@pytest.fixture
def engine(tmp_path,monkeypatch):
    monkeypatch.setattr(runtime,'now',lambda:AT)
    monkeypatch.setattr(paged_lists,'now',lambda:AT+timedelta(hours=1))
    engine=create_engine('sqlite:///'+str(tmp_path/'quality.db'))
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant in ('one','two'):
            sku=tenant+'sku';db.add(SKU(id=sku,tenant_id=tenant,code='SKU',name='Private name',category='food',stock=10,price=Decimal('999'),cost=Decimal('777')))
            saved={'as_of':'2026-09-27','demand_scope':SCOPE,'scoped_source':{'scope':SCOPE,'timezone':'Europe/Moscow','as_of':'2026-09-27','blocker':None,
                'raw':[['2026-09-26','WB','manual',10,100]]},
                'forecast':{'manual':False,'daily_forecast':[{'day':(START+timedelta(days=i)).isoformat(),'units':'13'} for i in range(7)]},
                'backtest':{'rows':[{'day':(START+timedelta(days=i)).isoformat(),'actual':10,'predicted':'13','training_until_exclusive':(START+timedelta(days=i)).isoformat()} for i in range(7)]}}
            db.add(ForecastDecision(id=tenant+'forecast',tenant_id=tenant,sku_id=sku,title='Private scenario',algorithm_version='weighted56-scoped-v2',
                created_at=datetime(2026,9,27,19,tzinfo=timezone.utc),input_snapshot={'sku':{'cost':'777'},'private':'SECRET'},result_snapshot=saved))
            for i in range(7):db.add(SalesDay(tenant_id=tenant,sku_id=sku,channel='WB',account='manual',day=START+timedelta(days=i),units=10,stock=100,revenue=Decimal('123456'),ad_spend=Decimal('888')))
        db.commit()
    yield engine
    engine.dispose()

def policy(**extra):return PolicyInput(**{'scope':SCOPE,'version':0,'enabled':True,'threshold_pct':'30','source_note':'Manual approved threshold',**extra})
def body(**extra):return PreviewInput(**{'scope':SCOPE,**extra})
def record_body(preview,**extra):return RecordInput(**{'scope':SCOPE,'basis':preview['basis'],'policy_version':preview['policy']['version'],
    'week_start':preview['report']['period']['from'],'preview_hash':preview['preview_hash'],'idempotency_key':'record-key',**extra})
def configured(engine):runtime.set_policy(engine,HEAD,'onesku',policy());return runtime.preview(engine,HEAD,'onesku',body())
def counts(engine):
    with Session(engine) as db:return [db.scalar(select(func.count()).select_from(model)) for model in (ForecastQualityEvidence,Audit)]
def client(engine,user):
    app=FastAPI();app.state.engine=engine;app.include_router(router);app.dependency_overrides[actor]=lambda:user;return TestClient(app)

def test_unconfigured_disabled_and_readonly_no_writes(engine):
    before=counts(engine);value=runtime.preview(engine,LOG,'onesku',body())
    assert value['policy']['version']==0 and value['report']['weekly_unreliable'] is None and value['report']['state']=='disabled'
    assert 'policy_not_configured' in value['report']['reasons'] and counts(engine)==before
    assert runtime.get_policy(engine,LOG,'onesku',Scope(**SCOPE))['enabled'] is False

def test_exact_threshold_not_exceeded_then_direction_and_decimal_boundary(engine):
    value=configured(engine)
    assert value['report']['mape_pct']=='30.000000' and value['report']['weekly_unreliable'] is False
    runtime.set_policy(engine,HEAD,'onesku',policy(version=1,threshold_pct='29.9999'))
    assert runtime.preview(engine,LOG,'onesku',body())['report']['weekly_unreliable'] is True

def test_record_idempotent_after_source_change_and_frozen_replay(engine):
    preview=configured(engine);first=runtime.record(engine,HEAD,'onesku',record_body(preview))
    with Session(engine) as db:
        row=db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one'));row.units=99;db.commit()
    again=runtime.record(engine,HEAD,'onesku',record_body(preview))
    assert first['id']==again['id'] and again['unchanged'] and again['source_current'] is False and again['report']==first['report']
    with Session(engine) as db:
        replay=runtime.replay(runtime.owned_evidence(db,HEAD,first['id']))
        assert replay['matches'] and replay['report']==first['report']
    assert counts(engine)==[1,2]
    with pytest.raises(HTTPException) as error:runtime.record(engine,HEAD,'onesku',record_body(preview,preview_hash='a'*64))
    assert error.value.status_code==409

def test_finance_privacy_nonfinance_sql_and_output(engine):
    seen=[]
    def capture(_,__,statement,*rest):seen.append(statement.lower())
    event.listen(engine,'before_cursor_execute',capture)
    value=configured(engine);response=runtime.preview(engine,LOG,'onesku',body())
    rendered=json.dumps(response,ensure_ascii=False)
    assert 'SECRET' not in rendered and '777' not in rendered and '123456' not in rendered and 'private-head' not in rendered
    assert 'source' not in response['report']
    assert not any('sales_days.revenue' in sql or 'sales_days.ad_spend' in sql or 'forecast_decisions.input_snapshot' in sql or 'skus.cost' in sql for sql in seen)
    assert response['preview_hash']==value['preview_hash']

@pytest.mark.parametrize('role',['buyer','logistician','finance'])
def test_reader_cannot_configure_or_record(engine,role):
    user={**BUYER,'roles':[role]}
    preview=configured(engine)
    for action in (lambda:runtime.set_policy(engine,user,'onesku',policy()),lambda:runtime.record(engine,user,'onesku',record_body(preview))):
        with pytest.raises(HTTPException) as error:action()
        assert error.value.status_code==403

def test_foreign_and_unknown_sku_tenant404(engine):
    for identity in ('twosku','absent'):
        with pytest.raises(HTTPException) as error:runtime.preview(engine,HEAD,identity,body())
        assert error.value.status_code==404

def test_policy_cas_and_stale_source_atomic_rollback(engine):
    preview=configured(engine);before=counts(engine)
    with pytest.raises(HTTPException) as error:runtime.set_policy(engine,HEAD,'onesku',policy(version=0))
    assert error.value.status_code==409
    with Session(engine) as db:
        row=db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one'));row.units+=1;db.commit()
    with pytest.raises(HTTPException) as error:runtime.record(engine,HEAD,'onesku',record_body(preview))
    assert error.value.status_code==409 and counts(engine)==before
    runtime.set_policy(engine,HEAD,'onesku',policy(version=1))
    with pytest.raises(HTTPException) as error:runtime.record(engine,HEAD,'onesku',record_body(preview))
    assert error.value.status_code==409 and counts(engine)[0]==0

def test_missing_and_oos_exact_scope_are_unknown_not_reliable(engine):
    configured(engine)
    with Session(engine) as db:
        row=db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one',SalesDay.day==START));row.stock=0
        row=db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one',SalesDay.day==START+timedelta(days=1)));db.delete(row);db.commit()
    report=runtime.preview(engine,LOG,'onesku',body())['report']
    assert report['weekly_unreliable'] is None and report['sample_count']==5 and len(report['missing_dates'])==1 and len(report['censored_dates'])==1

def test_new_registered_account_does_not_invent_zero_or_complete_coverage(engine):
    runtime.set_policy(engine,HEAD,'onesku',policy(scope={'channel':'WB'}))
    with Session(engine) as db:
        saved=db.get(ForecastDecision,'oneforecast');saved.result_snapshot={**saved.result_snapshot,'demand_scope':{'channel':'WB','manual_account_label':None},
            'scoped_source':{**saved.result_snapshot['scoped_source'],'scope':{'channel':'WB','manual_account_label':None}}}
        db.add(SalesDay(tenant_id='one',sku_id='onesku',channel='WB',account='new',day=START+timedelta(days=6),units=5,stock=10,revenue=0));db.commit()
    report=runtime.preview(engine,LOG,'onesku',body(scope={'channel':'WB'}))['report']
    assert report['weekly_unreliable'] is None and len(report['missing_dates'])==6

def test_backtest_basis_separate_never_weekly_unreliable(engine):
    configured(engine)
    with Session(engine) as db:
        earlier=db.get(ForecastDecision,'oneforecast');saved={**earlier.result_snapshot,'scoped_source':{**earlier.result_snapshot['scoped_source'],'as_of':'2026-10-05'}}
        db.add(ForecastDecision(id='actual-backtest',tenant_id='one',sku_id='onesku',title='Saved rolling prior-fact error',algorithm_version=earlier.algorithm_version,
            created_at=AT-timedelta(days=1),input_snapshot={},result_snapshot=saved));db.commit()
    preview=runtime.preview(engine,HEAD,'onesku',body(basis='rolling_backtest'))
    assert preview['report']['basis']=='saved_rolling_origin_backtest' and preview['report']['weekly_unreliable'] is None
    assert preview['report']['threshold_exceeded'] is False
    row=runtime.record(engine,HEAD,'onesku',record_body(preview))
    with Session(engine) as db:assert runtime.replay(runtime.owned_evidence(db,HEAD,row['id']))['matches']

def test_no_synthesized_daily_predictions_from_scalar_or_weeks(engine):
    configured(engine)
    with Session(engine) as db:
        row=db.get(ForecastDecision,'oneforecast');row.result_snapshot={**row.result_snapshot,'forecast':{'daily':'13','weeks':['91']*12,'manual':False}};db.commit()
    report=runtime.preview(engine,HEAD,'onesku',body())['report']
    assert report['weekly_unreliable'] is None and report['mape_pct'] is None and len(report['missing_dates'])==7

def test_forecast_at_week_start_excluded_and_legacy_not_used(engine):
    configured(engine)
    with Session(engine) as db:
        row=db.get(ForecastDecision,'oneforecast');row.created_at=datetime(2026,9,27,21,tzinfo=timezone.utc);db.commit()
    assert 'saved_pre_week_forecast_missing' in runtime.preview(engine,HEAD,'onesku',body())['report']['reasons']

def test_source_row_cap_rejects_no_partial_evidence(engine):
    configured(engine)
    with Session(engine) as db:
        for index in range(1000):db.add(SalesDay(tenant_id='one',sku_id='onesku',channel='WB',account='x'+str(index),day=START,units=1,stock=1,revenue=0))
        db.commit()
    with pytest.raises(HTTPException) as error:runtime.preview(engine,HEAD,'onesku',body(scope={'channel':'WB'}))
    assert error.value.status_code==413 and counts(engine)[0]==0

def test_http_bounded_history_exact_scope_cursor_and_tenant(engine):
    preview=configured(engine)
    first=runtime.record(engine,HEAD,'onesku',record_body(preview));http=client(engine,LOG)
    page=http.get('/forecast-quality/onesku/history',params={'channel':'WB','manual_account_label':'manual','limit':1})
    assert page.status_code==200 and len(page.json()['items'])==1 and page.json()['next_cursor'] is None
    assert http.get('/forecast-quality/onesku/history').json()['items']==[]
    assert http.get('/forecast-quality/evidence/'+first['id']).json()['immutable']
    assert http.get('/forecast-quality/evidence/'+first['id']+'/replay').json()['matches']
    assert client(engine,{**HEAD,'tenant_id':'two'}).get('/forecast-quality/evidence/'+first['id']).status_code==404
    assert client(engine,{**HEAD,'roles':['viewer']}).get('/forecast-quality/evidence/'+first['id']).status_code==403

@pytest.mark.parametrize('changes',[{'threshold_pct':30.0},{'threshold_pct':True},{'version':True},{'min_samples':True},{'enabled':1},{'source_note':'  '},{'scope':{'manual_account_label':'manual'}}])
def test_strict_policy_input(changes):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):policy(**changes)

def test_independent_sqlite_source_writer_blocked_during_record(engine,monkeypatch):
    import sqlite3
    preview=configured(engine);original=runtime.calculate;observed=[]
    def calculate(*args,**kwargs):
        result=original(*args,**kwargs)
        with sqlite3.connect(engine.url.database,timeout=0) as other:
            with pytest.raises(sqlite3.OperationalError,match='locked'):
                other.execute('UPDATE sales_days SET units=99 WHERE tenant_id=?',('one',))
            observed.append(True)
        return result
    monkeypatch.setattr(runtime,'calculate',calculate)
    assert runtime.record(engine,HEAD,'onesku',record_body(preview))['source_current'] and observed

def test_evidence_orm_immutable_and_no_finance_source_at_replay(engine):
    first=runtime.record(engine,HEAD,'onesku',record_body(configured(engine)))
    with Session(engine) as db:
        row=db.get(ForecastQualityEvidence,first['id']);row.source_hash='f'*64
        with pytest.raises(ValueError,match='append-only'):db.commit()


def test_saved_backtest_cannot_contain_actual_targets_after_capture(engine):
    configured(engine)
    with pytest.raises(HTTPException) as error:runtime.preview(engine,HEAD,'onesku',body(basis='rolling_backtest'))
    assert error.value.status_code==422

def test_query_manual_account_requires_channel_http422(engine):
    http=client(engine,HEAD)
    assert http.get('/forecast-quality/onesku/policy?manual_account_label=manual').status_code==422
    assert http.get('/forecast-quality/onesku/history?manual_account_label=manual').status_code==422


def test_disabled_policy_records_descriptive_manual_report_without_scheduling(engine):
    runtime.set_policy(engine,HEAD,'onesku',policy(enabled=False))
    value=runtime.preview(engine,HEAD,'onesku',body());saved=runtime.record(engine,HEAD,'onesku',record_body(value))
    assert saved['report']['mape_pct']=='30.000000' and saved['report']['weekly_unreliable'] is None
    assert saved['automation_active'] is False and saved['external_writes']==0 and counts(engine)==[1,2]

def test_same_week_clock_movement_preserves_source_hash_but_new_week_conflicts(engine,monkeypatch):
    first=configured(engine)
    monkeypatch.setattr(runtime,'now',lambda:AT+timedelta(days=1))
    assert runtime.preview(engine,HEAD,'onesku',body())['preview_hash']==first['preview_hash']
    monkeypatch.setattr(runtime,'now',lambda:AT+timedelta(days=7))
    with pytest.raises(HTTPException) as error:runtime.record(engine,HEAD,'onesku',record_body(first))
    assert error.value.status_code==409 and counts(engine)[0]==0

def test_record_audit_failure_rolls_back_flushed_evidence(engine,monkeypatch):
    first=configured(engine)
    def fail(*args):raise RuntimeError('Injected internal audit failure')
    monkeypatch.setattr(runtime,'log',fail)
    with pytest.raises(RuntimeError):runtime.record(engine,HEAD,'onesku',record_body(first))
    assert counts(engine)==[0,1]

def test_source_capture_future_date_rejected(engine):
    configured(engine)
    with Session(engine) as db:
        row=db.get(ForecastDecision,'oneforecast');row.result_snapshot={**row.result_snapshot,'scoped_source':{**row.result_snapshot['scoped_source'],'as_of':'2026-09-28'}};db.commit()
    with pytest.raises(HTTPException) as error:runtime.preview(engine,HEAD,'onesku',body())
    assert error.value.status_code==422

def test_irrelevant_future_or_financial_actual_changes_do_not_stale_weekly_source(engine):
    first=configured(engine)
    with Session(engine) as db:
        row=db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one'));row.revenue=9999;row.ad_spend=9999
        db.add(SalesDay(tenant_id='one',sku_id='onesku',channel='WB',account='manual',day=START+timedelta(days=10),units=99,stock=99,revenue=9999));db.commit()
    assert runtime.preview(engine,HEAD,'onesku',body())['preview_hash']==first['preview_hash']
