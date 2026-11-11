from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.calendar_models import BusinessCalendar
from apps.api.domains import planning as api, forecast_decisions as decisions
from apps.api.forecast_models import ForecastDecision
from apps.api.models import Base, SKU
from apps.api.security import actor
from apps.api.services import scoped_planning as service
from apps.api.workspace_models import ProductPolicy, SalesDay, Supplier
from test_scoped_planning import AT, SCOPE
from test_postgres import postgres  # noqa: F401
from procurement_fixtures import register


def seed(engine, calendar=True):
    with Session(engine) as db:
        db.add(SKU(id='one',tenant_id='one',code='one',name='One',category='food',stock=5,price=100,cost=444))
        db.add(Supplier(id='supplier',tenant_id='one',name='Supplier',country='RU',language='ru',lead_days=7,moq=10,pack_size=5))
        db.add(ProductPolicy(tenant_id='one',sku_id='one',price_floor=1,price_ceiling=200,safety_days=7,shelf_life_days=180))
        register(db,'one','one','supplier')
        if calendar:db.add(BusinessCalendar(id='calendar',tenant_id='one',timezone='Europe/Moscow'))
        for index in range(1,57):
            db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='main',day=date(2027,1,1)-timedelta(days=index),units=3,stock=1,revenue=Decimal('987654.32')))
        db.commit()


def application(engine, monkeypatch):
    app=FastAPI();app.state.engine=engine;app.include_router(api.router);app.include_router(decisions.router)
    app.dependency_overrides[actor]=lambda:{'id':'actor','tenant_id':'one','roles':['head'],'demo':False}
    monkeypatch.setattr(api,'now',lambda:AT)
    return app


BODY={'sku_id':'one','supplier_id':'supplier','sku_version':1,'demand_scope':SCOPE,'title':'Scoped frozen transaction'}


def test_sqlite_write_guard_precedes_reads_and_blocks_independent_source_writer(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'scoped.db'),connect_args={'check_same_thread':False,'timeout':0.1})
    Base.metadata.create_all(engine);seed(engine)
    original=service.read_source;attempts=[]
    def read(*args):
        def writer():
            try:
                with engine.begin() as db:db.execute(text("UPDATE skus SET cost=987654,version=version+1 WHERE id='one'"))
            except DatabaseError as error:return 'locked' in str(error.orig).lower()
            return False
        with ThreadPoolExecutor(max_workers=1) as pool:attempts.append(pool.submit(writer).result(timeout=5))
        return original(*args)
    monkeypatch.setattr(service,'read_source',read)
    with TestClient(application(engine,monkeypatch)) as client:
        response=client.post('/forecast-decisions',json=BODY)
        assert response.status_code==201,response.text
        saved=response.json()
        assert attempts==[True] and saved['input_snapshot']['sku']['version']==1 and saved['input_snapshot']['sku']['cost']=='444.00'
        assert client.get('/forecast-decisions/'+saved['id']+'/replay').json()['matches']
    engine.dispose()


def test_scoped_audit_failure_rolls_back_whole_snapshot(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'rollback.db'),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine);seed(engine)
    def broken(*_):raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(decisions,'log',broken)
    with TestClient(application(engine,monkeypatch)) as client:
        with pytest.raises(RuntimeError,match='synthetic audit failure'):client.post('/forecast-decisions',json=BODY)
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(ForecastDecision))==0
    engine.dispose()


def test_postgres_scoped_snapshot_locks_supplier_sku_and_calendar_before_capture(postgres,monkeypatch):
    seed(postgres);original=service.read_source;attempts=[]
    def writer(table,identity):
        try:
            with postgres.begin() as db:
                db.execute(text("SET LOCAL lock_timeout='300ms'"))
                db.execute(text(f'UPDATE {table} SET version=version+1 WHERE id=:id'),{'id':identity})
        except DatabaseError as error:return getattr(error.orig,'sqlstate',None)
        return 'unexpected_success'
    def read(*args):
        with ThreadPoolExecutor(max_workers=3) as pool:
            values=[pool.submit(writer,table,identity) for table,identity in [('suppliers','supplier'),('skus','one'),('business_calendars','calendar')]]
            attempts.extend(value.result(timeout=5) for value in values)
        return original(*args)
    monkeypatch.setattr(service,'read_source',read)
    with TestClient(application(postgres,monkeypatch)) as client:
        response=client.post('/forecast-decisions',json=BODY)
        assert response.status_code==201,response.text
        assert attempts==['55P03']*3
        row=response.json();assert row['result_snapshot']['forecast']['daily']=='3.000000'
        assert row['result_snapshot']['recommendation']['quantity']==40
        assert client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']


def test_postgres_absent_calendar_default_freeze_blocks_first_configuration_insert(postgres,monkeypatch):
    seed(postgres,calendar=False);original=service.read_source;attempts=[]
    def writer():
        try:
            with postgres.begin() as db:
                db.execute(text("SET LOCAL lock_timeout='300ms'"))
                db.execute(text("INSERT INTO business_calendars(id,tenant_id,created_at,updated_at,timezone,workweek,start_minute,end_minute,overrides,version) VALUES('new','one',now(),now(),'UTC','[]',540,1080,'[]',1)"))
        except DatabaseError as error:return getattr(error.orig,'sqlstate',None)
        return 'unexpected_success'
    def read(*args):
        with ThreadPoolExecutor(max_workers=1) as pool:attempts.append(pool.submit(writer).result(timeout=5))
        return original(*args)
    monkeypatch.setattr(service,'read_source',read)
    with TestClient(application(postgres,monkeypatch)) as client:
        response=client.post('/forecast-decisions',json=BODY)
        assert response.status_code==201,response.text
        assert attempts==['55P03'] and response.json()['result_snapshot']['scoped_source']['timezone']=='Europe/Moscow'


def test_postgres_exact_labels_no_financial_source_and_old_new_replay(postgres,monkeypatch):
    seed(postgres)
    with Session(postgres) as db:
        db.add(SalesDay(tenant_id='one',sku_id='one',channel='Ozon',account='main',day=date(2026,12,31),units=999,stock=1,revenue=987654))
        db.commit()
    with TestClient(application(postgres,monkeypatch)) as client:
        options=client.get('/planning/demand-options?sku_id=one&q=MAIN').json()['items']
        assert options==[{'channel':'Ozon','manual_account_label':'main'},{'channel':'WB','manual_account_label':'main'}]
        for mode in ['baseline','seasonal']:
            scoped=client.post('/forecast-decisions',json={**BODY,'forecast_mode':mode}).json()
            assert scoped['algorithm_version'].endswith('scoped-v2') and scoped['result_snapshot']['forecast']['daily']=='3.000000'
            assert '987654' not in str(scoped['result_snapshot'])
            assert client.get('/forecast-decisions/'+scoped['id']+'/replay').json()['matches']
        legacy={key:value for key,value in BODY.items() if key!='demand_scope'}
        row=client.post('/forecast-decisions',json=legacy).json()
        assert row['algorithm_version']=='weighted56-v1' and client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']
