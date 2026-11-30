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
from apps.api.models import Base
from apps.api import price_economics_models
from sqlalchemy import JSON, DateTime, Date, Numeric, Integer
from decimal import Decimal
from datetime import date

HEAD = 'ce2148d732a0'
PREVIOUS = '9bc721a4ef30'
TABLES = ('price_economics_policies', 'price_recommendation_evidence')


def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    # Compare this historical revision fully; only later additive tables and
    # their columns/indexes are outside its schema contract.
    future={'supply_risk_evidence','catalog_quality_snapshots','process_uat_plans','process_uat_evidence','monthly_survey_evidence','monthly_adoption_reports','forecast_quality_policies','forecast_quality_evidence','forecast_quality_jobs','forecast_quality_job_deliveries','design_project_revisions','task_transition_facts','sku_attributes','sku_attribute_history','process_raci_revisions'}
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in future


@pytest.fixture(params=['sqlite', 'postgresql'])
def migrated(request, tmp_path):
    admin = None
    if request.param == 'postgresql':
        url = os.getenv('TEST_DATABASE_URL')
        if not url:
            pytest.skip('TEST_DATABASE_URL is not configured')
        schema = 'migration_v32_' + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine('sqlite:///' + str(tmp_path / 'v32.db'))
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


def insert(connection,name):
    table=Base.metadata.tables[name];values={}
    for column in table.columns:
        if column.nullable or column.default is not None:continue
        if isinstance(column.type,JSON):value={}
        elif isinstance(column.type,DateTime):value=datetime.now(timezone.utc)
        elif isinstance(column.type,Date):value=date(2026,1,1)
        elif isinstance(column.type,Numeric):value=Decimal('1.00')
        elif isinstance(column.type,Integer):value=1
        else:value='synthetic'[:column.type.length] if getattr(column.type,'length',None) else 'synthetic'
        values[column.name]=value
    values.update(id=name,tenant_id='synthetic')
    connection.execute(table.insert().values(**values))


def test_v32_empty_roundtrip_and_full_metadata(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
        assert not set(TABLES)&set(inspect(connection).get_table_names())
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        for name in TABLES:
            assert {(i['name'],tuple(i['column_names']),i['unique']) for i in inspect(connection).get_indexes(name) if not i.get('duplicates_constraint')}=={(i.name,tuple(c.name for c in i.columns),i.unique) for i in Base.metadata.tables[name].indexes}
            assert {tuple(c['column_names']) for c in inspect(connection).get_unique_constraints(name)}=={tuple(c.name for c in i.columns) for i in Base.metadata.tables[name].constraints if isinstance(i,UniqueConstraint)}


@pytest.mark.parametrize('name',TABLES)
def test_v32_populated_downgrade_preserves_tables_guards_revision(migrated,name):
    engine,config=migrated
    with engine.begin() as connection:insert(connection,name)
    with pytest.raises(RuntimeError,match='Cannot downgrade saved v32 price economics'):
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
    with engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision()==HEAD
        assert set(TABLES)<=set(inspect(connection).get_table_names())
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {name}'))==1


def test_v32_sql_evidence_guards_rollback_policy_changes(migrated):
    engine,_=migrated
    with engine.begin() as connection:
        insert(connection,'price_economics_policies');insert(connection,'price_recommendation_evidence')
    for sql in ["UPDATE price_recommendation_evidence SET state='changed'",'DELETE FROM price_recommendation_evidence']:
        with pytest.raises(DatabaseError,match='append-only'):
            with engine.begin() as connection:
                connection.execute(text('UPDATE price_economics_policies SET version=2'))
                connection.execute(text(sql))
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT version FROM price_economics_policies'))==1
        assert connection.scalar(text('SELECT state FROM price_recommendation_evidence'))=='synthetic'


def test_v32_legacy_price_row_survives_and_nullable_binding_downgrade_guard(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        insert(connection,'price_change_reviews')
        assert connection.scalar(text('SELECT economics_evidence_id FROM price_change_reviews')) is None
        config.attributes['connection']=connection
        command.downgrade(config,PREVIOUS)
        assert 'economics_evidence_id' not in {c['name'] for c in inspect(connection).get_columns('price_change_reviews')}
        assert connection.scalar(text('SELECT COUNT(*) FROM price_change_reviews'))==1
        command.upgrade(config,HEAD)
        assert connection.scalar(text('SELECT economics_evidence_id FROM price_change_reviews')) is None
        connection.execute(text("UPDATE price_change_reviews SET economics_evidence_id=''"))
    with pytest.raises(RuntimeError,match='Cannot downgrade saved v32 price economics'):
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.downgrade(config,PREVIOUS)
    with engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision()==HEAD
        assert connection.scalar(text('SELECT economics_evidence_id FROM price_change_reviews'))==''


def test_v32_pg_config_vs_record_uses_common_sku_lock_order(migrated):
    engine,_=migrated
    if engine.dialect.name!='postgresql':pytest.skip('PostgreSQL locking proof')
    from apps.api.database import migrate
    migrate(engine)
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from sqlalchemy.orm import Session
    from sqlalchemy import select
    from apps.api.models import SKU
    from apps.api.workspace_models import ProductPolicy
    from apps.api.services import price_economics as service
    user={'id':'synthetic','tenant_id':'synthetic','roles':['head']}
    values={'version':0,'enabled':True,'fees_pct':'10','ad_pct':'5','logistics_per_unit':'0','fee_source_ref':'Synthetic fees','ad_source_ref':'Synthetic ads','logistics_source_ref':'Synthetic logistics','cost_source_ref':'Synthetic cost','effective_from':'2020-01-01'}
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='synthetic',code='SYN',name='Synthetic locking proof',category='synthetic',price=100,cost=65,stock=1,status='active'))
        db.add(ProductPolicy(tenant_id='synthetic',sku_id='sku',price_floor=80,price_ceiling=200,min_margin_pct=20,max_price_step_pct=10));db.commit()
        service.set_policy(db,user,'sku','wb',service.PolicyInput(**values));db.commit()
        value=service.preview(db,user,'sku','wb',target_price='110.00')
    holding=Event();config_entered=Event()
    def record():
        with Session(engine) as db:
            db.execute(text("SET LOCAL statement_timeout='8s'"))
            db.scalar(select(SKU.id).where(SKU.id=='sku').with_for_update())
            holding.set();assert config_entered.wait(3)
            row,_=service.record(db,user,'sku','wb',service.RecordInput(policy_version=1,preview_hash=value['preview_hash'],target_price='110.00'))
            db.commit();return row.id
    def configure():
        assert holding.wait(3)
        with Session(engine) as db:
            db.execute(text("SET LOCAL statement_timeout='8s'"));config_entered.set()
            service.set_policy(db,user,'sku','wb',service.PolicyInput(**{**values,'version':1,'ad_pct':'6'}))
            db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        recorded=pool.submit(record);configured=pool.submit(configure)
        identity=recorded.result(timeout=12);configured.result(timeout=12)
    with Session(engine) as db:
        row=db.get(price_economics_models.PriceRecommendationEvidence,identity)
        assert row.policy_version==1
        assert not service.present(db,user,row)['source_current']
