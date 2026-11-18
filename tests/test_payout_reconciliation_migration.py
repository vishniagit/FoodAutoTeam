"""Actual52 explicit migration proof, isolated SQLite/native PostgreSQL only."""
from tests.historical_operating_schema import post_v60_object
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,inspect,text,update,delete,select
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.models import Base,Task
from apps.api.payout_reconciliation_models import ExpectedPayout as Expected,BankReceipt as Receipt,PayoutReconciliationEvent as Event
from apps.api.services import payout_reconciliation as service

HEAD='c952ad126360'
PARENT='c951fc015250'


def historical_metadata(obj,name,kind,*_):
    if post_v60_object(obj,name,kind):return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Owned native PostgreSQL session is not configured')
        schema='payout_migration_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as conn:conn.execute(text('CREATE SCHEMA '+schema))
        engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'payout.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as conn:config.attributes['connection']=conn;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('payout_migration_') and len(schema)==len('payout_migration_')+32
            with admin.begin() as conn:conn.execute(text('DROP SCHEMA '+schema+' CASCADE'))
            admin.dispose()


def test_actual52_metadata_indexes_empty_roundtrip(migrated):
    engine,config=migrated
    with engine.begin() as conn:
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        for model in (Expected,Receipt,Event):
            assert {c['name'] for c in inspect(conn).get_columns(model.__tablename__)}==set(model.__table__.columns.keys())
            assert {i['name'] for i in inspect(conn).get_indexes(model.__tablename__) if not i.get('duplicates_constraint')}=={i.name for i in model.__table__.indexes}
        config.attributes['connection']=conn;command.downgrade(config,PARENT);command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]


def sources(db):
    user={'id':'financial-proof','tenant_id':'one','roles':['finance'],'demo':True};date=service.now().date().isoformat()
    common={'amount':'100.00','reference':'ref','source_ref':'Registered manual document','source_note':'Explicit synthetic migration proof','channel':'WB','account':'manual account','source_transaction_id':'row1'}
    exp,_=service.create(db,user,'expected',{**common,'expected_on':date,'idempotency_key':str(uuid4())})
    rec,_=service.create(db,user,'receipt',{**common,'received_on':date,'bank_account_label':'manual bank','idempotency_key':str(uuid4())})
    body={'expected_id':exp.id,'expected_version':1,'receipt_id':rec.id,'receipt_version':1,'date_window_days':0,'tolerance':'0.00'}
    snapshot=service.preview(db,user,body)
    payload={**body,'preview_hash':snapshot['preview_hash'],'action':'exception','allocation':'0.00','accept_shortfall':False,'source_note':'Manual exception requires internal review','idempotency_key':str(uuid4())}
    fact,_=service.record(db,user,payload);db.commit()
    return exp.id,rec.id,fact.id


def current_task_columns(engine):
    """The service writes its task through the current ORM; add task columns created after this pinned head."""
    with engine.begin() as conn:
        if 'approval_state' not in {c['name'] for c in inspect(conn).get_columns('tasks')}:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN approval_state VARCHAR(20) NOT NULL DEFAULT 'none'"))
        if 'stage' not in {c['name'] for c in inspect(conn).get_columns('tasks')}:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN stage VARCHAR(60)"))
        columns = {c['name'] for c in inspect(conn).get_columns('tasks')}
        for name, ddl in (('parent_id', 'VARCHAR(36)'), ('schedule_id', 'VARCHAR(36)'), ('schedule_on', 'DATE')):  # T15
            if name not in columns:
                conn.execute(text(f"ALTER TABLE tasks ADD COLUMN {name} {ddl}"))


def test_actual52_sql_guards_and_populated_downgrade(migrated):
    engine,config=migrated
    current_task_columns(engine)
    with Session(engine) as db:
        exp_id,rec_id,event_id=sources(db)
        fact=db.get(Event,event_id)
        assert fact.snapshot['task_created'] and db.get(Task,fact.snapshot['task_id']).object_ref==event_id
    for statement in (update(Expected).where(Expected.id==exp_id).values(source_ref='Changed'),delete(Expected).where(Expected.id==exp_id),
        update(Receipt).where(Receipt.id==rec_id).values(allocated_minor=-1,reconciliation_version=3),delete(Receipt),update(Event).where(Event.id==event_id).values(snapshot_hash='0'*64),delete(Event)):
        with engine.connect() as conn:
            with pytest.raises(DatabaseError):conn.execute(statement)
            conn.rollback()
    with engine.connect() as conn:
        config.attributes['connection']=conn
        with pytest.raises(RuntimeError,match='saved payout'):command.downgrade(config,PARENT)
        conn.rollback()
        assert conn.scalar(select(Event.id))==event_id
