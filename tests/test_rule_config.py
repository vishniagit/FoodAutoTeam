from tests.historical_operating_schema import post_v60_object
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec,spec_from_file_location
import os
from pathlib import Path
from threading import Barrier,Event,current_thread
from uuid import uuid4
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,delete,event,select,text,update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,Rule
from apps.api.rule_config_models import RuleConfigEvidence as Evidence
from apps.api.services import rule_config as service
from apps.api.domains import rule_config
from apps.api.services.automation import scheduler_tick
from apps.api.models import now
from datetime import timedelta

PATH='/automation-config/rules/rule'


def template():
    spec=spec_from_file_location('rule_config_migration',Path(__file__).resolve().parents[1]/'apps/api/migrations/versions/c949da8f4030_rule_configuration_history.py')
    module=module_from_spec(spec);spec.loader.exec_module(module);return module


def prepare(engine):
    from alembic import command
    from alembic.config import Config
    config=Config('alembic.ini')
    with engine.begin() as conn:
        config.attributes['connection']=conn;command.upgrade(config,'c948cb7e3920')
        for identity,tenant,enabled,threshold,schedule in [('rule','one',True,321,0),('foreign','two',False,999,60)]:
            conn.execute(text("INSERT INTO rules (id,tenant_id,kind,enabled,threshold,schedule_minutes,created_at,updated_at) VALUES (:id,:tenant,'stock_low',:enabled,:threshold,:schedule,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),{'id':identity,'tenant':tenant,'enabled':enabled,'threshold':threshold,'schedule':schedule})
        command.upgrade(config,'c949da8f4030')


def application(engine,actor):
    app=FastAPI();app.state.engine=engine;app.include_router(rule_config.router);app.dependency_overrides[security.actor]=lambda:actor
    return TestClient(app)


@pytest.fixture
def fixture():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);prepare(engine)
    actor={'id':'actor','tenant_id':'one','roles':['head'],'demo':True}
    with application(engine,actor) as client:yield engine,client,actor
    engine.dispose()


def body(version=1,**values):
    return {'version':version,'enabled':True,'threshold':100,'schedule_minutes':15,'source_note':'Manual internal policy','idempotency_key':str(uuid4()),**values}


def test_actual_migration_matches_registered_metadata(fixture):
    from alembic.autogenerate import compare_metadata
    engine,_,_=fixture
    def historical(obj,name,kind,*_):
        if post_v60_object(obj,name,kind):return False
        future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
        if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
        table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
        return table_name not in {'core_field_provenance','core_field_history'}
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical}),Base.metadata)==[]


def test_empty_template_downgrade_preserves_original_configuration(fixture):
    engine,_,_=fixture;module=template()
    with engine.begin() as conn:
        module.op=Operations(MigrationContext.configure(conn));module.downgrade()
        row=conn.execute(text("SELECT enabled,threshold,schedule_minutes FROM rules WHERE id='rule'")).first()
        assert tuple(row)==(1,321,0)
        assert 'config_version' not in [item[1] for item in conn.execute(text('PRAGMA table_info(rules)'))]


@pytest.mark.parametrize('enabled',[True,False])
def test_native_scheduler_waits_for_current_config_before_interval_claim(enabled):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL not configured')
    schema='rule_scheduler_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    waiting=Event()
    def watch(_conn,_cursor,statement,_params,_context,_many):
        if current_thread().name.startswith('rule-scheduler') and 'FROM rules' in statement and 'FOR UPDATE' in statement:waiting.set()
    try:
        from apps.api.database import migrate
        prepare(engine)
        migrate(engine)
        instant=now()+timedelta(seconds=1)
        with engine.begin() as conn:conn.execute(update(Rule).where(Rule.id=='rule').values(schedule_minutes=15,next_run_at=instant-timedelta(minutes=1)))
        event.listen(engine,'before_cursor_execute',watch)
        with Session(engine) as editor:
            editor.scalar(select(Rule).where(Rule.id=='rule').with_for_update())
            with ThreadPoolExecutor(max_workers=1,thread_name_prefix='rule-scheduler') as pool:
                future=pool.submit(scheduler_tick,engine,instant)
                try:
                    assert waiting.wait(timeout=10),'Scheduler did not reach Rule lock'
                    service.save(editor,{'id':'editor','tenant_id':'one','roles':['head']},'rule',body(enabled=enabled,schedule_minutes=60))
                    editor.commit()
                except BaseException:
                    editor.rollback();raise
                result=future.result(timeout=15)
        with Session(engine) as db:
            rule=db.get(Rule,'rule')
            assert rule.config_version==2 and rule.schedule_minutes==60
            if enabled:
                assert result['runs']==1 and rule.next_run_at==instant+timedelta(minutes=60)
            else:
                assert result['runs']==0 and rule.next_run_at is None and rule.last_run_at is None
            assert db.scalar(select(Evidence.id).where(Evidence.config_version==3)) is None
    finally:
        event.remove(engine,'before_cursor_execute',watch)
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
