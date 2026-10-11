"""Actual additive schema/SQL guard proof on isolated SQLite and PostgreSQL."""
from tests.historical_operating_schema import post_v60_object
from datetime import datetime,date,timezone
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,inspect,text,UniqueConstraint
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base
from apps.api.sku_attribute_models import SKUAttribute as Attribute,SKUAttributeHistory as History

HEAD='c846fd392e71'
PARENT='ad4502e39170'
TABLES=(Attribute,History)

def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'process_raci_revisions','rule_config_evidence','core_field_provenance','core_field_history'} and not (kind=='column' and table=='rules' and name=='config_version') and not (kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'})

@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='attribute_migration_'+uuid4().hex;admin=create_engine(url)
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
            assert schema.startswith('attribute_migration_') and len(schema)==len('attribute_migration_')+32
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()

def insert(connection,model,identity='proof',key='handling_note',request_key='request'):
    common={'id':identity,'tenant_id':'tenant','sku_id':'sku','key':key,'version':1,'sku_version':1,
        'owner_role':'logistician','source_kind':'manual','effective_on':date(2026,10,1),'created_at':datetime.now(timezone.utc)}
    if model is Attribute:common.update(value='Registered manual note',source_ref='Register 12',updated_at=datetime.now(timezone.utc))
    else:common.update(idempotency_key=request_key,request_hash='a'*64,previous_hash=None,fingerprint='b'*64,snapshot={'value':'Registered manual note'})
    connection.execute(model.__table__.insert().values(**common))

def test_actual_attribute_migration_metadata_shape_and_empty_roundtrip(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        for model in TABLES:
            assert {column['name'] for column in inspect(connection).get_columns(model.__tablename__)}==set(model.__table__.columns.keys())
            assert {index['name'] for index in inspect(connection).get_indexes(model.__tablename__) if not index.get('duplicates_constraint')}=={index.name for index in model.__table__.indexes}
            assert {(constraint['name'],tuple(constraint['column_names'])) for constraint in inspect(connection).get_unique_constraints(model.__tablename__)}=={
                (constraint.name,tuple(column.name for column in constraint.columns)) for constraint in model.__table__.constraints if isinstance(constraint,UniqueConstraint)}
        config.attributes['connection']=connection;command.downgrade(config,PARENT)
        assert not {model.__tablename__ for model in TABLES}&set(inspect(connection).get_table_names())
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]

@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_actual_attribute_sql_guard_atomic_transaction_rollback(migrated,verb):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,History)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            insert(connection,Attribute)
            connection.execute(text("UPDATE sku_attribute_history SET source_kind='forged'" if verb=='UPDATE' else 'DELETE FROM sku_attribute_history'))
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT source_kind FROM sku_attribute_history'))=='manual'
        assert connection.scalar(text('SELECT COUNT(*) FROM sku_attributes'))==0

@pytest.mark.parametrize('model',TABLES)
def test_actual_attribute_populated_downgrade_refuses_all_data(migrated,model):
    engine,config=migrated
    with engine.begin() as connection:insert(connection,model)
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as connection:config.attributes['connection']=connection;command.downgrade(config,PARENT)
    with engine.connect() as connection:
        assert {model.__tablename__ for model in TABLES}<=set(inspect(connection).get_table_names())
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1
    if model is History:
        with pytest.raises(DatabaseError):
            with engine.begin() as connection:connection.execute(text('DELETE FROM sku_attribute_history'))

@pytest.mark.parametrize('model',TABLES)
def test_actual_attribute_uniqueness_and_exact_request_dedup(migrated,model):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,model)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:insert(connection,model,'second')
    if model is History:
        with pytest.raises(DatabaseError):
            with engine.begin() as connection:insert(connection,model,'other-key','fragile_handling')
    with engine.connect() as connection:assert connection.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1
