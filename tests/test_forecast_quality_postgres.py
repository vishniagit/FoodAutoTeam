"""Actual PostgreSQL scoped source locks, idempotency and append-only rollback."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import pytest
from fastapi import HTTPException
from sqlalchemy import select,text,func
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from test_postgres import postgres  # noqa: F401
from test_forecast_quality_runtime import AT,START,HEAD,SCOPE,policy,body,record_body
from apps.api.models import SKU,Audit
from apps.api.forecast_models import ForecastDecision
from apps.api.forecast_quality_models import ForecastQualityEvidence
from apps.api.workspace_models import SalesDay
from apps.api.services import forecast_quality_runtime as runtime

@pytest.fixture
def prepared(postgres,monkeypatch):
    monkeypatch.setattr(runtime,'now',lambda:AT)
    with Session(postgres) as db:
        db.add(SKU(id='onesku',tenant_id='one',code='QUALITY',name='Synthetic quality fixture',category='food',stock=10,price=Decimal('100'),cost=Decimal('20')))
        saved={'demand_scope':SCOPE,'scoped_source':{'scope':SCOPE,'timezone':'Europe/Moscow','as_of':'2026-09-27','blocker':None,
            'raw':[['2026-09-26','WB','manual',10,100]]},'forecast':{'manual':False,'daily_forecast':[
                {'day':(START+timedelta(days=i)).isoformat(),'units':'13'} for i in range(7)]},'backtest':{'rows':[]}}
        db.add(ForecastDecision(id='oneforecast',tenant_id='one',sku_id='onesku',title='Synthetic saved weekly prediction',
            algorithm_version='weighted56-scoped-v2',created_at=datetime(2026,9,27,19,tzinfo=timezone.utc),input_snapshot={},result_snapshot=saved))
        for i in range(7):db.add(SalesDay(tenant_id='one',sku_id='onesku',channel='WB',account='manual',day=START+timedelta(days=i),units=10,stock=100,revenue=100))
        db.commit()
    runtime.set_policy(postgres,HEAD,'onesku',policy())
    return postgres

def test_postgres_weekly_sources_locked_until_atomic_record_commit(prepared,monkeypatch):
    engine=prepared;preview=runtime.preview(engine,HEAD,'onesku',body());original=runtime.calculate;blocked=[]
    def writer(sql):
        try:
            with engine.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout='300ms'"));conn.execute(text(sql))
        except DatabaseError as error:return getattr(error.orig,'sqlstate',None)
        return 'unexpected_success'
    def calculate(*args,**kwargs):
        value=original(*args,**kwargs)
        with ThreadPoolExecutor(max_workers=3) as pool:
            blocked.extend(pool.map(writer,["UPDATE sales_days SET units=99 WHERE tenant_id='one'",
                "UPDATE forecast_decisions SET result_snapshot='{}' WHERE id='oneforecast'",
                "INSERT INTO sales_days (id,tenant_id,created_at,updated_at,sku_id,channel,account,day,units,stock,revenue,ad_spend,clicks) VALUES ('extra','one',now(),now(),'onesku','WB','new','2026-09-28',1,10,0,0,0)"]))
        return value
    monkeypatch.setattr(runtime,'calculate',calculate)
    evidence=runtime.record(engine,HEAD,'onesku',record_body(preview))
    assert blocked==['55P03']*3 and evidence['source_current']
    monkeypatch.setattr(runtime,'calculate',original)
    with engine.begin() as conn:conn.execute(text("UPDATE sales_days SET units=99 WHERE tenant_id='one'"))
    replay=runtime.record(engine,HEAD,'onesku',record_body(preview))
    assert replay['id']==evidence['id'] and replay['unchanged'] and replay['source_current'] is False
    with pytest.raises(HTTPException) as error:runtime.record(engine,HEAD,'onesku',record_body(preview,idempotency_key='changed-key'))
    assert error.value.status_code==409

def test_postgres_concurrent_same_key_replays_one_snapshot_and_audit(prepared):
    preview=runtime.preview(prepared,HEAD,'onesku',body());request=record_body(preview)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:runtime.record(prepared,HEAD,'onesku',request),range(2)))
    assert results[0]['id']==results[1]['id'] and sorted(r['unchanged'] for r in results)==[False,True]
    with Session(prepared) as db:
        assert db.scalar(select(func.count()).select_from(ForecastQualityEvidence))==1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='forecast_quality.recorded'))==1

@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_postgres_immutable_quality_guards_rollback_other_business_writes(prepared,verb):
    evidence=runtime.record(prepared,HEAD,'onesku',record_body(runtime.preview(prepared,HEAD,'onesku',body())))
    with pytest.raises(DatabaseError,match='append-only'):
        with prepared.begin() as conn:
            conn.execute(text("UPDATE skus SET stock=123 WHERE id='onesku'"))
            conn.execute(text("UPDATE forecast_quality_evidence SET actor='changed'" if verb=='UPDATE' else 'DELETE FROM forecast_quality_evidence'))
    with Session(prepared) as db:
        assert db.get(SKU,'onesku').stock==10
        assert runtime.replay(runtime.owned_evidence(db,HEAD,evidence['id']))['matches']


def test_postgres_preview_readonly_repeatable_source_snapshot(prepared,monkeypatch):
    original=runtime.adapter.actual_source
    def changed(db,context,labels):
        with prepared.begin() as other:other.execute(text("UPDATE sales_days SET units=99 WHERE tenant_id='one'"))
        return original(db,context,labels)
    monkeypatch.setattr(runtime.adapter,'actual_source',changed)
    preview=runtime.preview(prepared,HEAD,'onesku',body())
    assert preview['report']['mape_pct']=='30.000000' and preview['report']['weekly_unreliable'] is False
    monkeypatch.setattr(runtime.adapter,'actual_source',original)
    assert runtime.preview(prepared,HEAD,'onesku',body())['preview_hash']!=preview['preview_hash']
