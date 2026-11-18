from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
from datetime import datetime,timedelta,timezone
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,select,update,func,event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,Task
from apps.api.task_transition_models import TaskFactBase,TaskTransitionFact as Fact
from apps.api.services import task_transitions as service
from apps.api.domains import task_transitions as domain,paged_lists

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)


def task(db,identity='one',tenant='tenant',role='buyer',observed=True,at=AT-timedelta(days=2)):
    row=Task(id=identity,tenant_id=tenant,title='Task 100%_',role=role,status='open',version=1,due_at=AT,created_at=at)
    db.add(row)
    if observed:service.record_created(db,row,mode='manual',source_kind='task.create',actor='PRIVATE_SUBJECT',at=at)
    else:db.flush()
    return row


@pytest.fixture
def engine():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine);TaskFactBase.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def app(engine,monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT)
    user={'id':'actor','tenant_id':'tenant','roles':['buyer'],'demo':True}
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:user
    with Session(engine) as db:
        for index in range(30):
            row=task(db,f'task{index:02}')
            service.change_status(db,row,1,'done',mode='domain_condition',source_kind='order.received',at=AT-timedelta(days=1))
        row=task(db,'foreign',tenant='other');service.change_status(db,row,1,'done',mode='rule',source_kind='rule.stock',at=AT-timedelta(hours=1))
        row=task(db,'designer',role='designer');service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT-timedelta(hours=1))
        db.commit()
    with TestClient(app) as client:yield client,user


def test_independent_metadata_does_not_change_current_schema():
    assert Base.metadata.tables['task_transition_facts'] is Fact.__table__
    assert TaskFactBase is Base


def test_known_creation_reopen_and_exact_microseconds(engine):
    with Session(engine) as db:
        row=task(db,at=AT-timedelta(seconds=10,microseconds=123456))
        first=service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT)
        assert service.presented(first)['duration_seconds']=='10.123456'
        service.change_status(db,row,2,'open',mode='manual',source_kind='task.reopen',at=AT+timedelta(seconds=5))
        last=service.change_status(db,row,3,'done',mode='rule',source_kind='rule.close',at=AT+timedelta(seconds=6))
        assert last.interval_basis=='observed_reopen' and last.duration_us==1000000
        assert last.previous_hash and last.previous_id and 'PRIVATE_SUBJECT' not in str(service.presented(first))
        assert service.presented(first)['first_ever_closure_known'] is False


def test_legacy_dates_do_not_infer_duration_or_creation(engine):
    with Session(engine) as db:
        row=task(db,observed=False,at=AT-timedelta(days=200))
        fact=service.change_status(db,row,1,'done',mode='domain_condition',source_kind='sample.accepted',at=AT)
        assert fact.duration_us is None and fact.interval_basis=='unknown' and fact.unknown_reason=='no_observed_interval_start'
        with pytest.raises(ValueError):service.record_created(db,row,mode='manual',source_kind='task.create',at=AT)


def test_opaque_authenticated_subject_not_new_business_length_rejection(engine):
    with Session(engine) as db:
        row=task(db);opaque='oidc:'+('пользователь-'*1000)
        record=service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',actor=opaque,at=AT)
        assert len(record.actor_hash)==64 and opaque not in str(service.presented(record))


def test_frozen_role_and_type_annotations_not_rewritten_or_inferred(engine):
    with Session(engine) as db:
        row=task(db);row.type_code='manual_registered_type';db.flush()
        fact=service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT)
        row.role='designer';row.type_code='different_current_type';db.flush()
        data=service.presented(fact)
        assert data['task_role']=='buyer' and data['task_type_code']=='manual_registered_type'
        service.check(fact)
        legacy=task(db,'legacy_annotations',role='unregistered',observed=False);legacy.type_code='x'*81;db.flush()
        fact=service.change_status(db,legacy,1,'done',mode='manual',source_kind='task.manual',at=AT)
        assert fact.task_role is None and fact.task_type_code is None and fact.duration_us is None


def test_uninstrumented_version_gap_is_not_assumed_assignment_only(engine):
    with Session(engine) as db:
        row=task(db);row.version=3;db.flush()
        fact=service.change_status(db,row,3,'done',mode='manual',source_kind='task.manual',at=AT)
        assert fact.duration_us is None and fact.unknown_reason=='unobserved_version_gap'


def test_task_and_fact_rollback_and_stale_cas(engine):
    with Session(engine) as db:task(db);db.commit()
    with Session(engine) as db:
        row=db.get(Task,'one');service.change_status(db,row,1,'done',mode='rule',source_kind='rule.close',at=AT)
        db.rollback()
        assert row.version==1 and row.status=='open' and db.scalar(select(func.count()).select_from(Fact))==1
        with pytest.raises(HTTPException) as error:service.change_status(db,row,2,'done',mode='manual',source_kind='task.manual',at=AT)
        assert error.value.status_code==409
        db.rollback();assert db.scalar(select(func.count()).select_from(Fact))==1


def test_append_failure_rolls_back_actual_cas(engine):
    with Session(engine) as db:task(db);db.commit()
    with Session(engine) as db:
        row=db.get(Task,'one')
        with pytest.raises(HTTPException):service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT-timedelta(days=3))
        db.rollback();assert row.status=='open' and row.version==1


@pytest.mark.parametrize('bad',[True,1.0,0,-1,2147483647])
def test_exact_version_inputs(engine,bad):
    with Session(engine) as db:
        row=task(db)
        with pytest.raises(ValueError):service.change_status(db,row,bad,'done',mode='manual',source_kind='task.manual',at=AT)


@pytest.mark.parametrize('mode,source,at',[('automatic','task.close',AT),('manual','RAW NOTE',AT),('rule','rule.close',AT.replace(tzinfo=None))])
def test_invalid_explicit_provenance_before_write(engine,mode,source,at):
    with Session(engine) as db:
        row=task(db)
        with pytest.raises(ValueError):service.change_status(db,row,1,'done',mode=mode,source_kind=source,at=at)
        assert row.status=='open' and row.version==1


def test_orm_immutable_and_noop_status_rejected(engine):
    with Session(engine) as db:
        row=task(db);fact=db.scalar(select(Fact));db.commit()
        with pytest.raises(ValueError):service.change_status(db,row,1,'open',mode='manual',source_kind='task.manual',at=AT)
        fact.source_kind='forged'
        with pytest.raises(ValueError):db.flush()
        db.rollback();fact=db.scalar(select(Fact));db.delete(fact)
        with pytest.raises(ValueError):db.flush()


def test_page_bounded_tenant_current_role_cursor_no_writes(app,engine):
    client,user=app;sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        first=client.get('/task-transitions').json();second=client.get('/task-transitions',params={'cursor':first['next_cursor']}).json()
        summary=client.get('/task-transitions/summary').json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(first['items'])==25 and len(second['items'])==25
    assert len({item['id'] for item in first['items']+second['items']})==50
    assert all(item['task_id'] not in {'foreign','designer'} for item in first['items'])
    assert summary['observed_done_events']==30 and summary['done_duration']['average_seconds']=='86400.000000'
    assert summary['domain_condition_status_events']==30 and summary['manual_status_events']==0 and summary['saved_hours'] is None
    assert not any(s.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for s in sql)
    assert len(sql)<=5 and 'actor_hash' not in str(first)
    user['roles']=['designer'];assert client.get('/task-transitions',params={'cursor':first['next_cursor']}).status_code==422
    assert client.get('/task-transitions/summary').json()['observed_done_events']==1


@pytest.mark.parametrize('role',['head','admin','buyer','designer','viewer','logistician','finance','marketplace_manager','product_manager','analyst'])
def test_roles_and_exact_current_visibility(app,role):
    client,user=app;user['roles']=[role]
    allowed='tasks.read' in security.permissions(user)
    assert client.get('/task-transitions').status_code==(200 if allowed else 403)
    if allowed:
        sees=role in {'head','admin','viewer','buyer'}
        assert client.get('/task-transitions/tasks/task00').status_code==(200 if sees else 404)
        assert client.get('/task-transitions/tasks/foreign').status_code==404
        facts=client.get('/task-transitions').json()['items']
        if facts:assert client.get('/task-transitions/'+facts[0]['id']).json()['immutable'] is True


def test_inclusive_start_exclusive_end_null_not_zero_and_bounds(app):
    client,_=app
    params={'since':(AT-timedelta(days=1)).isoformat(),'until':AT.isoformat(),'task_id':'task00'}
    summary=client.get('/task-transitions/summary',params=params).json();assert summary['observed_done_events']==1
    params['until']=(AT-timedelta(days=1)).isoformat();params['since']=(AT-timedelta(days=2)).isoformat()
    summary=client.get('/task-transitions/summary',params=params).json();assert summary['observed_done_events']==0 and summary['done_duration']['average_seconds'] is None
    for params in ({'since':'2026-10-01T00:00:00'},{'since':'2024-01-01T00:00:00Z'},{'until':'2027-01-01T00:00:00Z'},{'mode':'automatic'},{'limit':101}):
        assert client.get('/task-transitions',params=params).status_code==422


def test_task_selector_no_private_payload_and_literal_search(app):
    client,_=app;data=client.get('/task-transitions/tasks',params={'q':'100%_'}).json()
    assert len(data['items'])==25 and set(data['items'][0])=={'id','title','role','status','version'}
    assert client.get('/task-transitions/tasks',params={'q':'100__'}).json()['items']==[]
    assert client.get('/task-transitions/tasks/task00').json()['tracking']['legacy_audit_history_included'] is False


def test_tamper_exact_rejected_and_assignment_revocation(app,engine):
    client,_=app;identity=client.get('/task-transitions').json()['items'][0]['id']
    with engine.begin() as conn:conn.execute(update(Fact).where(Fact.id==identity).values(source_kind='tampered'))
    assert client.get('/task-transitions/'+identity).status_code==409
    with engine.begin() as conn:conn.execute(update(Task).where(Task.id=='task00').values(role='designer'))
    assert client.get('/task-transitions/tasks/task00').status_code==404


def test_long_unknown_duration_and_summary_cap(engine,monkeypatch):
    with Session(engine) as db:
        row=task(db,at=AT-timedelta(days=4000));fact=service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT)
        assert fact.duration_us is None and fact.unknown_reason=='observed_interval_outside_supported_range'
        row=task(db,'known');service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT-timedelta(days=1))
        monkeypatch.setattr(service,'MAX_SUMMARY_DURATIONS',0)
        user={'id':'a','tenant_id':'tenant','roles':['head']};start=AT-timedelta(days=30)
        data=service.summary(db,user,service.filtered(user,None,None,None,start,AT),AT,start,AT)
        assert data['done_duration']['average_seconds'] is None and data['done_duration']['missing_reason']=='duration_summary_source_limit_exceeded'


def test_two_sessions_stale_status_cas_and_transactional_unique_fact(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'isolated-facts.db'))
    Base.metadata.create_all(engine,tables=[Task.__table__,TaskDependency.__table__,TaskMention.__table__,TaskTelegramDelivery.__table__]);TaskFactBase.metadata.create_all(engine)
    try:
        with Session(engine) as db:task(db);db.commit()
        with Session(engine) as first,Session(engine) as second:
            a=first.get(Task,'one');b=second.get(Task,'one')
            service.change_status(first,a,1,'done',mode='manual',source_kind='task.manual',at=AT);first.commit()
            with pytest.raises(HTTPException) as error:service.change_status(second,b,1,'cancelled',mode='rule',source_kind='rule.cancel',at=AT)
            assert error.value.status_code==409;second.rollback()
            assert second.scalar(select(func.count()).select_from(Fact))==2
            assert second.get(Task,'one').status=='done'
    finally:engine.dispose()


def test_many_long_intervals_exact_bounded_python_aggregation(engine):
    with Session(engine) as db:
        for index in range(40):
            row=task(db,'long'+str(index),at=AT-timedelta(days=3000,microseconds=1))
            service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual',at=AT-timedelta(days=1))
        user={'tenant_id':'tenant','roles':['head']};start=AT-timedelta(days=30);sql=[]
        def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
        event.listen(engine,'before_cursor_execute',observe)
        try:data=service.summary(db,user,service.filtered(user,None,None,None,start,AT),AT,start,AT)
        finally:event.remove(engine,'before_cursor_execute',observe)
        assert data['done_duration']['known_events']==40
        assert data['done_duration']['average_seconds']=='259113600.000001'
        assert not any('sum(' in query.lower() for query in sql)
        assert len(sql)==2 and 'LIMIT' in sql[-1]


@pytest.mark.parametrize('populated',[False,True])
def test_template_sql_guards_metadata_and_guarded_downgrade(populated):
    from importlib.util import spec_from_file_location,module_from_spec
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.autogenerate import compare_metadata
    from sqlalchemy import text,inspect
    from sqlalchemy.exc import DatabaseError
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/task_transition_facts.py'
    spec=spec_from_file_location('task_fact_template',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://');Base.metadata.create_all(engine,tables=[Task.__table__,TaskDependency.__table__,TaskMention.__table__,TaskTelegramDelivery.__table__])
    try:
        with engine.begin() as connection:
            context=MigrationContext.configure(connection,opts={'include_object':lambda obj,name,_kind,_reflected,_compare:(name if _kind=='table' else obj.table.name)=='task_transition_facts'})
            with Operations.context(context):module.upgrade()
            assert compare_metadata(context,TaskFactBase.metadata)==[]
        if populated:
            with Session(engine) as db:task(db);db.commit()
            for statement in ('UPDATE task_transition_facts SET source_kind=source_kind','DELETE FROM task_transition_facts'):
                with engine.begin() as connection:
                    with pytest.raises(DatabaseError):connection.execute(text(statement))
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):
                    with pytest.raises(RuntimeError):module.downgrade()
            assert inspect(engine).has_table('task_transition_facts')
        else:
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):module.downgrade()
            assert not inspect(engine).has_table('task_transition_facts')
    finally:engine.dispose()
