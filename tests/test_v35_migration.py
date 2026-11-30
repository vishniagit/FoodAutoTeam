from tests.historical_operating_schema import post_v60_object
from datetime import date, datetime, timezone
from uuid import uuid4
import os
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text, select as sa_select
from sqlalchemy.exc import DatabaseError
from apps.api.catalog_quality_models import CatalogQualitySnapshot
from apps.api.models import Base

HEAD='94b783d52a10'
PREVIOUS='81d642b8f2a1'


def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'process_uat_plans','process_uat_evidence','monthly_survey_evidence','monthly_adoption_reports','forecast_quality_policies','forecast_quality_evidence','forecast_quality_jobs','forecast_quality_job_deliveries','design_project_revisions','task_transition_facts','sku_attributes','sku_attribute_history','process_raci_revisions'}



@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL is not configured')
        schema='migration_v35_'+uuid4().hex
        admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as connection:
            config.attributes['connection']=connection
            command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def insert(connection):
    connection.execute(CatalogQualitySnapshot.__table__.insert().values(id='proof',tenant_id='tenant',
        business_date=date(2030,1,1),week_start=date(2029,12,31),timezone='Europe/Moscow',source_hash='a'*64,cohort_hash='b'*64,
        algorithm='catalog-quality-point-v1',point={},source_summary={},state='measured',actor='actor',created_at=datetime.now(timezone.utc)))


def test_empty_upgrade_downgrade_and_exact_table_shape(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        assert {row['name'] for row in inspect(connection).get_columns('catalog_quality_snapshots')}==set(CatalogQualitySnapshot.__table__.columns.keys())
        assert any(set(row['column_names'])=={'tenant_id','business_date','algorithm','source_hash'} for row in inspect(connection).get_unique_constraints('catalog_quality_snapshots'))
        config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
        assert 'catalog_quality_snapshots' not in inspect(connection).get_table_names()
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]


@pytest.mark.parametrize('action',['UPDATE','DELETE'])
def test_direct_sql_immutable_guard(migrated,action):
    engine,_=migrated
    with engine.begin() as connection:insert(connection)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            connection.execute(text("UPDATE catalog_quality_snapshots SET state='changed'" if action=='UPDATE' else 'DELETE FROM catalog_quality_snapshots'))
    with engine.begin() as connection:assert connection.scalar(text('SELECT COUNT(*) FROM catalog_quality_snapshots'))==1


def test_populated_downgrade_fails_before_data_or_schema_loss(migrated):
    engine,config=migrated
    with engine.begin() as connection:insert(connection)
    with pytest.raises(RuntimeError,match='saved v35'):
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
    with engine.begin() as connection:
        assert connection.scalar(text('SELECT COUNT(*) FROM catalog_quality_snapshots'))==1
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD



def test_postgresql_repeatable_read_keeps_all_sources_consistent_with_independent_writer(migrated,monkeypatch):
    engine,_=migrated
    if engine.dialect.name!='postgresql':pytest.skip('Real PostgreSQL MVCC proof')
    from apps.api.database import migrate
    migrate(engine)
    from sqlalchemy.orm import Session
    from apps.api.models import SKU
    from apps.api.workspace_models import ProductPolicy
    from apps.api.services import catalog_quality_runtime as service
    at=datetime(2030,1,1,10,tzinfo=timezone.utc)
    monkeypatch.setattr(service,'now',lambda:at)
    user={'id':'actor','tenant_id':'tenant','roles':['product_manager']}
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='tenant',code='SKU',name='Synthetic',category='food',stock=1,price=1,cost=1,status='active',channels=[]))
        db.add(ProductPolicy(tenant_id='tenant',sku_id='sku',price_floor=1,price_ceiling=2,is_marked=False,is_vet_controlled=False));db.commit()
    with service.snapshot(engine) as db:
        before=service.collect(db,user)
        assert db.scalar(text('SHOW transaction_isolation'))=='repeatable read'
        assert db.scalar(text('SHOW transaction_read_only'))=='on'
        with Session(engine) as writer:
            writer.get(SKU,'sku').status='archived'
            writer.scalar(sa_select(ProductPolicy)).is_marked=True
            writer.commit()
        during=service.collect(db,user)
        assert during['point']['source_hash']==before['point']['source_hash']
        assert during['point']['sku_total']==1
    assert service.preview(engine,user)['point']['sku_total']==0


def test_postgresql_simultaneous_identical_capture_dedups(migrated,monkeypatch):
    engine,_=migrated
    if engine.dialect.name!='postgresql':pytest.skip('Real PostgreSQL concurrent dedup proof')
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier,Lock
    from apps.api.services import catalog_quality_runtime as service
    from apps.api.domains.catalog_quality import CaptureInput
    at=datetime(2030,1,1,10,tzinfo=timezone.utc)
    monkeypatch.setattr(service,'now',lambda:at)
    user={'id':'actor','tenant_id':'tenant','roles':['product_manager']}
    value=service.preview(engine,user)
    body=CaptureInput(expected_source_hash=value['point']['source_hash'],business_date=value['point']['business_date'])
    original=service.collect;barrier=Barrier(2);mutex=Lock();calls=0
    def aligned(db,actor):
        nonlocal calls
        result=original(db,actor)
        with mutex:calls+=1;wait=calls<=2
        if wait:barrier.wait(timeout=10)
        return result
    monkeypatch.setattr(service,'collect',aligned)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(service.capture,engine,user,body) for _ in range(2)]
        results=[future.result(timeout=20) for future in futures]
    assert results[0]['id']==results[1]['id']
    assert sorted(row['unchanged'] for row in results)==[False,True]
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT COUNT(*) FROM catalog_quality_snapshots'))==1
        assert connection.scalar(text("SELECT COUNT(*) FROM audit WHERE action='catalog_quality.captured'"))==1
