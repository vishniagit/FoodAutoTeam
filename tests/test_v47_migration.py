from tests.historical_operating_schema import post_v60_object
from datetime import date,datetime,timezone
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
from apps.api.raci_models import ProcessRACIRevision as Revision

HEAD='c947ab6e2810'
PARENT='c846fd392e71'


def historical_metadata(obj,name,kind,*_):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    return not (kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'})


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='raci_migration_'+uuid4().hex;admin=create_engine(url)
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


def proof(**values):
    return dict(id='proof',tenant_id='one',map_id='map',map_version_id='version',map_number=1,revision=1,
        actor='registered-author',created_at=datetime.now(timezone.utc),effective_on=date(2026,10,6),
        source_note='Manual RACI discussion',source_hash='a'*64,snapshot_hash='b'*64,payload_hash='c'*64,
        idempotency_key='proof-key',state='incomplete',snapshot={},**values)


def test_exact_schema_empty_roundtrip_preserves_parent(migrated):
    engine,config=migrated
    with engine.begin() as conn:
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        assert {row['name'] for row in inspect(conn).get_columns('process_raci_revisions')}==set(Revision.__table__.columns.keys())
        config.attributes['connection']=conn;command.downgrade(config,PARENT);command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]


def test_actual_sql_immutability_unique_revision_and_populated_downgrade(migrated):
    engine,config=migrated
    with engine.begin() as conn:conn.execute(Revision.__table__.insert().values(**proof()))
    for statement in ['UPDATE process_raci_revisions SET source_note=source_note','DELETE FROM process_raci_revisions']:
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(text(statement))
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:conn.execute(Revision.__table__.insert().values(**{**proof(),'id':'other','idempotency_key':'other-key'}))
    with pytest.raises(RuntimeError,match='Cannot downgrade populated RACI history'):
        with engine.begin() as conn:config.attributes['connection']=conn;command.downgrade(config,PARENT)
    with engine.connect() as conn:assert conn.scalar(text('SELECT COUNT(*) FROM process_raci_revisions'))==1


def test_raw_sql_source_size_and_field_constraints(migrated):
    engine,_=migrated
    for changed in ({'snapshot':{'oversized':'x'*2097152}},{'source_hash':'wrong'},{'state':'accepted'}, {'source_note':'x'}):
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(Revision.__table__.insert().values(**{**proof(),**changed}))
    with engine.connect() as conn:assert conn.scalar(text('SELECT COUNT(*) FROM process_raci_revisions'))==0
