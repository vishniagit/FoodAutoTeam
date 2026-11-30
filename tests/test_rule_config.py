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


def test_legacy_value_preservation_readonly_and_no_shared_metadata(fixture):
    engine,client,_=fixture;sql=[]
    def watch(_c,_u,statement,_p,_ctx,_many):sql.append(statement)
    event.listen(engine,'before_cursor_execute',watch);result=client.get(PATH);event.remove(engine,'before_cursor_execute',watch)
    assert result.status_code==200 and result.headers['cache-control']=='no-store'
    assert result.json()['configuration']=={'id':'rule','kind':'stock_low','enabled':True,'threshold':321,'schedule_minutes':0,'config_version':1}
    assert result.json()['history_state']=='not_recorded' and result.json()['runtime']['next_run_at'] is None
    assert all(not s.startswith(('UPDATE','INSERT','DELETE')) for s in sql)
    assert 'config_version' in Rule.__table__.columns and Base.metadata.tables[Evidence.__tablename__] is Evidence.__table__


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


def test_first_save_observes_unknown_baseline_and_actual_configuration(fixture):
    engine,client,_=fixture;response=client.put(PATH,json=body());assert response.status_code==200,response.text
    value=response.json();assert value['configuration']['config_version']==2 and value['history_state']=='available'
    assert value['runtime']['next_run_at'] is not None
    with Session(engine) as db:
        rows=db.scalars(select(Evidence).order_by(Evidence.config_version)).all();assert [row.action for row in rows]==['observed_current','configured']
        assert rows[0].actor_hash is None and rows[0].configured_at is None and rows[0].snapshot['after']['threshold']==321
        assert rows[1].snapshot['before']['threshold']==321 and rows[1].snapshot['after']['threshold']==100
        assert all(service.valid(row) for row in rows)
    detail=client.get(PATH+'/evidence/'+value['evidence']['id']).json();assert detail['integrity']=='verified'
    assert 'actor_hash' not in detail and 'actor' not in str(detail['snapshot'])


def test_replay_exact_uuid_body_and_stale_version(fixture):
    _,client,_=fixture;payload=body();saved=client.put(PATH,json=payload).json();replay=client.put(PATH,json=payload).json()
    assert replay['unchanged'] and replay['evidence']['id']==saved['evidence']['id']
    assert client.put(PATH,json={**payload,'threshold':200}).status_code==409
    assert client.put(PATH,json=body()).status_code==409
    newer=client.put(PATH,json=body(2,enabled=False,schedule_minutes=0)).json();assert newer['runtime']['next_run_at'] is None
    old=client.put(PATH,json=payload).json();assert old['unchanged'] and old['configuration']['config_version']==3 and not old['evidence']['is_current_version']


@pytest.mark.parametrize('changes',[{'version':True},{'enabled':1},{'threshold':0},{'schedule_minutes':10081},{'idempotency_key':'not-uuid'},{'source_note':'   '},{'extra':'wrong'}])
def test_strict_validation_no_config_or_history_change(fixture,changes):
    engine,client,_=fixture;assert client.put(PATH,json=body(**changes)).status_code==422
    with Session(engine) as db:assert db.scalar(select(Evidence.id)) is None
    assert client.get(PATH).json()['configuration']['config_version']==1


def test_tenant_and_existing_automation_rights(fixture):
    _,client,actor=fixture
    assert client.get('/automation-config/rules/foreign').status_code==404
    actor['roles']=['viewer'];assert client.get(PATH).status_code==403 and client.put(PATH,json=body()).status_code==403


def test_runtime_bookkeeping_does_not_invalidate_config_cas(fixture):
    engine,client,_=fixture
    client.put(PATH,json=body());before=client.get(PATH).json()
    with engine.begin() as conn:conn.execute(text("UPDATE rules SET last_run_at='2030-01-01',next_run_at='2030-02-01',last_result=:result,updated_at='2030-02-01' WHERE id='rule'"),{'result':'{"created":2}'})
    after=client.get(PATH).json();assert after['config_hash']==before['config_hash'] and after['configuration']['config_version']==2 and after['history_state']=='available'
    assert after['runtime']['last_run_at'] is not None
    assert client.put(PATH,json=body(2)).status_code==200


def test_out_of_band_config_mutation_failclosed(fixture):
    engine,client,_=fixture;client.put(PATH,json=body())
    with engine.begin() as conn:conn.execute(text("UPDATE rules SET threshold=777 WHERE id='rule'"))
    assert client.get(PATH).json()['history_state']=='invalid_or_untracked'
    assert client.put(PATH,json=body(2)).status_code==409


def test_rollback_config_baseline_and_evidence_pair(fixture):
    engine,client,actor=fixture
    with Session(engine) as db:service.save(db,actor,'rule',body());db.rollback()
    assert client.get(PATH).json()['configuration']['config_version']==1
    with Session(engine) as db:assert db.scalar(select(Evidence.id)) is None


@pytest.mark.parametrize('action',['UPDATE','DELETE'])
def test_actual_template_sql_guards_and_populated_downgrade(fixture,action):
    engine,client,_=fixture;client.put(PATH,json=body())
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:conn.execute(update(Evidence).values(source_note='Changed') if action=='UPDATE' else delete(Evidence))
    module=template()
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as conn:module.op=Operations(MigrationContext.configure(conn));module.downgrade()


def test_history25_scope_and_no_snapshot_bulk(fixture):
    engine,client,actor=fixture
    for version in range(1,28):assert client.put(PATH,json=body(version)).status_code==200
    sql=[]
    def watch(_c,_u,statement,_p,_ctx,_many):sql.append(statement)
    event.listen(engine,'before_cursor_execute',watch);first=client.get(PATH+'/history-page').json();event.remove(engine,'before_cursor_execute',watch)
    second=client.get(PATH+'/history-page',params={'cursor':first['next_cursor']}).json()
    assert len(first['items'])==25 and len(second['items'])==3 and 'snapshot' not in first['items'][0]
    assert all('rule_config_evidence.snapshot,' not in statement for statement in sql)
    actor['id']='other';assert client.get(PATH+'/history-page',params={'cursor':first['next_cursor']}).status_code==422


def test_empty_template_downgrade_preserves_original_configuration(fixture):
    engine,_,_=fixture;module=template()
    with engine.begin() as conn:
        module.op=Operations(MigrationContext.configure(conn));module.downgrade()
        row=conn.execute(text("SELECT enabled,threshold,schedule_minutes FROM rules WHERE id='rule'")).first()
        assert tuple(row)==(1,321,0)
        assert 'config_version' not in [item[1] for item in conn.execute(text('PRAGMA table_info(rules)'))]


def test_raw_evidence_cannot_insert_oversized_snapshot_or_note(fixture):
    engine,client,_=fixture;client.put(PATH,json=body())
    with Session(engine) as db:
        original=db.scalar(select(Evidence).where(Evidence.config_version==2))
        values={column.name:getattr(original,column.name) for column in Evidence.__table__.columns}
    for changes in ({'source_note':'x'*2001},{'snapshot':{'unexpected':'x'*17000}}):
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:
                conn.execute(Evidence.__table__.insert().values(**{**values,'id':str(uuid4()),'config_version':3,'idempotency_key':str(uuid4()),**changes}))


def test_configured_version_without_evidence_cannot_be_silently_adopted(fixture):
    engine,client,_=fixture
    with engine.begin() as conn:conn.execute(text("UPDATE rules SET config_version=2 WHERE id='rule'"))
    assert client.get(PATH).json()['history_state']=='invalid_or_untracked'
    assert client.put(PATH,json=body(2)).status_code==409
    with Session(engine) as db:assert db.scalar(select(Evidence.id)) is None


def test_postgres_native_config_cas_and_runtime_update_coherence():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL not configured')
    schema='rule_config_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        prepare(engine);actor={'id':'actor','tenant_id':'one','roles':['head'],'demo':True};barrier=Barrier(2)
        def save(_):
            with application(engine,actor) as client:barrier.wait(timeout=10);return client.put(PATH,json=body()).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(save,range(2)))==[200,409]
        with engine.begin() as conn:conn.execute(text("UPDATE rules SET last_run_at=now(),next_run_at=now() WHERE id='rule'"))
        with application(engine,actor) as client:
            assert client.get(PATH).json()['configuration']['config_version']==2
            assert client.put(PATH,json=body(2)).status_code==200
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(delete(Evidence))
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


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
