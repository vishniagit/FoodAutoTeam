import re
from copy import deepcopy
from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import uuid4
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,delete,event,select,text,update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Audit,Base,SKU,Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.workspace_models import BrandPreset,DesignAsset,DesignProject
from apps.api.design_revision_models import DesignRevisionBase,DesignProjectRevision as Revision
from apps.api.domains import design_revisions
from apps.api.services import design_revisions as service

USER={'id':'designer','tenant_id':'one','roles':['head'],'demo':True}


@pytest.fixture
def fixture():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[SKU.__table__,BrandPreset.__table__,DesignAsset.__table__,DesignProject.__table__])
    DesignRevisionBase.metadata.create_all(engine,tables=[Revision.__table__])
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='one',code='CODE',name='Product',category='food',stock=1,price=Decimal('999'),cost=Decimal('777')))
        db.add(BrandPreset(id='preset',tenant_id='one',name='Current unrelated name',background='#FFFFFF',accent='#112233',text_color='#000000',font='Arial',version=99))
        for identity,kind in [('source','source'),('render','render')]:
            db.add(DesignAsset(id=identity,tenant_id='one',sku_id='sku',name='Asset',kind=kind,rights='Registered rights',data=b'PRIVATE_PNG',width=100,height=100,sha256='a'*64,creator='PRIVATE_CREATOR'))
        db.add(DesignProject(id='project',tenant_id='one',sku_id='sku',preset_id='preset',source_asset_id='source',result_asset_id='render',title='Product design',brief='Manual brief',settings={'composition':{'headline':'Headline','caption':'Caption','layout':'square'},'preset':{'id':'preset','name':'Frozen name','background':'#FFFFFF','accent':'#112233','text_color':'#000000','font':'Arial','version':1}},status='draft'))
        db.commit()
    actor=deepcopy(USER);app=FastAPI();app.state.engine=engine;app.include_router(design_revisions.router);app.dependency_overrides[security.actor]=lambda:actor
    with TestClient(app) as client:yield engine,client,actor
    engine.dispose()


def capture(engine,action='created'):
    with Session(engine) as db:
        row=db.get(DesignProject,'project');rev=service.capture_transition(db,row,USER,action);identity=rev.id;db.commit();return identity


def test_frozen_preset_safe_projection_and_readonly_images(fixture):
    engine,client,_=fixture;identity=capture(engine);sql=[]
    def watch(_c,_u,statement,_p,_ctx,_many):sql.append(statement)
    event.listen(engine,'before_cursor_execute',watch)
    result=client.get('/design-revisions/projects/project/'+identity)
    event.remove(engine,'before_cursor_execute',watch)
    assert result.status_code==200
    body=result.json();assert body['integrity']['state']=='verified'
    assert body['snapshot']['preset']['name']=='Frozen name' and body['snapshot']['preset']['version']==1
    assert body['images']['source']['state']=='metadata_matches'
    assert body['images']['source']['image_url']=='/api/design/assets/source/image'
    # The cost must not leak; random hex identifiers may contain the digits.
    assert 'PRIVATE_' not in result.text and not re.search(r'(?<![0-9a-f])777(?![0-9a-f])',result.text)
    assert all('design_assets.data' not in s and 'skus.cost' not in s and not s.startswith(('INSERT','UPDATE','DELETE')) for s in sql)


def test_legacy_baseline_unknown_sources_then_workflow_chain(fixture):
    engine,client,_=fixture
    with Session(engine) as db:
        row=db.get(DesignProject,'project');row.version=7;row.settings={};row.source_asset_id='missing';row.result_asset_id='missing';row.preset_id='missing';db.flush()
        baseline=service.capture_observed_current(db,row);assert baseline.actor is None and baseline.event_at is None
        assert baseline.source_state=='insufficient_sources' and baseline.snapshot['preset'] is None
        row.version=8;row.status='review';submitted=service.capture_transition(db,row,USER,'submitted');assert submitted.previous_hash==baseline.chain_hash
        row.version=9;row.status='approved';row.approved_by=USER['id'];approved=service.capture_transition(db,row,USER,'approved');identity=approved.id;db.commit()
    result=client.get('/design-revisions/projects/project/'+identity).json()
    assert result['integrity']['state']=='verified' and result['snapshot']['workflow']['approval_binding_state']=='not_recorded'
    assert result['source_state']=='insufficient_sources'


def test_atomic_rollback_no_history_or_project_change(fixture):
    engine,_,_=fixture
    with Session(engine) as db:
        row=db.get(DesignProject,'project');service.capture_transition(db,row,USER,'created');row.title='Changed';db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(Revision.id)) is None and db.get(DesignProject,'project').title=='Product design'


def test_same_version_replay_and_conflict(fixture):
    engine,_,_=fixture;identity=capture(engine)
    with Session(engine) as db:
        row=db.get(DesignProject,'project');assert service.capture_transition(db,row,USER,'created').id==identity
        row.title='Other title'
        with pytest.raises(HTTPException) as error:service.capture_transition(db,row,USER,'created')
        assert error.value.status_code==409


@pytest.mark.parametrize('operation',['orm_update','orm_delete','sql_update','sql_delete'])
def test_append_only_guards(fixture,operation):
    engine,_,_=fixture;identity=capture(engine)
    with Session(engine) as db:
        with pytest.raises((ValueError,DBAPIError)):
            if operation=='orm_update':db.get(Revision,identity).action='edited';db.flush()
            elif operation=='orm_delete':db.delete(db.get(Revision,identity));db.flush()
            elif operation=='sql_update':db.execute(update(Revision).values(action='edited'))
            else:db.execute(delete(Revision))
        db.rollback()


def test_tenant_and_read_rights_no_implicit_capture(fixture):
    engine,client,actor=fixture
    assert client.get('/design-revisions/projects/project/page').json()['history_state']=='no_captured_history'
    with Session(engine) as db:assert db.scalar(select(Revision.id)) is None
    identity=capture(engine);actor['tenant_id']='other'
    assert client.get('/design-revisions/projects/project/'+identity).status_code==404
    actor['tenant_id']='one';actor['roles']=[]
    assert client.get('/design-revisions/projects/project/page').status_code==403


def test_missing_sources_rejected_new_creation_but_observed_allowed(fixture):
    engine,_,_=fixture
    with Session(engine) as db:
        row=db.get(DesignProject,'project');row.settings={}
        with pytest.raises(HTTPException) as error:service.capture_transition(db,row,USER,'created')
        assert error.value.status_code==422
        assert service.capture_observed_current(db,row).source_state=='insufficient_sources'


def test_rejected_reason_and_version_gap(fixture):
    engine,_,_=fixture;capture(engine)
    with Session(engine) as db:
        row=db.get(DesignProject,'project');row.version=3;row.status='review'
        with pytest.raises(HTTPException) as error:service.capture_transition(db,row,USER,'submitted')
        assert error.value.status_code==409


def test_large_snapshot_rejected_before_insert(fixture):
    engine,_,_=fixture
    with pytest.raises(HTTPException):service.bounded({'extra':'x'*65536})
    with Session(engine) as db:
        row=db.get(DesignProject,'project');revision=service.capture_transition(db,row,USER,'created');db.rollback()
        values={column.name:getattr(revision,column.name) for column in Revision.__table__.columns}
        values['snapshot']={'extra':'x'*65536}
        with pytest.raises(DBAPIError):db.execute(Revision.__table__.insert().values(**values))


def test_asset_metadata_change_never_claims_image_integrity(fixture,monkeypatch):
    engine,client,_=fixture;identity=capture(engine)
    original=service.asset
    def mismatched(db,tenant,identity,sku):
        value=original(db,tenant,identity,sku)
        return {**value,'sha256':'b'*64} if value and identity=='source' else value
    monkeypatch.setattr(service,'asset',mismatched)
    body=client.get('/design-revisions/projects/project/'+identity).json()
    assert body['integrity']['state']=='verified' and body['images']['source']['state']=='mismatch' and body['images']['source']['image_url'] is None


def test_cursor_scope_and_bounded_metadata_no_snapshot(fixture):
    engine,client,actor=fixture
    with Session(engine) as db:
        row=db.get(DesignProject,'project');service.capture_transition(db,row,USER,'created')
        for number in range(2,31):row.version=number;row.title=f'Design {number}';service.capture_transition(db,row,USER,'edited')
        db.commit()
    first=client.get('/design-revisions/projects/project/page').json();second=client.get('/design-revisions/projects/project/page',params={'cursor':first['next_cursor']}).json()
    assert len(first['items'])==25 and len(second['items'])==5 and 'snapshot' not in first['items'][0]
    actor['id']='different';assert client.get('/design-revisions/projects/project/page',params={'cursor':first['next_cursor']}).status_code==422


@pytest.mark.parametrize('field,value',[('extra','PRIVATE_BYTES'),('composition',{'headline':[],'caption':'','layout':'square'})])
def test_hash_match_does_not_make_invalid_snapshot_safe(fixture,field,value):
    engine,_,_=fixture;identity=capture(engine)
    with Session(engine) as db:
        row=db.get(Revision,identity);copy=deepcopy(row.snapshot);copy[field]=value;row.snapshot=copy
        row.snapshot_hash=service.hashlib.sha256(service.bounded(copy)).hexdigest();row.chain_hash=service.chain_hash(row)
        assert service.integrity(db,row)=='invalid'
        db.rollback()


def test_foreign_sources_frozen_as_unknown_without_foreign_labels(fixture):
    engine,client,_=fixture
    with engine.begin() as conn:
        conn.execute(DesignAsset.__table__.insert().values(id='foreign-source',tenant_id='foreign',sku_id='sku',name='PRIVATE_FOREIGN_NAME',kind='source',rights='Foreign rights',data=b'PNG',width=100,height=100,sha256='a'*64,creator='fixture'))
        conn.execute(update(DesignProject).values(source_asset_id='foreign-source'))
        conn.execute(update(BrandPreset).values(tenant_id='foreign',name='PRIVATE_FOREIGN_PRESET'))
    with Session(engine) as db:
        revision=service.capture_observed_current(db,db.get(DesignProject,'project'));identity=revision.id;db.commit()
    result=client.get('/design-revisions/projects/project/'+identity)
    assert result.status_code==200 and result.json()['snapshot']['source_asset'] is None and result.json()['snapshot']['preset'] is None
    assert 'PRIVATE_FOREIGN' not in result.text


def test_integrity_detects_missing_and_corrupt_predecessor(fixture):
    engine,_,_=fixture;capture(engine)
    with Session(engine) as db:
        row=db.get(DesignProject,'project');row.version=2;revision=service.capture_transition(db,row,USER,'edited')
        assert service.integrity(db,revision)=='verified'
        copy=SimpleNamespace(**{column.name:getattr(revision,column.name) for column in Revision.__table__.columns})
        copy.project_version=100;copy.snapshot=deepcopy(copy.snapshot);copy.snapshot['project']['version']=100
        copy.snapshot_hash=service.hashlib.sha256(service.bounded(copy.snapshot)).hexdigest();copy.chain_hash=service.chain_hash(copy)
        assert service.integrity(db,copy)=='invalid'
        copy.project_id='unobserved';copy.snapshot['project']['id']='unobserved';copy.snapshot_hash=service.hashlib.sha256(service.bounded(copy.snapshot)).hexdigest();copy.chain_hash=service.chain_hash(copy)
        assert service.integrity(db,copy)=='predecessor_missing'
        db.rollback()


def test_capture_requires_current_tenant_write_and_approval_role(fixture):
    engine,_,_=fixture
    with Session(engine) as db:
        row=db.get(DesignProject,'project')
        for user,status in [({**USER,'tenant_id':'foreign'},404),({**USER,'roles':['viewer']},403)]:
            with pytest.raises(HTTPException) as error:service.capture_transition(db,row,user,'created')
            assert error.value.status_code==status
        service.capture_transition(db,row,USER,'created');row.version=2;row.status='review';service.capture_transition(db,row,USER,'submitted')
        row.version=3;row.status='approved';row.approved_by='designer'
        with pytest.raises(HTTPException) as error:service.capture_transition(db,row,{**USER,'roles':['designer']},'approved')
        assert error.value.status_code==403


def test_approval_execution_minimal_link_validates_object_version_tenant(fixture):
    from apps.api.approval_policy_models import ApprovalExecution
    engine,client,_=fixture;Base.metadata.create_all(engine,tables=[ApprovalExecution.__table__]);capture(engine)
    with Session(engine) as db:
        row=db.get(DesignProject,'project');row.version=2;row.status='review';service.capture_transition(db,row,USER,'submitted')
        db.add(ApprovalExecution(id='proof',tenant_id='one',approval_id='approval',object_type='design_project',object_id='project',object_version=2,action='approve',actor='designer',policy_snapshot={'private':'PRIVATE_POLICY'},object_snapshot={'private':'PRIVATE_OBJECT'}));db.flush()
        row.version=3;row.status='approved';row.approved_by='designer'
        proof=db.get(ApprovalExecution,'proof');revision=service.capture_transition(db,row,USER,'approved',approval_execution=proof);identity=revision.id;db.commit()
    result=client.get('/design-revisions/projects/project/'+identity)
    assert result.json()['snapshot']['workflow']['approval_execution']=={'id':'proof','approval_id':'approval','object_version':2,'action':'approve'}
    assert 'PRIVATE_' not in result.text
    with Session(engine) as db:
        row=db.get(DesignProject,'project');row.version=4
        with pytest.raises(HTTPException) as error:service.snapshot(db,row,'approved',approval_execution=SimpleNamespace(id='proof'))
        assert error.value.status_code==409


def test_postgres_native_revision_chain_and_sql_guard():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='design_revision_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        Base.metadata.create_all(engine,tables=[SKU.__table__,BrandPreset.__table__,DesignAsset.__table__,DesignProject.__table__]);DesignRevisionBase.metadata.create_all(engine,tables=[Revision.__table__])
        with Session(engine) as db:
            db.add(DesignProject(id='legacy',tenant_id='one',sku_id='missing',preset_id='missing',source_asset_id='missing',result_asset_id='missing',title='Legacy design',brief='',settings={},status='draft',version=7));db.flush()
            row=db.get(DesignProject,'legacy');baseline=service.capture_observed_current(db,row)
            row.version=8;row.status='review';revision=service.capture_transition(db,row,USER,'submitted');assert service.integrity(db,revision)=='verified'
            assert revision.previous_hash==baseline.chain_hash;db.commit()
        for statement in [update(Revision).values(action='edited'),delete(Revision)]:
            with pytest.raises(DBAPIError):
                with engine.begin() as conn:conn.execute(statement)
        with Session(engine) as db:
            row=db.scalar(select(Revision).where(Revision.project_version==8));assert service.integrity(db,row)=='verified'
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_postgres_concurrent_legacy_submit_has_one_transition():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from apps.api.domains import design
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='design_concurrent_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        models = (SKU, BrandPreset, DesignAsset, DesignProject, Revision, Task, Audit, BusinessCalendar, TaskTransitionFact)
        Base.metadata.create_all(engine, tables=[model.__table__ for model in models])
        with Session(engine) as db:
            db.add(DesignProject(id='legacy',tenant_id='one',sku_id='missing',preset_id='missing',source_asset_id='missing',result_asset_id='missing',title='Legacy design',brief='',settings={},status='draft',version=7));db.commit()
        app=FastAPI();app.state.engine=engine;app.include_router(design.router);app.dependency_overrides[security.actor]=lambda:USER
        barrier=Barrier(2)
        def submit():
            with TestClient(app) as client:
                barrier.wait(timeout=10);return client.patch('/design/projects/legacy',json={'version':7,'action':'submit'}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(lambda _:submit(),range(2)))
        assert sorted(statuses)==[200,422]
        with Session(engine) as db:
            rows=db.scalars(select(Revision).order_by(Revision.project_version)).all()
            assert [row.project_version for row in rows]==[7,8]
            assert all(service.integrity(db,row)=='verified' for row in rows)
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def migration_template():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec,spec_from_loader
    from pathlib import Path
    loader=SourceFileLoader('design_revision_migration_template',str(Path(__file__).resolve().parents[1]/'docs/migration-templates/design-revisions-v44.py.template'))
    module=module_from_spec(spec_from_loader(loader.name,loader));loader.exec_module(module);return module


def test_unmounted_template_empty_roundtrip_and_asset_guards():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine,tables=[DesignAsset.__table__])
    template=migration_template()
    with engine.begin() as conn:
        conn.execute(text('DROP TRIGGER design_asset_no_update'));conn.execute(text('DROP TRIGGER design_asset_no_delete'))
        template.op=Operations(MigrationContext.configure(conn));template.upgrade()
        conn.execute(DesignAsset.__table__.insert().values(id='asset',tenant_id='one',sku_id='sku',name='Image',kind='source',rights='Rights',data=b'PNG',width=100,height=100,sha256='a'*64,creator='actor'))
        with pytest.raises(DBAPIError):conn.execute(update(DesignAsset).values(name='Modified'))
        with pytest.raises(DBAPIError):conn.execute(delete(DesignAsset))
        template.downgrade()
        # Empty rollback drops only its guards, not existing asset records.
        conn.execute(update(DesignAsset).values(name='Allowed after downgrade'))
    engine.dispose()


def test_unmounted_template_populated_downgrade_fails_before_any_ddl(fixture):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    engine,_,_=fixture;capture(engine);template=migration_template()
    with engine.begin() as conn:
        template.op=Operations(MigrationContext.configure(conn))
        with pytest.raises(RuntimeError,match='populated'):template.downgrade()
        assert conn.scalar(select(Revision.id)) is not None
        with pytest.raises(DBAPIError):conn.execute(delete(Revision))
