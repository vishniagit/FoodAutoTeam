from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
from datetime import datetime,timezone
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,update,delete,event,text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.workspace_models import ImportBatch,SourceSnapshot
from apps.api.payout_reconciliation_models import PayoutBase,ExpectedPayout as Expected,BankReceipt as Receipt,PayoutReconciliationEvent as Event
from apps.api.domains import payout_reconciliation as domain
from apps.api.services import payout_reconciliation as service
from apps.api.domains import paged_lists
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path

ROOT='/payout-reconciliation'


def test_prototype_upgrade_and_populated_downgrade_fail_closed():
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/payout_reconciliation.py'
    spec=spec_from_file_location('payout_schema_prototype',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://')
    with engine.begin() as connection:module.upgrade(connection)
    with engine.begin() as connection:module.downgrade(connection)
    with engine.begin() as connection:module.upgrade(connection)
    with Session(engine) as db:
        service.create(db,{'id':'financial','roles':['finance'],'tenant_id':'one','demo':True},'expected',expected());db.commit()
    with engine.begin() as connection:
        with pytest.raises(RuntimeError,match='prevent downgrade'):module.downgrade(connection)
        assert connection.scalar(text('SELECT COUNT(*) FROM expected_payouts'))==1
    engine.dispose()


def test_native_postgres_exact_cents_parallel_pair_cas_and_sql_guards():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('Owned native PostgreSQL test session is not configured')
    schema='payout_prep_'+uuid4().hex
    admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text('CREATE SCHEMA '+schema))
    engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    user={'id':'native-finance','tenant_id':'one','roles':['finance'],'demo':True}
    try:
        PayoutBase.metadata.create_all(engine,tables=[Expected.__table__,Receipt.__table__,Event.__table__])
        with Session(engine) as db:
            exp,_=service.create(db,user,'expected',expected(amount='9999999999999999.99',expected_on=datetime.now(timezone.utc).date().isoformat()))
            rec,_=service.create(db,user,'receipt',receipt(amount='9999999999999999.99',received_on=datetime.now(timezone.utc).date().isoformat()))
            db.commit();assert exp.amount_minor==999999999999999999
            body={'expected_id':exp.id,'expected_version':1,'receipt_id':rec.id,'receipt_version':1,'date_window_days':30,'tolerance':'0.00'}
            frozen=service.preview(db,user,body)
            payload={**body,'preview_hash':frozen['preview_hash'],'action':'allocate','allocation':'1.00',
                'accept_shortfall':False,'source_note':'Native concurrent manual allocation','idempotency_key':str(uuid4())}
        barrier=Barrier(2)
        def write(key):
            with Session(engine) as db:
                barrier.wait()
                try:
                    fact,_=service.record(db,user,{**payload,'idempotency_key':key});db.commit();return fact.id
                except Exception as error:
                    db.rollback();return getattr(error,'status_code',type(error).__name__)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(write,[str(uuid4()),str(uuid4())]))
        assert sum(isinstance(value,str) and len(value)==36 for value in results)==1
        assert 409 in results
        with Session(engine) as db:
            assert db.scalar(select(Expected.allocated_minor))==100
            fact=db.scalar(select(Event));assert fact.allocation_minor==100
            identity=fact.id
        for statement in (update(Expected).values(reference='changed'),delete(Receipt),update(Event).where(Event.id==identity).values(action='exception')):
            with engine.connect() as conn:
                with pytest.raises(DatabaseError):conn.execute(statement)
                conn.rollback()
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text('DROP SCHEMA '+schema+' CASCADE'))
        admin.dispose()


def candidate_query(client,exp,**changes):
    return client.get(ROOT+'/expected/'+exp['id']+'/candidates',params={
        'expected_version':exp['version'],'source_hash':exp['source_hash'],**changes})


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:datetime(2026,10,6,12,tzinfo=timezone.utc))
    monkeypatch.setattr(paged_lists,'now',service.now)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[ImportBatch.__table__,SourceSnapshot.__table__,Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__,BusinessCalendar.__table__,TaskTransitionFact.__table__,Expected.__table__,Receipt.__table__,Event.__table__])
    user={'id':'financial-subject','tenant_id':'one','roles':['finance'],'demo':True}
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:yield engine,client,user
    engine.dispose()


def expected(**changes):
    return {'amount':'100.00','reference':'payment-001','source_ref':'Manual payout document','source_transaction_id':str(uuid4()),
        'source_note':'Explicit manual expected payout','idempotency_key':str(uuid4()),'channel':'WB','account':'manual account','expected_on':'2026-10-06',**changes}


def receipt(**changes):
    return {'amount':'100.00','reference':'payment-001','source_ref':'Manual bank document','source_transaction_id':str(uuid4()),
        'source_note':'Explicit manual bank receipt','idempotency_key':str(uuid4()),'channel':'WB','account':'manual account','bank_account_label':'manual bank account','received_on':'2026-10-06',**changes}


def register(client,kind,body):
    response=client.post(ROOT+'/'+kind,json=body);assert response.status_code==201,response.text;return response.json()


def pair(client,expected_body=None,receipt_body=None,**policy):
    exp=register(client,'expected',expected_body or expected());rec=register(client,'receipts',receipt_body or receipt())
    return {'expected_id':exp['id'],'expected_version':exp['version'],'receipt_id':rec['id'],'receipt_version':rec['version'],'date_window_days':0,'tolerance':'0.00',**policy}


def record_body(client,pair,**changes):
    preview=client.post(ROOT+'/preview',json=pair);assert preview.status_code==200,preview.text
    return {**pair,'preview_hash':preview.json()['preview_hash'],'action':'allocate','allocation':'100.00','accept_shortfall':False,
        'source_note':'Explicit reconciliation decision','idempotency_key':str(uuid4()),**changes}
