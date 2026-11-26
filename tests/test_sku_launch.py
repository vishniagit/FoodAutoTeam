"""Isolated preparation tests; no application registration or real database writes."""
from decimal import Decimal
from uuid import uuid4
from types import SimpleNamespace
from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine,event as sql_event,func,select,text,update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.models import TaskDependency
from apps.api.models import SKU,Audit,Task,now
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.workspace_models import Idea
from apps.api.sku_launch_models import SKULaunchRequest as Request,SKULaunchEvidence as Evidence
from apps.api.services import sku_launch as service
from apps.api.domains.sku_launch import router
from apps.api.security import actor,db_session,PERMISSIONS
from scripts.migration_templates.sku_launch import install
from scripts.migration_templates import sku_launch as migration_template

PM={'id':'author','tenant_id':'a','roles':['product_manager']}
HEAD={'id':'head','tenant_id':'a','roles':['head']}


@pytest.fixture
def db(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'isolated-launch.db'))
    with engine.begin() as conn:
        from apps.api.catalog_matrix_models import SKUCodeAlias  # guard_codes also checks previous codes (MX1)
        for model in (SKU,Idea,Audit,Task,TaskTransitionFact,TaskDependency,SKUCodeAlias):model.__table__.create(conn)
        install(conn)
    with Session(engine) as session:
        session.add_all([Idea(id='idea',tenant_id='a',title='Approved manual idea',concept='Explicit manual concept',status='approved',version=3,
            price=Decimal('500'),cost=Decimal('123'),fees_pct=Decimal('30'),min_margin_pct=Decimal('20'),components={}),
            Idea(id='other',tenant_id='b',title='Foreign idea',concept='Foreign concept',status='approved',version=3,price=1,cost=0,fees_pct=0,min_margin_pct=0,components={})])
        session.commit();yield session
    engine.dispose()


def body(**extra):
    return service.Create.model_validate({'idea_id':'idea','idea_version':3,
        'product':{'code':'test-53','name':'Authored new SKU','category':'Authored category','price':'25.13','cost':'4.01','channels':['WB']},
        'source_note':'Manual internal launch brief','price_source_ref':'Manual proposed price','cost_source_ref':'Manual declared cost',
        'idempotency_key':str(uuid4()),**extra})


def decision(version,action='approve',**extra):
    return service.Action.model_validate({'version':version,'action':action,'reason':'Explicit internal decision','idempotency_key':str(uuid4()),**extra})


def test_explicit_lifecycle_freezes_manual_values_and_never_activates(db):
    created=service.create(db,PM,body());db.commit()
    assert created['status']=='pending' and created['snapshot']['product']['price']=='25.13'
    assert db.scalar(select(func.count()).select_from(SKU))==0
    approved=service.action(db,PM,created['id'],decision(1));db.commit()
    assert approved['status']=='approved' and db.scalar(select(func.count()).select_from(SKU))==0
    result=service.action(db,HEAD,created['id'],decision(2,'create_draft'));db.commit()
    sku=db.get(SKU,result['sku_id'])
    assert sku.status=='draft' and sku.version==1 and sku.stock==0 and sku.ean is None
    assert sku.price==Decimal('25.13') and sku.cost==Decimal('4.01') and sku.brand==''
    assert db.get(Idea,'idea').version==3
    entries=db.scalars(select(Evidence).order_by(Evidence.version)).all()
    assert [row.action for row in entries]==['created','approve','create_draft']
    assert entries[1].previous_hash==entries[0].fingerprint and entries[2].previous_hash==entries[1].fingerprint
    assert all(service.valid_evidence(row) for row in entries)
    assert result['snapshot']['company_accepted'] is False and result['snapshot']['external_writes']==0


def test_uuid_replay_is_original_receipt_after_later_state_and_rejects_changed_body(db):
    original=body();created=service.create(db,PM,original);db.commit()
    act=decision(1);approved=service.action(db,PM,created['id'],act);db.commit()
    replay=service.create(db,PM,original)
    assert replay['unchanged'] and replay['evidence_version']==1 and replay['snapshot']['status']=='pending' and replay['status']=='approved'
    repeated=service.action(db,PM,created['id'],act)
    assert repeated['unchanged'] and repeated['evidence_id']==approved['evidence_id']
    changed=original.model_copy(update={'source_note':'Changed source with same key'})
    with pytest.raises(HTTPException) as error:service.create(db,PM,changed)
    assert error.value.status_code==409
    assert db.scalar(select(func.count()).select_from(Evidence))==2


@pytest.mark.parametrize('change',[{'status':'committee'},{'version':4},{'concept':'Changed source same version'}])
def test_stale_approved_idea_blocks_every_new_action(db,change):
    result=service.create(db,PM,body());db.commit()
    db.execute(update(Idea).where(Idea.id=='idea').values(**change));db.commit()
    assert not service.present(db,PM,db.get(Request,result['id']))['source_current']
    with pytest.raises(HTTPException) as error:service.action(db,PM,result['id'],decision(1))
    assert error.value.status_code==409
    db.rollback();assert db.get(Request,result['id']).version==1


def test_rejected_reservation_is_permanent_and_same_idea_cannot_reserve_twice(db):
    result=service.create(db,PM,body());db.commit()
    service.action(db,PM,result['id'],decision(1,'reject'));db.commit()
    with pytest.raises(HTTPException) as error:service.create(db,PM,body())
    assert error.value.status_code==409;db.rollback()
    assert db.get(Request,result['id']).status=='rejected'
    with pytest.raises(DatabaseError):
        db.execute(text('DELETE FROM sku_launch_requests'));db.commit()
    db.rollback()


@pytest.mark.parametrize('roles',[['viewer'],['analyst'],['buyer'],['designer']])
def test_non_owner_roles_cannot_author_or_approve(db,roles):
    with pytest.raises(HTTPException) as error:service.create(db,{**PM,'roles':roles},body())
    assert error.value.status_code==403 and db.scalar(select(func.count()).select_from(Request))==0


def test_foreign_idea_and_request_are_not_visible(db):
    with pytest.raises(HTTPException) as error:service.create(db,PM,body(idea_id='other'))
    assert error.value.status_code==404
    result=service.create(db,PM,body());db.commit()
    with pytest.raises(HTTPException) as error:service.owned(db,{**HEAD,'tenant_id':'b'},result['id'])
    assert error.value.status_code==404


def test_legacy_code_collision_draft_creation_rolls_back_without_consuming_version(db):
    result=service.create(db,PM,body());db.commit()
    service.action(db,PM,result['id'],decision(1));db.commit()
    db.add(SKU(tenant_id='a',code='TEST-53',name='Legacy collision',category='Manual',stock=0,price=1,cost=0));db.commit()
    with pytest.raises(HTTPException) as error:service.action(db,PM,result['id'],decision(2,'create_draft'))
    assert error.value.status_code==409;db.rollback()
    assert db.get(Request,result['id']).status=='approved' and db.get(Request,result['id']).version==2
    assert db.scalar(select(func.count()).select_from(Evidence))==2


def test_draft_creation_and_audit_rollback_together(db,monkeypatch):
    result=service.create(db,PM,body());db.commit()
    service.action(db,PM,result['id'],decision(1));db.commit()
    previous_audit=db.scalar(select(func.count()).select_from(Audit))
    def failed(*_,**__):raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(service,'log',failed)
    with pytest.raises(RuntimeError):service.action(db,PM,result['id'],decision(2,'create_draft'))
    db.rollback()
    assert db.scalar(select(func.count()).select_from(SKU))==0
    assert db.scalar(select(func.count()).select_from(Evidence))==2
    assert db.scalar(select(func.count()).select_from(Audit))==previous_audit
    assert db.get(Request,result['id']).version==2


@pytest.mark.parametrize('product',[{'price':1.2},{'cost':False},{'stock':1},{'ean':'1234567890123'},{'channels':['WB','WB']}])
def test_existing_catalog_validation_and_exact_authored_sources(product):
    original=body().model_dump(mode='json');original['product'].update(product)
    with pytest.raises(ValidationError):service.Create.model_validate(original)


def test_direct_sql_snapshot_and_reservation_mutation_is_rejected(db):
    result=service.create(db,PM,body());db.commit()
    for sql in ('UPDATE sku_launch_evidence SET snapshot=\'{}\'','DELETE FROM sku_launch_evidence',"UPDATE sku_launch_requests SET internal_code='STOLEN'","UPDATE sku_launch_requests SET product='{}'"):
        with pytest.raises(DatabaseError):db.execute(text(sql));db.commit()
        db.rollback()
    assert service.latest(db,db.get(Request,result['id'])).version==1


def test_http_metadata_paging_projection_and_exact_financial_acl(db,monkeypatch):
    result=service.create(db,PM,body());db.commit()
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[actor]=lambda:PM
    app.dependency_overrides[db_session]=lambda:db
    with TestClient(app) as client:
        page=client.get('/sku-launch/requests-page?limit=1')
        assert page.status_code==200 and page.headers['cache-control']=='no-store'
        assert 'product' not in page.json()['items'][0] and 'fingerprint' not in page.json()['items'][0]
        monkeypatch.setitem(PERMISSIONS,'analyst',PERMISSIONS['analyst']-{'finance.read'})
        app.dependency_overrides[actor]=lambda:{**PM,'roles':['analyst']}
        # Current role policy revocation must redact every private price source.
        exact=client.get('/sku-launch/requests/'+result['id'])
        assert exact.status_code==200
        captured=exact.json()
        assert captured['financials_visible'] is False and captured['fingerprint'] is None
        assert 'cost' not in captured['snapshot']['product'] and 'price' not in captured['snapshot']['product']
        assert 'cost_source_ref' not in captured['snapshot']['grounds']


def test_bad_chain_or_mutable_request_state_fails_closed(db):
    result=service.create(db,PM,body());db.commit()
    db.execute(update(Request).where(Request.id==result['id']).values(status='approved'));db.commit()
    with pytest.raises(HTTPException) as error:service.action(db,PM,result['id'],decision(1,'create_draft'))
    assert error.value.status_code==409
    assert db.scalar(select(func.count()).select_from(SKU))==0


def test_history_metadata_and_cursor_preserve_actor_scope(db):
    result=service.create(db,PM,body());db.commit()
    service.action(db,PM,result['id'],decision(1));db.commit()
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[actor]=lambda:PM;app.dependency_overrides[db_session]=lambda:db
    with TestClient(app) as client:
        first=client.get(f"/sku-launch/requests/{result['id']}/history-page?limit=1").json()
        assert first['has_more'] and first['items'][0]['version']==2 and 'snapshot' not in first['items'][0]
        second=client.get(f"/sku-launch/requests/{result['id']}/history-page",params={'limit':1,'cursor':first['next_cursor']})
        assert second.status_code==200 and second.json()['items'][0]['version']==1 and not second.json()['has_more']
        app.dependency_overrides[actor]=lambda:HEAD
        wrong=client.get(f"/sku-launch/requests/{result['id']}/history-page",params={'cursor':first['next_cursor']})
        assert wrong.status_code==422


def test_populated_template_downgrade_refuses_before_any_drop(db,monkeypatch):
    result=service.create(db,PM,body());db.commit()
    monkeypatch.setattr(migration_template,'op',SimpleNamespace(get_bind=lambda:db.connection()))
    with pytest.raises(RuntimeError,match='cannot be downgraded'):migration_template.downgrade()
    db.rollback()
    assert db.get(Request,result['id']) and db.scalar(select(func.count()).select_from(Evidence))==1


def test_empty_template_roundtrip_does_not_require_business_sources(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'empty-template.db'))
    try:
        with engine.begin() as conn:
            monkeypatch.setattr(migration_template,'op',Operations(MigrationContext.configure(conn)))
            migration_template.upgrade();migration_template.downgrade();migration_template.upgrade()
            assert conn.scalar(text('SELECT COUNT(*) FROM sku_launch_requests'))==0
    finally:engine.dispose()


def test_sql_guard_rejects_oversized_ground_and_evidence_snapshots(db):
    result=service.create(db,PM,body());db.commit()
    existing=db.get(Request,result['id'])
    request_values={column.name:getattr(existing,column.name) for column in Request.__table__.columns}
    request_values.update(id=str(uuid4()),internal_code='OVERSIZED',idea_version=9,idempotency_key=str(uuid4()),grounds={'source':'x'*65536})
    with pytest.raises(DatabaseError):db.execute(Request.__table__.insert().values(**request_values));db.commit()
    db.rollback()
    entry=db.scalar(select(Evidence));evidence_values={column.name:getattr(entry,column.name) for column in Evidence.__table__.columns}
    evidence_values.update(id=str(uuid4()),version=8,idempotency_key=str(uuid4()),snapshot={'source':'x'*65536})
    with pytest.raises(DatabaseError):db.execute(Evidence.__table__.insert().values(**evidence_values));db.commit()
    db.rollback()
    assert db.scalar(select(func.count()).select_from(Request))==1 and db.scalar(select(func.count()).select_from(Evidence))==1


def test_sqlite_source_writer_is_blocked_before_first_approval_source_read(db,monkeypatch):
    result=service.create(db,PM,body());db.commit()
    original=service.idea_source;blocked=[]
    def competing_source(session,user,identity,lock=False):
        if lock:
            with Session(db.get_bind()) as writer:
                writer.execute(text('PRAGMA busy_timeout=20'))
                try:
                    writer.execute(update(Idea).where(Idea.id==identity).values(version=4));writer.commit()
                except DatabaseError:
                    blocked.append(True);writer.rollback()
                else:raise AssertionError('Concurrent source committed after approval source lease')
        return original(session,user,identity,lock)
    monkeypatch.setattr(service,'idea_source',competing_source)
    approved=service.action(db,PM,result['id'],decision(1));db.commit()
    assert blocked==[True] and approved['status']=='approved' and db.get(Idea,'idea').version==3


@pytest.mark.parametrize('corruption',['request','evidence'])
def test_uuid_replay_uses_sql_byte_caps_before_decoding_corrupt_ground(db,corruption):
    authored=body();service.create(db,PM,authored);db.commit()
    if corruption=='request':
        db.execute(text('DROP TRIGGER sku_launch_grounds_frozen'))
        db.execute(text("UPDATE sku_launch_requests SET grounds=:large"),{'large':'{"source":"'+'x'*65536+'"}'})
    else:
        db.execute(text('DROP TRIGGER sku_launch_evidence_no_update'))
        db.execute(text("UPDATE sku_launch_evidence SET snapshot=:large"),{'large':'{"source":"'+'x'*65536+'"}'})
    db.commit();db.expire_all();queries=[]
    def captured(_,__,statement,*___):queries.append(statement)
    sql_event.listen(db.get_bind(),'before_cursor_execute',captured)
    try:
        with pytest.raises(HTTPException) as error:service.create(db,PM,authored)
        assert error.value.status_code==409;db.rollback()
    finally:sql_event.remove(db.get_bind(),'before_cursor_execute',captured)
    reads=[statement for statement in queries if statement.lstrip().startswith('SELECT')]
    for statement in reads:
        if 'sku_launch_requests.grounds,' in statement:assert 'CAST(sku_launch_requests.grounds' in statement
        if 'sku_launch_evidence.snapshot,' in statement:assert 'CAST(sku_launch_evidence.snapshot' in statement


def test_registered_draft_closes_only_its_own_idea_task_and_replay_is_once(db):
    created=service.create(db,PM,body());db.commit()
    service.action(db,HEAD,created['id'],decision(1));db.commit()
    for identity,tenant,idea,status in [('matching','a','idea','open'),('history','a','idea','done'),
            ('other-idea','a','different','open'),('foreign','b','idea','open')]:
        db.add(Task(id=identity,tenant_id=tenant,title='Create the linked SKU',role='product_manager',
            source='idea_sku_request',object_ref=idea,status=status,due_at=now(),version=1))
    db.commit()
    command=decision(2,'create_draft')
    result=service.action(db,HEAD,created['id'],command);db.commit()
    assert db.get(Task,'matching').status=='done' and db.get(Task,'matching').version==2
    assert db.get(Task,'history').version==1
    assert db.get(Task,'other-idea').status=='open' and db.get(Task,'foreign').status=='open'
    facts=db.scalars(select(TaskTransitionFact)).all()
    assert len(facts)==1 and facts[0].task_id=='matching'
    assert facts[0].source_kind=='sku_launch.draft_created' and facts[0].actor_hash
    audit=db.scalar(select(Audit).where(Audit.action=='idea.sku_task_completed'))
    assert audit.detail=={'task_id':'matching','idea_id':'idea','launch_request_id':created['id'],'sku_id':result['sku_id']}
    assert service.action(db,HEAD,created['id'],command)['unchanged']
    db.commit()
    assert db.scalar(select(func.count()).select_from(TaskTransitionFact))==1


def test_draft_and_task_completion_roll_back_together(db,monkeypatch):
    created=service.create(db,PM,body());db.commit()
    service.action(db,HEAD,created['id'],decision(1));db.commit()
    db.add(Task(id='matching',tenant_id='a',title='Create the linked SKU',role='product_manager',
        source='idea_sku_request',object_ref='idea',status='open',due_at=now(),version=1));db.commit()
    def fail_evidence(*args,**kwargs):raise RuntimeError('Synthetic evidence failure')
    monkeypatch.setattr(service,'append',fail_evidence)
    with pytest.raises(RuntimeError,match='Synthetic evidence failure'):
        service.action(db,HEAD,created['id'],decision(2,'create_draft'))
    db.rollback()
    assert db.get(Task,'matching').status=='open' and db.get(Task,'matching').version==1
    assert db.scalar(select(func.count()).select_from(SKU))==0
    assert db.scalar(select(func.count()).select_from(TaskTransitionFact))==0
    assert db.get(Request,created['id']).status=='approved'
