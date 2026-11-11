"""Actual additive payment schema, transaction and source lock proofs."""
from tests.historical_operating_schema import post_v60_object
from datetime import date,datetime,timezone
from decimal import Decimal
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,inspect,text,select
from sqlalchemy.orm import Session
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base
from apps.api.workspace_models import PurchaseOrder,CashEntry
from apps.api.order_payment_models import OrderPaymentPlan as Plan,OrderPaymentStage as Stage,OrderPaymentEvidence as Evidence
from apps.api.services import order_payments as service

HEAD='c951fc015250'
PARENT='c950eb904140'
TABLES=(Plan,Stage,Evidence)
FUTURE={'expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}

@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='payment_migration_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as connection:config.attributes['connection']=connection;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('payment_migration_') and len(schema)==len('payment_migration_')+32
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()

@pytest.fixture
def runtime_migrated(migrated):
    # Current services use the complete current ORM, while schema proofs stay
    # pinned to the payment migration under test.
    engine,config=migrated
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'head')
    return engine,config

def future(obj,name,kind,reflected,compare):
    if post_v60_object(obj,name,kind):return False
    return (name if kind=='table' else getattr(getattr(obj,'table',None),'name','')) not in FUTURE

def exact_schema(connection):
    return compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':future}),Base.metadata)

def insert(connection,model):
    at=datetime.now(timezone.utc)
    if model is Plan:values={'id':'proof','tenant_id':'tenant','order_id':'order','order_version':1,'order_hash':'a'*64,'version':1,'status':'draft','total_units':10002,'source_ref':'Register','source_note':'Manual source','head_hash':'b'*64,'created_at':at,'updated_at':at}
    elif model is Stage:values={'id':'proof','tenant_id':'tenant','plan_id':'plan','stage_id':'stage','label':'Payment stage','due_on':date(2026,10,10),'amount_units':10002,'cash_entry_id':None,'cash_source_hash':None}
    else:values={'id':'proof','tenant_id':'tenant','plan_id':'plan','sequence':1,'action':'terms','order_version':1,'actor_hash':'a'*64,'idempotency_key':str(uuid4()),'request_hash':'b'*64,'previous_hash':None,'fingerprint':'c'*64,'snapshot':{'test':'frozen'},'payment_stage_id':None,'payment_units':None,'payment_on':None,'created_at':at}
    connection.execute(model.__table__.insert().values(**values))

def test_actual_payment_schema_empty_roundtrip_and_metadata(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        assert exact_schema(connection)==[]
        for model in TABLES:
            assert {column['name'] for column in inspect(connection).get_columns(model.__tablename__)}==set(model.__table__.columns.keys())
            assert {index['name'] for index in inspect(connection).get_indexes(model.__tablename__) if not index.get('duplicates_constraint')}=={index.name for index in model.__table__.indexes}
        config.attributes['connection']=connection;command.downgrade(config,PARENT)
        assert not {model.__tablename__ for model in TABLES}&set(inspect(connection).get_table_names())
        command.upgrade(config,HEAD);assert exact_schema(connection)==[]

@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_actual_payment_immutable_guards_roll_back_other_changes(migrated,verb):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,Evidence)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            insert(connection,Plan)
            connection.execute(text('UPDATE order_payment_evidence SET fingerprint=fingerprint' if verb=='UPDATE' else 'DELETE FROM order_payment_evidence'))
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT COUNT(*) FROM order_payment_evidence'))==1
        assert connection.scalar(text('SELECT COUNT(*) FROM order_payment_plans'))==0

@pytest.mark.parametrize('model',TABLES)
def test_actual_payment_populated_downgrade_rejects_before_any_ddl(migrated,model):
    engine,config=migrated
    with engine.begin() as connection:insert(connection,model)
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as connection:config.attributes['connection']=connection;command.downgrade(config,PARENT)
    with engine.connect() as connection:
        assert {model.__tablename__ for model in TABLES}<=set(inspect(connection).get_table_names())
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1

def test_actual_payment_order_cash_sources_lock_before_snapshot_and_replay_after_commit(runtime_migrated,monkeypatch):
    engine,_=runtime_migrated
    if engine.dialect.name!='postgresql':pytest.skip('Native PostgreSQL independent writer proof')
    actor={'id':'head','tenant_id':'tenant','roles':['head']};at=datetime(2026,10,6,12,tzinfo=timezone.utc);monkeypatch.setattr(service,'now',lambda:at)
    with Session(engine) as db:
        db.add(PurchaseOrder(id='order',tenant_id='tenant',supplier_id='supplier',sku_id='sku',quantity=2,unit_cost=Decimal('50.01'),expected_on=date(2026,10,20),status='approved',version=1))
        db.add(CashEntry(id='cash',tenant_id='tenant',day=date(2026,10,10),amount=Decimal('-100.02'),label='Declared same obligation',actual=False));db.commit()
        selected=service.digest(service.cash_snapshot(db.get(CashEntry,'cash')))
    body=service.TermsInput(version=0,order_version=1,idempotency_key=str(uuid4()),source_ref='Register 12',source_note='Manually authored payment terms',stages=[{'stage_id':'full','label':'Full obligation','due_on':'2026-10-10','amount':'100.02','cash_entry_id':'cash','cash_source_hash':selected}])
    actual=service.link_hash;proof=[]
    def guarded(db,user,stage,lock=False):
        value=actual(db,user,stage,lock)
        for statement in ("UPDATE purchase_orders SET unit_cost=1 WHERE id='order'","UPDATE cash_entries SET label='Changed' WHERE id='cash'"):
            with pytest.raises(DatabaseError) as error:
                with engine.begin() as writer:
                    writer.execute(text("SET LOCAL lock_timeout='100ms'"));writer.execute(text(statement))
            assert getattr(error.value.orig,'sqlstate',None)=='55P03';proof.append(statement)
        return value
    monkeypatch.setattr(service,'link_hash',guarded)
    with Session(engine) as db:
        first=service.save(db,actor,'order',body,'terms');db.commit()
    assert len(proof)==2
    with engine.begin() as writer:writer.execute(text("UPDATE purchase_orders SET version=2,unit_cost=2 WHERE id='order'"));writer.execute(text("UPDATE cash_entries SET label='Changed' WHERE id='cash'"))
    with Session(engine) as db:
        replay=service.save(db,actor,'order',body,'terms');assert replay['unchanged'] and replay['id']==first['id'] and not replay['source_current'];assert db.scalar(select(Evidence.sequence))==1

def test_actual_payment_evidence_failure_rolls_back_ready_version_and_paid_cents(runtime_migrated,monkeypatch):
    engine,_=runtime_migrated;actor={'id':'head','tenant_id':'tenant','roles':['head']};at=datetime(2026,10,6,12,tzinfo=timezone.utc);monkeypatch.setattr(service,'now',lambda:at)
    with Session(engine) as db:
        db.add(PurchaseOrder(id='order',tenant_id='tenant',supplier_id='supplier',sku_id='sku',quantity=2,unit_cost=Decimal('50.01'),expected_on=date(2026,10,20),status='approved',version=1));db.commit()
        body={'version':0,'order_version':1,'idempotency_key':str(uuid4()),'source_ref':'Register','source_note':'Manual terms','stages':[{'stage_id':'full','label':'Full obligation','due_on':'2026-10-10','amount':'100.02'}]}
        service.save(db,actor,'order',service.TermsInput(**body),'terms');db.commit()
        service.save(db,actor,'order',service.ActionInput(version=1,order_version=1,idempotency_key=str(uuid4()),source_ref='Register',source_note='Internal readiness'),'confirm');db.commit()
    real=Session.flush
    def reject(db,*args,**kwargs):
        if any(isinstance(row,Evidence) and row.action=='payment' for row in db.new):raise RuntimeError('Injected immutable evidence failure')
        return real(db,*args,**kwargs)
    monkeypatch.setattr(Session,'flush',reject)
    with Session(engine) as db:
        with pytest.raises(RuntimeError,match='Injected'):service.save(db,actor,'order',service.PaymentInput(version=2,order_version=1,idempotency_key=str(uuid4()),source_ref='Register',source_note='Reported manual payment',stage_id='full',amount='30.01',paid_on='2026-10-06'),'payment')
        db.rollback()
    with Session(engine) as db:
        current=service.present(db,actor,db.scalar(select(Plan)));assert current['version']==2 and current['status']=='ready' and current['paid']=='0.00'
