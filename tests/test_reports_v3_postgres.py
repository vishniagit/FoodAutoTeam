"""P9 real copy: reconciliation, HTTP performance, concurrency and migrations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import os
import sys
from pathlib import Path
from threading import Barrier
import time
import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from check_facts import copy_engine, check
from apps.api.main import app
from apps.api.models import Audit
from apps.api.report_models import FactSKUDay, SavedReport
from apps.api.report_schemas import Query, ReportCreate, ReportUpdate
from apps.api.services import reports_v3 as reports, facts_v3
from apps.api.security import actor
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics


@pytest.fixture(scope='module')
def engine():
    if not os.getenv('P9_TEST_DATABASE_URL'): pytest.skip('P9-owned disposable PostgreSQL required')
    engine=copy_engine()
    yield engine
    engine.dispose()


def user(tenant): return {'id':'p9-validator','tenant_id':tenant,'roles':['admin'],'demo':False}


def test_copy_reconciliation_and_jsonb(engine):
    with Session(engine) as db:
        for tenant in db.scalars(select(FactSKUDay.tenant_id).distinct()):
            rows=check(db,tenant,date(2026,9,1),date(2026,10,31))
            assert all(row['matched'] for row in rows)
        assert db.scalar(text("SELECT data_type FROM information_schema.columns WHERE table_name='fact_sku_day' AND column_name='completeness'"))=='jsonb'
        assert db.scalar(select(func.count()).select_from(FactSKUDay))>100


def test_real_http_90day_provider_series_and_top50_comparison(engine):
    with Session(engine) as db:
        tenant=db.scalar(select(FactSKUDay.tenant_id).limit(1))
        facts_v3.rebuild(db,tenant,date(2026,5,5),date(2026,10,31)); db.commit()
        total=db.scalar(select(func.count()).select_from(FactSKUDay).where(FactSKUDay.tenant_id==tenant))
    previous=getattr(app.state,'engine',None); app.state.engine=engine
    app.state.request_limiter=RequestLimiter(config_from_env({})); app.state.request_metrics=RequestMetrics()
    app.dependency_overrides[actor]=lambda:user(tenant)
    try:
        client=TestClient(app); assert client.get('/health').status_code==200
        payloads=[{'metrics':['revenue'],'dimensions':['provider','day'],'period':{'since':'2026-08-03','until':'2026-10-31'},'limit':1000},
                  {'metrics':['revenue','units'],'dimensions':['sku'],'period':{'since':'2026-08-03','until':'2026-10-31'},
                   'compare':'previous_period','limit':50,'sort':[{'key':'revenue','direction':'desc'}]}]
        for payload in payloads:
            times=[]
            for _ in range(3):
                start=time.perf_counter(); response=client.post('/v3/reports/query',json=payload); times.append((time.perf_counter()-start)*1000)
                assert response.status_code==200,response.text
                assert response.json()['rows']
            print(json.dumps({'query':payload,'milliseconds':times,'fact_rows':total,'row_count':response.json()['row_count']},ensure_ascii=False),flush=True)
            assert max(times)<300
    finally:
        app.dependency_overrides.clear(); app.state.engine=previous


def test_concurrent_document_cas_and_audit_transaction(engine):
    person=user('p9-synthetic')
    query=Query(metrics=['revenue'],period={'since':'2026-10-01','until':'2026-10-31'})
    with Session(engine) as db:
        obj=reports.save(db,person,SavedReport,ReportCreate(name='CAS',query=query)); identity=obj['id']; db.commit()
    barrier=Barrier(2)
    def update(name):
        with Session(engine) as db:
            barrier.wait(timeout=10)
            try:
                reports.save(db,person,SavedReport,ReportUpdate(name=name,query=query,version=1),identity)
                db.commit(); return 200
            except HTTPException as error: db.rollback(); return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(update,['Первый','Второй']))
    assert sorted(results)==[200,409]
    with Session(engine) as db:
        assert db.get(SavedReport,identity).version==2
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.tenant_id==person['tenant_id'],Audit.action=='reports.document_saved'))==2
        reports.save(db,person,SavedReport,ReportUpdate(name='Откат',query=query,version=2),identity); db.rollback()
        assert db.get(SavedReport,identity).version==2


def test_migration_check_and_roundtrip_on_empty_new_tables(engine):
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection; command.check(config)
    # Use a separate empty schema in this verified disposable cluster; real copy
    # data and its append-only audit journal are retained until cluster cleanup.
    from sqlalchemy import create_engine
    schema='p9_migration_roundtrip'
    with engine.begin() as connection: connection.execute(text('CREATE SCHEMA '+schema))
    isolated=create_engine(engine.url,connect_args={'options':'-csearch_path='+schema})
    try:
        config=Config('alembic.ini')
        with isolated.begin() as connection:
            config.attributes['connection']=connection
            # P9 tables only: create predecessor schema from metadata without P9.
            from apps.api.models import Base
            names={'fact_sku_day','saved_reports_v3','dashboards_v3','report_schedules_v3','report_deliveries_v3'}
            Base.metadata.create_all(connection,tables=[t for t in Base.metadata.sorted_tables if t.name not in names])
            command.stamp(config,'a3e7c9f1b5d8'); command.upgrade(config,'head'); command.downgrade(config,'a3e7c9f1b5d8'); command.upgrade(config,'head')
    finally: isolated.dispose()


def test_all_dimensions_on_real_postgresql(engine):
    with Session(engine) as db:
        tenant=db.scalar(select(FactSKUDay.tenant_id).where(FactSKUDay.tenant_id!='p9-synthetic').limit(1))
        for dimension in reports.DIMENSIONS:
            result=reports.execute(db,user(tenant),Query(metrics=['revenue'],dimensions=[dimension],
                period={'since':'2026-10-01','until':'2026-10-31'},compare='previous_period'))
            assert result['rows'],dimension
        for dimension,value in [('day','2026-10-15'),('week','2026-10-12'),('month','2026-10-01')]:
            result=reports.execute(db,user(tenant),Query(metrics=['revenue'],dimensions=[dimension],filters={dimension:[value]},
                period={'since':'2026-10-01','until':'2026-10-31'}))
            assert result['rows'][0]['dimensions'][dimension]==value
