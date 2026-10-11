from copy import deepcopy
import os
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,delete,event,select,text,update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base
from apps.api.process_map_models import ProcessMap,ProcessMapVersion
from apps.api.raci_models import RACIBase,ProcessRACIRevision as Revision
from apps.api.domains import process_raci

ROOT='/process-raci/map/versions/1'


def seed(engine):
    with Session(engine) as db:
        for tenant,suffix in [('one',''),('other','-foreign')]:
            db.add(ProcessMap(id='map'+suffix,tenant_id=tenant,title='Manual map',version=1,current_version=1,creator='head',idempotency_key='mapkey',fingerprint='a'*64))
            nodes=[{'id':f'node{i}','name':f'Explicit step {i}','kind':'manualTask','process_id':'process','scope_id':'process'} for i in range(2)]
            db.add(ProcessMapVersion(id='version'+suffix,tenant_id=tenant,map_id='map'+suffix,number=1,source_xml='PRIVATE_XML',source_sha256='a'*64,source_note='PRIVATE_SOURCE_NOTE',normalized={'nodes':nodes,'private':'PRIVATE_RAW'},lane_roles={'lane':'buyer'},mappings=[],fingerprint='b'*64,idempotency_key='versionkey',created_by='head'))
        db.commit()


def application(engine,actor):
    app=FastAPI();app.state.engine=engine;app.include_router(process_raci.router);app.dependency_overrides[security.actor]=lambda:actor
    return TestClient(app)


@pytest.fixture
def fixture():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[ProcessMap.__table__,ProcessMapVersion.__table__]);RACIBase.metadata.create_all(engine,tables=[Revision.__table__]);seed(engine)
    actor={'id':'head','tenant_id':'one','roles':['head'],'demo':True}
    with application(engine,actor) as client:yield engine,client,actor
    engine.dispose()


def body(client,key='explicit-key',entries=None):
    source=client.get(ROOT+'/source').json()
    return {'revision':source['raci_revision'],'map_head_version':source['map_head_version'],'source_hash':source['source_hash'],
        'effective_on':'2026-10-06','source_note':'Manual discussion record','idempotency_key':key,
        'assignments':entries if entries is not None else [{'node_id':f'node{i}','R':['buyer'],'A':'head','C':['finance'],'I':['designer']} for i in range(2)]}


def test_readonly_no_inferred_lane_assignment_or_source_private_body(fixture):
    engine,client,_=fixture;result=client.get(ROOT+'/source')
    assert result.status_code==200 and result.headers['cache-control']=='no-store'
    assert all(entry['roles']['R']==[] and entry['roles']['A'] is None for entry in result.json()['unassigned_matrix'])
    assert 'PRIVATE_' not in result.text and result.json()['company_accepted'] is False
    with Session(engine) as db:assert db.scalar(select(Revision.id)) is None


def test_full_explicit_capture_missing_fields_and_frozen_source(fixture):
    engine,client,_=fixture;created=client.post(ROOT+'/revisions',json=body(client));assert created.status_code==201,created.text
    identity=created.json()['id'];result=client.get(ROOT+'/revisions/'+identity).json()
    assert result['integrity']=='verified' and result['state']=='complete' and result['snapshot']['routing_changed'] is False
    incomplete=client.post(ROOT+'/revisions',json=body(client,'incomplete',[])).json()
    assert incomplete['state']=='incomplete'
    historic=client.get(ROOT+'/revisions/'+identity).json();assert historic['assignment_state']=='historical' and historic['snapshot']==result['snapshot']
    with Session(engine) as db:assert db.get(ProcessMap,'map').version==1


@pytest.mark.parametrize('changes',[{'revision':True},{'map_head_version':False},{'effective_on':'1999-12-31'},
    {'assignments':[{'node_id':'node0','A':['head','admin']}]},{'assignments':[{'node_id':'node0','R':['unknown']}]},
    {'assignments':[{'node_id':'node0','R':['buyer','buyer']}]},{'assignments':[{'node_id':'unknown','R':['buyer']}]},
    {'assignments':[{'node_id':'node0'},{'node_id':'node0'}]},{'extra':'not allowed'}])
def test_invalid_contract_fails_without_write(fixture,changes):
    engine,client,_=fixture;response=client.post(ROOT+'/revisions',json={**body(client),**changes});assert response.status_code==422,response.text
    with Session(engine) as db:assert db.scalar(select(Revision.id)) is None


def test_tenant_role_and_current_cas_with_idempotent_replay(fixture):
    _,client,actor=fixture;payload=body(client)
    first=client.post(ROOT+'/revisions',json=payload);assert first.status_code==201
    replay=client.post(ROOT+'/revisions',json=payload);assert replay.json()['id']==first.json()['id'] and replay.json()['unchanged'] is True
    assert client.post(ROOT+'/revisions',json={**payload,'source_note':'Other discussion'}).status_code==409
    assert client.post(ROOT+'/revisions',json={**payload,'idempotency_key':'anotherkey'}).status_code==409
    actor['roles']=['buyer'];assert client.get(ROOT+'/source').status_code==200 and client.post(ROOT+'/revisions',json=payload).status_code==403
    actor['roles']=['head'];actor['tenant_id']='other';assert client.get(ROOT+'/source').status_code==404
    actor['tenant_id']='one';actor['roles']=[];assert client.get(ROOT+'/source').status_code==403


def test_new_map_version_marks_old_assignments_stale_and_replay_historical(fixture):
    engine,client,_=fixture;payload=body(client);first=client.post(ROOT+'/revisions',json=payload).json()
    with Session(engine) as db:
        parent=db.get(ProcessMap,'map');parent.version=2;parent.current_version=2;db.commit()
    result=client.get(ROOT+'/revisions/'+first['id']).json();assert result['current_sources'] is False and result['snapshot']['source']['map_number']==1
    assert client.post(ROOT+'/revisions',json=body(client,'newkey')).status_code==409
    replay=client.post(ROOT+'/revisions',json=payload).json();assert replay['unchanged'] and replay['current_sources'] is False


@pytest.mark.parametrize('fault',['nodes','bytes','duplicate','bad_sha'])
def test_source_bounds_failclosed_and_digest_detects_source_change(fixture,fault):
    engine,client,_=fixture
    with Session(engine) as db:
        row=db.get(ProcessMapVersion,'version');value=deepcopy(row.normalized)
        if fault=='nodes':value['nodes']=[{**value['nodes'][0],'id':str(i)} for i in range(501)]
        elif fault=='bytes':value['extra']='x'*2097152
        elif fault=='duplicate':value['nodes'].append(value['nodes'][0])
        if fault=='bad_sha':db.execute(update(ProcessMapVersion).values(source_sha256='invalid'))
        else:db.execute(update(ProcessMapVersion).where(ProcessMapVersion.id=='version').values(normalized=value))
        db.commit()
    assert client.get(ROOT+'/source').status_code==422


def test_changed_source_hash_blocks_frozen_body(fixture):
    engine,client,_=fixture;payload=body(client)
    with Session(engine) as db:
        row=db.get(ProcessMapVersion,'version');value=deepcopy(row.normalized);value['nodes'][0]['name']='Changed legacy source'
        db.execute(update(ProcessMapVersion).where(ProcessMapVersion.id=='version').values(normalized=value));db.commit()
    assert client.post(ROOT+'/revisions',json=payload).status_code==409


@pytest.mark.parametrize('operation',['orm_update','orm_delete','sql_update','sql_delete'])
def test_append_only_evidence(fixture,operation):
    engine,client,_=fixture;identity=client.post(ROOT+'/revisions',json=body(client)).json()['id']
    with Session(engine) as db:
        with pytest.raises((ValueError,DatabaseError)):
            if operation=='orm_update':db.get(Revision,identity).source_note='Other';db.flush()
            elif operation=='orm_delete':db.delete(db.get(Revision,identity));db.flush()
            elif operation=='sql_update':db.execute(update(Revision).values(revision=2))
            else:db.execute(delete(Revision))
        db.rollback()


def test_history_page25_no_snapshot_query_and_cursor_scope(fixture):
    engine,client,actor=fixture
    for index in range(27):assert client.post(ROOT+'/revisions',json=body(client,f'key{index}')).status_code==201
    sql=[]
    def watch(_c,_u,statement,_p,_ctx,_many):sql.append(statement)
    event.listen(engine,'before_cursor_execute',watch)
    first=client.get(ROOT+'/revisions/page').json();event.remove(engine,'before_cursor_execute',watch)
    second=client.get(ROOT+'/revisions/page',params={'cursor':first['next_cursor']}).json()
    assert len(first['items'])==25 and len(second['items'])==2 and first['cursor_signed'] is False
    assert all('process_raci_revisions.snapshot,' not in statement for statement in sql)
    assert 'snapshot' not in first['items'][0]
    actor['id']='replacement';assert client.get(ROOT+'/revisions/page',params={'cursor':first['next_cursor']}).status_code==422


def test_standalone_metadata_not_shared_runtime():
    assert Base.metadata.tables[Revision.__tablename__] is Revision.__table__
    assert RACIBase is Base


def test_gateways_events_visible_but_not_required_for_task_completeness(fixture):
    engine,client,_=fixture
    with Session(engine) as db:
        value=deepcopy(db.get(ProcessMapVersion,'version').normalized)
        value['nodes'].append({'id':'gateway','name':'Branch label','kind':'exclusiveGateway','process_id':'process','scope_id':'process'})
        db.execute(update(ProcessMapVersion).where(ProcessMapVersion.id=='version').values(normalized=value));db.commit()
    source=client.get(ROOT+'/source').json();assert source['nodes'][0]['requires_assignment'] is False
    result=client.post(ROOT+'/revisions',json=body(client)).json();assert result['state']=='complete'
    detail=client.get(ROOT+'/revisions/'+result['id']).json()
    assert detail['integrity']=='verified'
    gateway=next(item for item in detail['snapshot']['entries'] if item['node']['id']=='gateway')
    assert gateway['roles']=={'R':[],'A':None,'C':[],'I':[]} and gateway['missing']==[]


def test_caller_rollback_removes_flush_without_changing_parent(fixture):
    from apps.api.services import process_raci as service
    engine,client,actor=fixture;payload=body(client)
    with Session(engine) as db:
        service.record(db,actor,'map',1,payload);db.rollback()
    with Session(engine) as db:assert db.scalar(select(Revision.id)) is None and db.get(ProcessMap,'map').version==1


def test_exact_invalid_extra_fields_never_return_private_snapshot(fixture):
    from apps.api.services import process_raci as service
    engine,client,_=fixture;identity=client.post(ROOT+'/revisions',json=body(client)).json()['id']
    with Session(engine) as db:
        original=db.get(Revision,identity);values={column.name:getattr(original,column.name) for column in Revision.__table__.columns}
        values.update(id='invalid-copy',revision=2,idempotency_key='corrupt-copy')
        values['snapshot']=deepcopy(values['snapshot']);values['snapshot']['entries'][0]['node']['private_cost']='PRIVATE_SECRET_VALUE'
        values['snapshot_hash']=service.digest(values['snapshot']);db.execute(Revision.__table__.insert().values(**values));db.commit()
    response=client.get(ROOT+'/revisions/invalid-copy')
    assert response.status_code==200 and response.json()['integrity']=='invalid' and response.json()['snapshot'] is None and 'PRIVATE_' not in response.text
    source=client.get(ROOT+'/source').json();assert source['saved_assignment_source_state']=='invalid_or_capped' and source['latest_revision_id'] is None


def test_postgres_native_raci_concurrent_cas():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL not configured')
    schema='raci_prep_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        from alembic import command
        from alembic.config import Config
        config=Config('alembic.ini')
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.upgrade(config,'c947ab6e2810')
        seed(engine)
        actor={'id':'head','tenant_id':'one','roles':['head'],'demo':True}
        with application(engine,actor) as client:payload=body(client)
        barrier=Barrier(2)
        def save(index):
            with application(engine,actor) as client:
                barrier.wait(timeout=10);return client.post(ROOT+'/revisions',json={**payload,'idempotency_key':f'key{index}'}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(save,range(2)))==[201,409]
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(delete(Revision))
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


@pytest.mark.parametrize('fault',['wrong_hash','oversized'])
def test_invalid_latest_assignment_blocks_valid_cas_and_preserves_all_rows(fixture,fault):
    engine,client,_=fixture;identity=client.post(ROOT+'/revisions',json=body(client)).json()['id']
    with Session(engine) as db:
        old=db.get(Revision,identity);values={column.name:getattr(old,column.name) for column in Revision.__table__.columns}
        values.update(id='invalid-latest',revision=2,idempotency_key='corrupt-copy',snapshot_hash='f'*64)
        if fault=='oversized':
            # Fixture inserted before source cap guard; mutation guards stay.
            db.execute(text('DROP TRIGGER process_raci_source_limit'));values['snapshot']={'oversize':'x'*2097152}
        db.execute(Revision.__table__.insert().values(**values));db.commit()
    source=client.get(ROOT+'/source').json();assert source['saved_assignment_source_state']=='invalid_or_capped'
    payload=body(client,'explicit-valid-new-key');assert payload['revision']==2
    response=client.post(ROOT+'/revisions',json=payload);assert response.status_code==409,response.text
    with Session(engine) as db:
        assert len(db.scalars(select(Revision.id)).all())==2 and db.get(ProcessMap,'map').version==1
