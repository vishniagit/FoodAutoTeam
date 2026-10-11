from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base, SKU, Task, Audit
from apps.api.workspace_models import ProductPolicy, SalesDay, OutboxEvent
from apps.api.calendar_models import BusinessCalendar
from apps.api.signal_models import SalesSignalPolicy, SalesSignalEvaluation
from apps.api.domains import sales_signals
from apps.api.services import sales_signals as service
from apps.api.security import actor

AT=datetime(2026,6,20,12,tzinfo=timezone.utc)
DAY=AT.date()


@pytest.fixture
def signal_api(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant,identity in [('one','sku'),('two','foreign')]:
            db.add(SKU(id=identity,tenant_id=tenant,code='SIGNAL',name='SKU',category='A',price=100,cost=20,stock=1,status='active'))
            db.add(ProductPolicy(tenant_id=tenant,sku_id=identity,price_floor=50,price_ceiling=150,max_drr_pct=Decimal('15.00'),lead_days=14))
            for i in range(1,15):
                db.add(SalesDay(tenant_id=tenant,sku_id=identity,channel='WB',account='manual',day=DAY-timedelta(days=i),units=2,stock=20,revenue=Decimal('100.00'),ad_spend=Decimal('20.00'),clicks=30))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(sales_signals.router)
    user={'id':'head','tenant_id':'one','roles':['head'],'demo':False};app.dependency_overrides[actor]=lambda:user
    with TestClient(app,raise_server_exceptions=False) as client:yield client,engine,user
    engine.dispose()


def config(**changes):return {'version':0,'enabled':False,'source_note':'Manual internal trial',**changes}


def signals(value):return {row['kind']:row for row in value['signals']}


def enable(client,**changes):
    response=client.put('/sales-signals/sku/policy',json=config(enabled=True,**changes))
    assert response.status_code==200,response.text
    return response.json()


def preview(client):
    response=client.post('/sales-signals/sku/preview');assert response.status_code==200,response.text
    return response.json()


def record(client,value):return client.post('/sales-signals/sku/record',json={'policy_version':value['policy']['version'],'preview_hash':value['preview_hash']})


def test_preview_defaults_readonly_registered_source(signal_api):
    client,engine,_=signal_api
    result=preview(client);by_kind=signals(result)
    assert result['policy']['enabled'] is False and result['policy']['version']==0
    assert by_kind['advertising_drr']['state']=='risk'
    assert by_kind['stock_coverage']['cover_days']=='0.500000'
    assert result['registered_stock']==1 and result['stock_basis'].startswith('registered_SKU_stock')
    assert result['account_basis'].endswith('not_verified_cabinets')
    assert result['external_writes']==0 and result['dry_run']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task))==0
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation))==0
    assert record(client,result).status_code==422
    client.put('/sales-signals/sku/policy',json=config())
    assert record(client,preview(client)).status_code==409


def test_click_threshold_boundary_and_financial_exactness(signal_api):
    client,engine,_=signal_api
    enable(client,min_clicks_per_day=31)
    assert signals(preview(client))['advertising_drr']['reason']=='below_minimum_clicks'
    client.put('/sales-signals/sku/policy',json=config(version=1,enabled=True,min_clicks_per_day=30))
    result=signals(preview(client))['advertising_drr']
    assert result['state']=='risk' and all(row['drr_pct']=='20.000000' for row in result['days'])
    with Session(engine) as db:
        row=db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one',SalesDay.day==DAY-timedelta(days=1)));row.ad_spend=Decimal('15.00');db.commit()
    assert signals(preview(client))['advertising_drr']['state']=='clear'


def test_missing_day_and_account_coverage_never_imputed(signal_api):
    client,engine,_=signal_api
    with Session(engine) as db:
        db.delete(db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one',SalesDay.day==DAY-timedelta(days=2))));db.commit()
    value=preview(client)
    assert signals(value)['advertising_drr']['reason']=='incomplete_three_days_or_account_coverage'
    assert signals(value)['stock_coverage']['reason']=='below_minimum_observed_sales_days'
    client.put('/sales-signals/sku/policy',json=config(min_sales_observed_days=13))
    assert signals(preview(client))['stock_coverage']['average_daily_units']=='2.000000'
    with Session(engine) as db:
        db.add(SalesDay(tenant_id='one',sku_id='sku',channel='Ozon',account='second',day=DAY-timedelta(days=1),units=100,stock=1,revenue=100,ad_spend=20,clicks=100));db.commit()
    assert signals(preview(client))['advertising_drr']['reason']=='incomplete_three_days_or_account_coverage'


def test_zero_sales_revenue_stale_and_future_exclusion(signal_api):
    client,engine,_=signal_api
    with Session(engine) as db:
        for row in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one')):row.units=0;row.revenue=0
        db.commit()
    by_kind=signals(preview(client))
    assert by_kind['advertising_drr']['state']=='undefined'
    assert by_kind['stock_coverage']['reason']=='zero_observed_sales'
    with Session(engine) as db:
        for row in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one',SalesDay.day>=DAY-timedelta(days=3))):db.delete(row)
        db.add(SalesDay(tenant_id='one',sku_id='sku',channel='WB',account='manual',day=DAY+timedelta(days=1),units=99,stock=9,revenue=9,ad_spend=9,clicks=99));db.commit()
    assert all(row['reason']=='stale_source' for row in preview(client)['signals'])


def test_utc_local_business_date_completed_days(signal_api):
    _,engine,user=signal_api
    with Session(engine) as db:
        value=service.evaluate(db,user,'sku',datetime(2026,6,19,22,tzinfo=timezone.utc))
        assert value['business_date']=='2026-06-20' and value['window']['end']=='2026-06-19'
        db.add(BusinessCalendar(tenant_id='one',timezone='America/New_York'));db.commit()
        value=service.evaluate(db,user,'sku',datetime(2026,6,20,1,tzinfo=timezone.utc))
        assert value['business_date']=='2026-06-19' and value['window']['end']=='2026-06-18'


def test_policy_roles_strict_cas_and_tenants(signal_api):
    client,_,user=signal_api
    user['roles']=['marketplace_manager']
    assert client.put('/sales-signals/sku/policy',json=config()).status_code==200
    assert client.put('/sales-signals/sku/policy',json=config(version=0)).status_code==409
    assert client.put('/sales-signals/sku/policy',json=config(version=1,enabled=True)).status_code==403
    assert client.put('/sales-signals/foreign/policy',json=config()).status_code==404
    assert client.post('/sales-signals/foreign/preview').status_code==404
    for field,value in [('version',True),('min_clicks_per_day',30.1),('enabled',1),('min_sales_observed_days',0),('source_note','  ')]:
        assert client.put('/sales-signals/sku/policy',json={**config(version=1),field:value}).status_code==422
    user['roles']=['head'];assert client.put('/sales-signals/sku/policy',json=config(version=1,enabled=True)).status_code==200
    user['roles']=['marketplace_manager']
    assert client.put('/sales-signals/sku/policy',json=config(version=2)).status_code==403


def test_financial_redaction_preview_history_no_persisted_mutation(signal_api):
    client,engine,user=signal_api
    enable(client);value=preview(client);assert record(client,value).status_code==200
    with Session(engine) as db:stored=db.scalar(select(SalesSignalEvaluation).where(SalesSignalEvaluation.kind=='advertising_drr')).snapshot
    assert 'days' in stored['signals'][0]
    user['roles']=['marketplace_manager'];public=preview(client)
    assert 'days' not in signals(public)['advertising_drr'] and 'max_drr_pct' not in json.dumps(public)
    history=client.get('/sales-signals/sku/history').json()
    assert len(history['items'])==3 and all('days' not in row['signals'][0] for row in history['items'])
    assert record(client,public).status_code==403
    user['roles']=['designer'];assert client.post('/sales-signals/sku/preview').status_code==403


def test_record_dedup_even_completed_task_and_source_cas(signal_api):
    client,engine,_=signal_api
    enable(client);value=preview(client);first=record(client,value)
    assert first.status_code==200,first.text
    assert first.json()['created']==3
    with Session(engine) as db:
        tasks=db.scalars(select(Task)).all();assert len(tasks)==2
        for task in tasks:task.status='done'
        db.commit()
    assert record(client,value).json()['created']==0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task))==2
        db.get(SKU,'sku').stock=100;db.commit()
    assert record(client,value).status_code==409
    new=preview(client);assert record(client,new).status_code==200
    client.put('/sales-signals/sku/policy',json=config(version=1,enabled=True,min_clicks_per_day=31))
    assert record(client,new).status_code==409


def test_audit_failure_rolls_back_evidence_tasks_and_events(signal_api,monkeypatch):
    client,engine,_=signal_api
    enable(client);value=preview(client)
    def fail(*_):raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(service,'log',fail)
    assert record(client,value).status_code==500
    with Session(engine) as db:
        for model in (Task,SalesSignalEvaluation,OutboxEvent):assert db.scalar(select(func.count()).select_from(model))==0
        assert db.scalar(select(func.count()).select_from(Audit))==1


def test_source_bounds_block_signals_without_false_partial_data(signal_api,monkeypatch):
    client,_,_=signal_api
    monkeypatch.setattr(service,'LIMIT',2)
    value=preview(client)
    assert value['source_truncated'] and all(row['state']=='insufficient_data' and row['reason']=='source_limit_exceeded' for row in value['signals'])


def test_overstock_manual_threshold_zero_demand_and_task_resolution(signal_api):
    client,engine,_=signal_api
    enable(client,overstock_days=30)
    assert record(client,preview(client)).status_code==200
    with Session(engine) as db:db.get(SKU,'sku').stock=100;db.commit()
    value=preview(client);assert signals(value)['stock_overstock']['state']=='risk'
    assert signals(value)['stock_overstock']['paid_storage_verified'] is False
    assert record(client,value).status_code==200
    with Session(engine) as db:
        task=db.scalar(select(Task).where(Task.source=='sales_signal_stock_coverage'));assert task.status=='done' and task.version==2
        proof=db.scalar(select(SalesSignalEvaluation).where(SalesSignalEvaluation.kind=='stock_coverage',SalesSignalEvaluation.state=='clear'))
        assert proof.snapshot['signals'][0]['closed_task_ids']==[task.id]
        audit=db.scalar(select(Audit).where(Audit.action=='sales_signal.evaluated',Audit.detail['evaluation_id'].as_string()==proof.id))
        assert audit.detail['closed_task_ids']==[task.id]
        task=db.scalar(select(Task).where(Task.source=='sales_signal_stock_overstock'));assert task.status=='open'


def test_evaluations_append_only_and_bounded_history_cursor(signal_api):
    client,engine,_=signal_api
    enable(client);assert record(client,preview(client)).status_code==200
    first=client.get('/sales-signals/sku/history?limit=1').json();assert first['has_more']
    second=client.get('/sales-signals/sku/history',params={'limit':1,'cursor':first['next_cursor']}).json()
    assert second['items'][0]['id']!=first['items'][0]['id']
    assert client.get('/sales-signals/foreign/history',params={'cursor':first['next_cursor']}).status_code==404
    with Session(engine) as db:
        row=db.scalar(select(SalesSignalEvaluation));row.state='clear'
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback();db.delete(row)
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback()
    with Session(engine) as db:
        with pytest.raises(HTTPException):service.record(db,{'id':'x','tenant_id':'two','roles':['head']},'sku',AT)


def test_threshold_source_change_rejected_without_invented_product_version(signal_api):
    client,engine,_=signal_api
    enable(client);old=preview(client)
    with Session(engine) as db:
        db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='one')).max_drr_pct=Decimal('50.00');db.commit()
    assert record(client,old).status_code==409
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation))==0
    new=preview(client);assert new['preview_hash']!=old['preview_hash']
    assert signals(new)['advertising_drr']['state']=='clear'


def test_inactive_sku_and_missing_observations_have_no_risk_tasks(signal_api):
    client,engine,_=signal_api
    enable(client)
    with Session(engine) as db:db.get(SKU,'sku').status='archived';db.commit()
    value=preview(client);assert all(row['reason']=='sku_not_active' for row in value['signals'])
    assert record(client,value).json()['created']==3
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task))==0
        db.get(SKU,'sku').status='active'
        for row in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one')):db.delete(row)
        db.commit()
    value=preview(client);assert all(row['reason']=='no_observations' for row in value['signals'])
    assert record(client,value).status_code==200
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Task))==0


def test_bounded_scan_continuation_and_atomic_rollback(signal_api):
    client,engine,user=signal_api
    enable(client)
    with Session(engine) as db:
        db.add(SalesSignalPolicy(id='zz-policy',tenant_id='two',sku_id='foreign',enabled=True,source_note='Synthetic tenant policy'))
        db.commit()
    with Session(engine) as db:
        first=service.scan(db,AT,1);assert first['processed']==1 and first['has_more']
        second=service.scan(db,AT,1,first['next_id']);assert second['processed']==1 and not second['has_more']
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation))==0
        result=service.scan(db,AT,100);assert result['created']==6;db.commit()
        assert service.scan(db,AT,100)['created']==0
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation).where(SalesSignalEvaluation.tenant_id=='two'))==3


def test_worker_disabled_round_robin_and_hash_does_not_drift(signal_api):
    client,engine,user=signal_api
    from apps.api.services.sales_signal_worker import tick
    with Session(engine) as db:
        db.add(SalesSignalPolicy(id='aa-disabled',tenant_id='two',sku_id='foreign',enabled=False,source_note='Disabled'))
        db.commit()
    assert tick(engine,AT)['processed']==0
    enable(client)
    old=preview(client)
    with Session(engine) as db:
        db.get(SalesSignalPolicy,'aa-disabled').enabled=True;db.commit()
    first=tick(engine,AT,1);second=tick(engine,AT,1)
    assert first['processed']==second['processed']==1 and first['has_more']
    assert tick(engine,AT)['processed']==0
    assert preview(client)['preview_hash']==old['preview_hash']
    assert tick(engine,AT+timedelta(seconds=61))['created']==0


def test_worker_poison_rollback_isolation_and_recovery(signal_api,monkeypatch):
    client,engine,_=signal_api
    from apps.api.services import sales_signal_worker as worker
    enable(client)
    with Session(engine) as db:
        db.add(SalesSignalPolicy(id='bad-policy',tenant_id='two',sku_id='foreign',enabled=True,source_note='Poison test'));db.commit()
    original=worker.record
    def poison(db,user,*args,**kwargs):
        result=original(db,user,*args,**kwargs)
        if user['tenant_id']=='two':raise RuntimeError('private token and finance amount')
        return result
    monkeypatch.setattr(worker,'record',poison)
    result=worker.tick(engine,AT)
    assert result['processed']==1 and result['failed']==1 and result['error_codes']=={'HANDLER_ERROR':1}
    assert 'token' not in json.dumps(result)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation).where(SalesSignalEvaluation.tenant_id=='two'))==0
        assert db.scalar(select(func.count()).select_from(Task).where(Task.tenant_id=='two'))==0
        assert db.get(SalesSignalPolicy,'bad-policy').last_scan_attempt_at is not None
    monkeypatch.setattr(worker,'record',original)
    assert worker.tick(engine,AT+timedelta(seconds=61))['created']==3


def test_cycle_keeps_other_stages_when_signal_worker_fails(signal_api,monkeypatch):
    _,engine,_=signal_api
    from apps.worker import cycle
    calls=[]
    def good(name):
        def run(_):calls.append(name);return {}
        return run
    for name in ['scheduler_tick','operations_delivery_tick','operations_scan_tick','digest_tick']:
        monkeypatch.setattr(cycle,name,good(name))
    def fail(_):raise RuntimeError('private')
    monkeypatch.setattr(cycle,'sales_signal_tick',fail)
    value=cycle.run_cycle(engine)
    assert value['errors']=={'sales_signals':'HANDLER_ERROR'} and len(calls)==4


def test_clear_task_cas_preserves_loaded_version_and_audit_failure_rolls_back(signal_api,monkeypatch):
    client,engine,_=signal_api
    enable(client);assert record(client,preview(client)).status_code==200
    with Session(engine) as db:
        task=db.scalar(select(Task).where(Task.source=='sales_signal_stock_coverage'));task.version=10
        db.get(SKU,'sku').stock=100;db.commit();task_id=task.id
    value=preview(client)
    def fail(*_):raise RuntimeError('synthetic audit')
    original=service.log;monkeypatch.setattr(service,'log',fail)
    assert record(client,value).status_code==500
    with Session(engine) as db:
        task=db.get(Task,task_id);assert task.version==10 and task.status=='open'
    monkeypatch.setattr(service,'log',original)
    assert record(client,value).status_code==200
    with Session(engine) as db:
        task=db.get(Task,task_id);assert task.version==11 and task.status=='done'
