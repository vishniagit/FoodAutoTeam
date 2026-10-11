from tests.historical_operating_schema import post_v60_object
from datetime import datetime, timezone
import json
import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from apps.api.models import Base
from apps.api.digest_models import DigestDelivery  # noqa: F401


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
    return name not in {'import_defects','import_defect_decisions','receipt_evidence','lot_charge_allocations','sales_signal_policies','sales_signal_evaluations'} if kind=='table' else getattr(getattr(obj,'table',None),'name',None) not in {'import_defects','import_defect_decisions','receipt_evidence','lot_charge_allocations','sales_signal_policies','sales_signal_evaluations'}

HEAD='f6a237bc8910'
PREVIOUS='c871df3e90a2'


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL is not configured')
        schema='migration_v27_'+uuid4().hex
        admin=create_engine(url)
        with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:
        engine=create_engine('sqlite:///'+str(tmp_path/'v27.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as conn:
            config.attributes['connection']=conn
            command.upgrade(config,PREVIOUS)
        yield engine,config
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def migrate(engine,config,direction,revision):
    with engine.begin() as conn:
        config.attributes['connection']=conn
        getattr(command,direction)(config,revision)


def seed(engine,sections='OMIT'):
    # Use the actual reflected schema, so legacy rows genuinely predate sections.
    at=datetime(2030,1,7,tzinfo=timezone.utc).isoformat()
    values={'id':'synthetic','tenant_id':'synthetic','role':'head','policy_id':'synthetic',
        'policy_version':1,'frequency':'daily','window_key':'2030-01-07','timezone':'UTC',
        'period_start':at,'period_end':at,'as_of':at,'counts':'{}','links':'[]','financials':'{}',
        'scope_hash':'a'*64,'source_hash':'b'*64,'notification_id':'synthetic','created_at':at,'updated_at':at}
    if sections!='OMIT':values['sections']=json.dumps(sections)
    columns=','.join(values)
    bindings=','.join(':'+key for key in values)
    with engine.begin() as conn:
        conn.execute(text(f'INSERT INTO digest_deliveries ({columns}) VALUES ({bindings})'),values)


def rows(engine):
    with engine.connect() as conn:return [dict(row) for row in conn.execute(text('SELECT * FROM digest_deliveries')).mappings()]


def assert_guards(engine):
    for statement in ("UPDATE digest_deliveries SET role='buyer'",'DELETE FROM digest_deliveries'):
        with pytest.raises(DatabaseError,match='append-only'):
            with engine.begin() as conn:conn.execute(text(statement))


def test_v27_empty_roundtrip_no_drift_and_guard_identity(migrated):
    engine,config=migrated
    migrate(engine,config,'upgrade',HEAD)
    with engine.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision()==HEAD
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        column=next(c for c in inspect(conn).get_columns('digest_deliveries') if c['name']=='sections')
        assert column['nullable'] is True and column['default'] is None
    migrate(engine,config,'downgrade',PREVIOUS)
    migrate(engine,config,'upgrade',HEAD)
    seed(engine)
    assert_guards(engine)


def test_v27_legacy_row_preserved_null_downgrade_and_guards(migrated):
    engine,config=migrated
    seed(engine)
    before=rows(engine)
    assert_guards(engine)
    migrate(engine,config,'upgrade',HEAD)
    after=rows(engine)
    assert after==[{**before[0],'sections':None}]
    assert_guards(engine)
    migrate(engine,config,'downgrade',PREVIOUS)
    assert rows(engine)==before
    assert_guards(engine)
    migrate(engine,config,'upgrade',HEAD)
    assert rows(engine)==after


@pytest.mark.parametrize('sections',[{},[],None,{'prices':{'items':[{'price':'11.00'}]}}])
def test_v27_sections_evidence_blocks_downgrade_before_ddl(migrated,sections):
    engine,config=migrated
    migrate(engine,config,'upgrade',HEAD)
    seed(engine,sections)
    before=rows(engine)
    with pytest.raises(RuntimeError,match='Cannot downgrade saved v27 sections'):
        migrate(engine,config,'downgrade',PREVIOUS)
    with engine.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision()==HEAD
        assert 'sections' in {c['name'] for c in inspect(conn).get_columns('digest_deliveries')}
    assert rows(engine)==before
    assert_guards(engine)


def test_v27_guard_rejects_direct_sections_change(migrated):
    engine,config=migrated
    migrate(engine,config,'upgrade',HEAD);seed(engine,{})
    with pytest.raises(DatabaseError,match='append-only'):
        with engine.begin() as conn:
            conn.execute(text("UPDATE digest_deliveries SET sections=NULL"))
    assert rows(engine)[0]['sections'] is not None


def test_v27_python_none_is_sql_null_not_json_null(migrated):
    engine,config=migrated
    migrate(engine,config,'upgrade',HEAD)
    at=datetime(2030,1,7,tzinfo=timezone.utc)
    with Session(engine) as db:
        db.add(DigestDelivery(tenant_id='synthetic',role='head',policy_id='synthetic',policy_version=1,
            frequency='daily',window_key='2030-01-07',timezone='UTC',period_start=at,period_end=at,as_of=at,
            counts={},links=[],financials={},sections=None,scope_hash='a'*64,source_hash='b'*64,notification_id='synthetic'))
        db.commit()
    with engine.connect() as conn:
        assert conn.scalar(text('SELECT COUNT(*) FROM digest_deliveries WHERE sections IS NULL'))==1
    migrate(engine,config,'downgrade',PREVIOUS)
    assert len(rows(engine))==1
    assert_guards(engine)
