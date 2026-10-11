from tests.historical_operating_schema import post_v60_object
from datetime import date, datetime, timezone
from uuid import uuid4
import os
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError
from apps.api.supply_risk_models import SupplyRiskEvidence
from apps.api.models import Base

HEAD='81d642b8f2a1'
PREVIOUS='ce2148d732a0'


def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'catalog_quality_snapshots','process_uat_plans','process_uat_evidence','monthly_survey_evidence','monthly_adoption_reports','forecast_quality_policies','forecast_quality_evidence','forecast_quality_jobs','forecast_quality_job_deliveries','design_project_revisions','task_transition_facts','sku_attributes','sku_attribute_history','process_raci_revisions'}


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL is not configured')
        schema='migration_v34_'+uuid4().hex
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
    connection.execute(SupplyRiskEvidence.__table__.insert().values(id='proof',tenant_id='tenant',order_id='order',sku_id='sku',order_version=1,
        business_date=date(2030,1,1),previous_on=date(2030,1,1),expected_on=date(2030,1,3),horizon_days=84,source_hash='a'*64,preview_hash='b'*64,
        source_snapshot={},result={},state='insufficient_data',origin='manual',actor='actor',created_at=datetime.now(timezone.utc)))


def test_empty_upgrade_downgrade_and_exact_table_shape(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        assert {row['name'] for row in inspect(connection).get_columns('supply_risk_evidence')}==set(SupplyRiskEvidence.__table__.columns.keys())
        assert any(set(row['column_names'])=={'tenant_id','order_id','order_version','business_date','source_hash'} for row in inspect(connection).get_unique_constraints('supply_risk_evidence'))
        config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
        assert 'supply_risk_evidence' not in inspect(connection).get_table_names()
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,
            'include_object':historical_metadata}),Base.metadata)==[]


@pytest.mark.parametrize('action',['UPDATE','DELETE'])
def test_direct_sql_immutable_guard(migrated,action):
    engine,_=migrated
    with engine.begin() as connection:insert(connection)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            connection.execute(text("UPDATE supply_risk_evidence SET state='changed'" if action=='UPDATE' else 'DELETE FROM supply_risk_evidence'))
    with engine.begin() as connection:assert connection.scalar(text('SELECT COUNT(*) FROM supply_risk_evidence'))==1


def test_populated_downgrade_fails_before_data_or_schema_loss(migrated):
    engine,config=migrated
    with engine.begin() as connection:insert(connection)
    with pytest.raises(RuntimeError,match='saved v34'):
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
    with engine.begin() as connection:
        assert connection.scalar(text('SELECT COUNT(*) FROM supply_risk_evidence'))==1
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
