from tests.historical_operating_schema import post_v60_object
from datetime import date, datetime, timezone
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text, UniqueConstraint
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base
from apps.api.forecast_quality_job_models import ForecastQualityJob, ForecastQualityJobDelivery

HEAD='d29483be7160'
PARENT='b618cd430f27'
TABLES=(ForecastQualityJob,ForecastQualityJobDelivery)


def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'design_project_revisions','task_transition_facts','sku_attributes','sku_attribute_history','process_raci_revisions'}


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='weekly_migration_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as conn:
            config.attributes['connection']=conn;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def insert(conn,model,identity='proof'):
    common={'id':identity,'tenant_id':'tenant','sku_id':'sku','scope_hash':'a'*64,'created_at':datetime.now(timezone.utc)}
    if model is ForecastQualityJob:common.update(updated_at=datetime.now(timezone.utc),auto_enabled=False,weekday=0,minute=540,configured_timezone='Europe/Moscow',
        calendar_version=None,manual_policy_id='manual',source_note='Manual source',version=1,last_attempt_at=None)
    else:common.update(week_start=date(2030,4,1),job_id='job',job_version=1,policy_version=1,evidence_id='evidence',notification_id='notice',source_hash='b'*64)
    conn.execute(model.__table__.insert().values(**common))


def test_weekly_job_roundtrip_metadata_unique_and_index_shape(migrated):
    engine,config=migrated
    with engine.begin() as conn:
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        for model in TABLES:
            assert {r['name'] for r in inspect(conn).get_columns(model.__tablename__)}==set(model.__table__.columns.keys())
            assert {r['name'] for r in inspect(conn).get_indexes(model.__tablename__) if not r.get('duplicates_constraint')}=={index.name for index in model.__table__.indexes}
            assert {(r['name'],tuple(r['column_names'])) for r in inspect(conn).get_unique_constraints(model.__tablename__)}=={
                (constraint.name,tuple(c.name for c in constraint.columns)) for constraint in model.__table__.constraints if isinstance(constraint,UniqueConstraint)}
        config.attributes['connection']=conn;command.downgrade(config,PARENT)
        assert not {m.__tablename__ for m in TABLES}&set(inspect(conn).get_table_names())
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]


@pytest.mark.parametrize('model',(ForecastQualityJobDelivery,))
@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_weekly_job_sql_guards_and_atomic_rollback(migrated,model,verb):
    engine,_=migrated
    with engine.begin() as conn:insert(conn,model)
    other=ForecastQualityJob
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:
            insert(conn,other)
            conn.execute(text(f"UPDATE {model.__tablename__} SET sku_id='tampered'" if verb=='UPDATE' else f'DELETE FROM {model.__tablename__}'))
    with engine.connect() as conn:
        assert conn.scalar(text(f'SELECT sku_id FROM {model.__tablename__}'))=='sku'
        assert conn.scalar(text(f'SELECT COUNT(*) FROM {other.__tablename__}'))==0


@pytest.mark.parametrize('model',TABLES)
def test_weekly_job_populated_downgrade_checks_both_before_any_ddl(migrated,model):
    engine,config=migrated
    with engine.begin() as conn:insert(conn,model)
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as conn:config.attributes['connection']=conn;command.downgrade(config,PARENT)
    with engine.connect() as conn:
        assert {m.__tablename__ for m in TABLES}<=set(inspect(conn).get_table_names())
        assert conn.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert conn.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1
    if model is ForecastQualityJobDelivery:
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(text(f'DELETE FROM {model.__tablename__}'))


def test_weekly_job_policy_scope_uniqueness(migrated):
    engine,_=migrated
    with engine.begin() as conn:insert(conn,ForecastQualityJob)
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:insert(conn,ForecastQualityJob,'another-id')
    with engine.connect() as conn:assert conn.scalar(text('SELECT COUNT(*) FROM forecast_quality_jobs'))==1
