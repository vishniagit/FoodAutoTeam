from tests.historical_operating_schema import post_v60_object
from datetime import datetime, timezone
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from sqlalchemy import create_engine, inspect, text, UniqueConstraint
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.models import Base
from apps.api import allocation_models, receipt_evidence_models, attachment_models
from sqlalchemy import JSON, DateTime, Date, Numeric, Integer, LargeBinary
from decimal import Decimal
from datetime import date


def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    future={'price_economics_policies','price_recommendation_evidence','supply_risk_evidence','catalog_quality_snapshots','process_uat_plans','process_uat_evidence','monthly_survey_evidence','monthly_adoption_reports','forecast_quality_policies','forecast_quality_evidence','forecast_quality_jobs','forecast_quality_job_deliveries','design_project_revisions','task_transition_facts','sku_attributes','sku_attribute_history','process_raci_revisions'}
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table in future:return False
    if kind=='column' and table=='price_change_reviews' and name=='economics_evidence_id':return False
    return name not in {'sales_signal_policies','sales_signal_evaluations'} if kind=='table' else getattr(getattr(obj,'table',None),'name',None) not in {'sales_signal_policies','sales_signal_evaluations'}

HEAD = 'b32749dc15af'
PREVIOUS = 'e309c5d217b8'
TABLES = ('receipt_evidence', 'lot_charge_allocations')


@pytest.fixture(params=['sqlite', 'postgresql'])
def migrated(request, tmp_path):
    admin = None
    if request.param == 'postgresql':
        url = os.getenv('TEST_DATABASE_URL')
        if not url:
            pytest.skip('TEST_DATABASE_URL is not configured')
        schema = 'migration_v29_' + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine('sqlite:///' + str(tmp_path / 'v29.db'))
    config = Config('alembic.ini')
    try:
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.upgrade(config, PREVIOUS)
            command.upgrade(config, HEAD)
        yield engine, config
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def insert(connection,name,identity=None,object_type='receipt'):
    table=Base.metadata.tables[name];values={}
    for column in table.columns:
        if column.nullable or column.default is not None:continue
        if isinstance(column.type,JSON):value={}
        elif isinstance(column.type,DateTime):value=datetime.now(timezone.utc)
        elif isinstance(column.type,Date):value=date(2026,1,1)
        elif isinstance(column.type,Numeric):value=Decimal('1.00')
        elif isinstance(column.type,Integer):value=1
        elif isinstance(column.type,LargeBinary):value=b'synthetic photo'
        else:value='synthetic'[:column.type.length] if getattr(column.type,'length',None) else 'synthetic'
        values[column.name]=value
    values.update(id=identity or name,tenant_id='synthetic')
    if name=='attachments':values['object_type']=object_type
    connection.execute(table.insert().values(**values))


def test_v29_empty_roundtrip_metadata(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
        assert not set(TABLES)&set(inspect(connection).get_table_names())
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        for name in TABLES:
            actual={(i['name'],tuple(i['column_names']),i['unique']) for i in inspect(connection).get_indexes(name) if not i.get('duplicates_constraint')}
            expected={(i.name,tuple(c.name for c in i.columns),i.unique) for i in Base.metadata.tables[name].indexes}
            assert actual==expected
            assert {tuple(c['column_names']) for c in inspect(connection).get_unique_constraints(name)}=={tuple(c.name for c in i.columns) for i in Base.metadata.tables[name].constraints if isinstance(i,UniqueConstraint)}


@pytest.mark.parametrize('name',[*TABLES,'attachments'])
def test_each_populated_evidence_refuses_downgrade(migrated,name):
    engine,config=migrated
    with engine.begin() as connection:insert(connection,name)
    with pytest.raises(RuntimeError,match='Cannot downgrade saved v29 evidence'):
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
    with engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision()==HEAD
        assert set(TABLES)<=set(inspect(connection).get_table_names())
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {name}'))==1
    for statement in (f"UPDATE {name} SET tenant_id='changed'",f'DELETE FROM {name}'):
        with pytest.raises(DatabaseError,match='append-only'):
            with engine.begin() as connection:connection.execute(text(statement))


@pytest.mark.parametrize('field,value',[('sha256',"'changed'"),('data',None),('object_type',"'sku'"),('object_id',"'changed'"),('object_version','2'),('note',"'changed'")])
def test_receipt_photo_all_fields_immutable(migrated,field,value):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,'attachments')
    with pytest.raises(DatabaseError,match='append-only'):
        with engine.begin() as connection:
            if field=='data':connection.execute(text("UPDATE attachments SET data=:blob"),{'blob':b'changed'})
            else:connection.execute(text(f'UPDATE attachments SET {field}={value}'))


def test_other_attachments_mutable_but_cannot_become_receipt(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        insert(connection,'attachments',object_type='sku');connection.execute(text("UPDATE attachments SET note='allowed'"))
    with pytest.raises(DatabaseError,match='append-only'):
        with engine.begin() as connection:connection.execute(text("UPDATE attachments SET object_type='receipt'"))
    with engine.begin() as connection:
        config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
        assert connection.scalar(text('SELECT COUNT(*) FROM attachments'))==1


def test_evidence_failure_rolls_back_companion_mutation(migrated):
    engine,_=migrated
    with engine.begin() as connection:
        insert(connection,'attachments',object_type='sku');insert(connection,'receipt_evidence')
    with pytest.raises(DatabaseError,match='append-only'):
        with engine.begin() as connection:
            connection.execute(text("UPDATE attachments SET note='would rollback'"))
            connection.execute(text("DELETE FROM receipt_evidence"))
    with engine.connect() as connection:assert connection.scalar(text('SELECT note FROM attachments'))==''
