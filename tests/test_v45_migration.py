from tests.historical_operating_schema import post_v60_object
from datetime import datetime,timezone
import os
from uuid import uuid4
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
import pytest
from sqlalchemy import create_engine,inspect,text
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base
from apps.api.task_transition_models import TaskTransitionFact as Fact

HEAD='ad4502e39170'
PARENT='ef44ac902b31'


def historical_metadata(obj,name,kind,*_):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    table=name if kind=='table' else obj.table.name
    return table not in {'sku_attributes','sku_attribute_history','process_raci_revisions'}


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='task_migration_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as conn:config.attributes['connection']=conn;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def test_exact_schema_and_empty_roundtrip(migrated):
    engine,config=migrated
    with engine.begin() as conn:
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        assert {row['name'] for row in inspect(conn).get_columns('task_transition_facts')}==set(Fact.__table__.columns.keys())
        config.attributes['connection']=conn;command.downgrade(config,PARENT);command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]


def test_sql_immutability_and_populated_downgrade_guard(migrated):
    engine,config=migrated
    with engine.begin() as conn:
        conn.execute(Fact.__table__.insert().values(id='proof',tenant_id='one',task_id='legacy',kind='status_changed',
            from_status='open',to_status='done',old_version=7,new_version=8,event_at=datetime.now(timezone.utc),
            created_at=datetime.now(timezone.utc),mode='manual',source_kind='fixture.transition',fingerprint='a'*64,
            interval_basis='unknown',unknown_reason='no_observed_interval_start'))
    for statement in ['UPDATE task_transition_facts SET mode=mode','DELETE FROM task_transition_facts']:
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(text(statement))
    with pytest.raises(RuntimeError,match='Cannot downgrade observed task facts'):
        with engine.begin() as conn:config.attributes['connection']=conn;command.downgrade(config,PARENT)
    with engine.connect() as conn:assert conn.scalar(text('SELECT COUNT(*) FROM task_transition_facts'))==1
