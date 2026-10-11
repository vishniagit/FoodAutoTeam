from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from apps.api.models import Base,Task
from apps.api.effort_models import TaskEffort,EffortBaseline
from apps.api.workspace_models import Employee
from apps.api.domains import effort_reads as domain
from apps.api.domains.effort import router as legacy
from apps.api.security import actor
from apps.api.services.effort import BASIS

AT=datetime(2030,1,1,tzinfo=timezone.utc)
USER={'id':'worker','tenant_id':'one','roles':['head']}
BASE={'id':'baseline','type_code':'manual','role':'buyer','period_start':'2029-01-01','period_end':'2029-12-01',
    'minutes_per_task':'60.00','sample_tasks':10,'source_note':'Audit','enabled':True,'version':1,'basis':BASIS}


def client(engine,user=None):
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.include_router(legacy)
    app.dependency_overrides[actor]=lambda:user or USER
    return TestClient(app)


def measure(identity,task_id,minutes='10.25',**extra):
    return TaskEffort(id=identity,tenant_id='one',task_id=task_id,operation_key=identity,idempotency_key='key-'+identity,
        request_fingerprint='f'*64,actor='worker',role='buyer',type_code='manual',worked_on=date(2029,12,30),minutes=Decimal(minutes),
        source_note='PRIVATE_SOURCE_NOTE',task_snapshot={'title':'Frozen task title','version':1},baseline_snapshot=BASE,
        created_at=AT-timedelta(seconds=1),**extra)


def seed(engine):
    with Session(engine) as db:
        db.add_all([Task(id=f'task-{i:04d}',tenant_id='one',title=f'Task {i:04d}',role='buyer',source='manual',status='done',due_at=AT,created_at=AT-timedelta(days=3)) for i in range(1002)])
        db.add_all([Task(id='foreign',tenant_id='two',title='FOREIGN_PRIVATE',role='buyer',due_at=AT),
            Task(id='hidden',tenant_id='one',title='PRIVATE_CURRENT_FINANCE_TITLE',role='finance',status='done',due_at=AT),
            Employee(id='assigned',tenant_id='one',name='Assigned',subject='other-subject',roles=['buyer'],active=True)])
        db.add_all([EffortBaseline(id=f'base-{i:04d}',tenant_id='one',type_code=f'custom-{i}',role='buyer',
            period_start=date(2029,1,1),period_end=date(2029,12,1),minutes_per_task=Decimal('60'),sample_tasks=10,source_note='PRIVATE_BASE_NOTE',created_at=AT-timedelta(seconds=i)) for i in range(105)])
        db.add(EffortBaseline(id='hidden-base',tenant_id='one',type_code='manual',role='finance',period_start=date(2029,1,1),period_end=date(2029,12,1),minutes_per_task=Decimal('60'),sample_tasks=10,source_note='PRIVATE_FINANCE_BASE',created_at=AT))
        db.add_all([measure(f'entry-{i:04d}',f'task-{i:04d}',final_for_task=True) for i in range(105)])
        db.add(measure('hidden-entry','hidden',final_for_task=True))
        db.commit()


@pytest.fixture
def source(tmp_path,monkeypatch):
    monkeypatch.setattr(domain,'now',lambda:AT)
    engine=create_engine('sqlite:///'+str(tmp_path/'effort.db'));Base.metadata.create_all(engine);seed(engine)
    yield engine
    engine.dispose()


def test_bounded_lists_and_exact_cas_projection(source):
    c=client(source)
    for path in ('/effort/tasks-page','/effort/baselines-page','/effort/measurements-page','/effort/task-comparisons-page'):
        response=c.get(path);assert response.status_code==200,response.text
        body=response.json();assert len(body['items'])==25 and body['has_more'] and response.headers['cache-control']=='no-store'
    metadata=c.get('/effort/measurements-page').json()['items'][0]
    assert not {'source_note','task_snapshot','baseline_snapshot','idempotency_key','request_fingerprint'} & metadata.keys()
    assert 'task-0000' not in {row['id'] for row in c.get('/effort/tasks-page').json()['items']}
    assert c.get('/effort/tasks/task-0000').json()['version']==1
    exact=c.get('/effort/measurements/entry-0001').json()
    assert exact['source_note']=='PRIVATE_SOURCE_NOTE' and exact['can_void']
    assert c.get('/effort/baselines/base-0104').json()['source_note']=='PRIVATE_BASE_NOTE'


def test_sql_summary_matches_legacy_totals_without_all_rows(source):
    c=client(source);expected=c.get('/effort/report').json();sql=[]
    event.listen(source,'before_cursor_execute',lambda conn,cursor,statement,parameters,context,executemany:sql.append(statement))
    response=c.get('/effort/summary');assert response.status_code==200,response.text
    body=response.json()
    for key in ('actual_minutes','comparable_tasks','comparable_actual_minutes','comparable_baseline_minutes','difference_minutes','saved_labour_hours','scope'):
        assert body[key]==expected[key],key
    assert len(sql)==1 and 'task_efforts.source_note' not in sql[0] and 'task_efforts.task_snapshot' in sql[0]
    assert 'tasks' not in body and 'measurements' not in body and body['measured_tasks']==106


def test_actor_date_scope_and_void_exclusions_preserve_fullness(source):
    with Session(source) as db:
        db.add(measure('other-operation','task-0001',minutes='15.50',final_for_task=False));db.flush()
        db.get(TaskEffort,'other-operation').actor='other';db.get(TaskEffort,'other-operation').worked_on=date(2029,12,31)
        db.get(TaskEffort,'entry-0002').status='void';db.commit()
    user={**USER,'roles':['buyer']};c=client(source,user)
    own=c.get('/effort/summary').json();expected=c.get('/effort/report').json()
    assert own['comparable_tasks']==expected['comparable_tasks']==104 and own['scope']=='own_measurements'
    filtered=client(source).get('/effort/summary?end=2029-12-30').json()
    expected=client(source).get('/effort/report?end=2029-12-30').json()
    assert filtered['comparable_tasks']==expected['comparable_tasks']==104
    assert c.get('/effort/measurements/other-operation').status_code==404


def test_task_role_privacy_does_not_hide_own_historical_measurement(source):
    c=client(source,{**USER,'roles':['buyer']})
    assert c.get('/effort/tasks/hidden').status_code==404
    exact=c.get('/effort/measurements/hidden-entry').json()
    assert exact['current_task_title'] is None and exact['frozen_task_title']=='Frozen task title' and exact['task_visibility']=='not_visible_or_unavailable'
    assert 'PRIVATE_CURRENT_FINANCE_TITLE' not in str(exact)
    assert c.get('/effort/baselines/hidden-base').status_code==404


def test_cursor_bound_to_scope_filter_and_no_foreign_exact(source):
    c=client(source);token=c.get('/effort/tasks-page').json()['next_cursor']
    assert c.get('/effort/tasks-page',params={'cursor':token,'status':'done'}).status_code==422
    assert client(source,{**USER,'roles':['buyer']}).get('/effort/tasks-page',params={'cursor':token}).status_code==422
    assert c.get('/effort/tasks/foreign').status_code==404
    assert c.get('/effort/tasks-page?limit=101').status_code==422


def test_foreign_measurement_linked_to_local_task_never_affects_fullness_or_totals(source):
    with Session(source) as db:
        foreign=measure('foreign-entry','task-0001',minutes='1440');foreign.tenant_id='two';foreign.source_note='FOREIGN_PRIVATE_NOTE';db.add(foreign);db.commit()
    c=client(source);result=c.get('/effort/summary').json()
    assert result['comparable_tasks']==106 and result['actual_minutes']=='1086.50'
    assert c.get('/effort/measurements/foreign-entry').status_code==404
    assert 'FOREIGN_PRIVATE' not in c.get('/effort/measurements-page').text


def test_readonly_actor_cannot_void_and_current_assignee_acl(source):
    with Session(source) as db:
        db.get(Task,'task-0001').assignee_id='assigned';db.commit()
    c=client(source,{**USER,'roles':['buyer']})
    assert c.get('/effort/tasks/task-0001').json()['can_work'] is False
    assert c.get('/effort/tasks/task-0002').json()['can_work'] is True
    viewer=client(source,{**USER,'roles':['viewer']})
    assert viewer.get('/effort/measurements/entry-0001').json()['can_void'] is False
    assert viewer.post('/effort/measurements/entry-0001/void',json={'version':1,'reason':'Correction'}).status_code==403


def test_baseline_key_order_does_not_break_semantic_consistency(source):
    with Session(source) as db:
        db.add(measure('second','task-0001',final_for_task=False));db.flush()
        db.get(TaskEffort,'second').baseline_snapshot=dict(reversed(list(BASE.items())));db.commit()
    expected=client(source).get('/effort/report').json();result=client(source).get('/effort/summary').json()
    assert result['comparable_tasks']==expected['comparable_tasks']==106


@pytest.mark.parametrize('change',['missing','unfinished','no_final','inconsistent','not_prior','oversized'])
def test_comparison_boundaries_fail_closed_without_fake_savings(source,change):
    with Session(source) as db:
        row=db.get(TaskEffort,'entry-0001')
        if change=='missing':row.baseline_snapshot=None
        if change=='unfinished':db.get(Task,'task-0001').status='open'
        if change=='no_final':row.final_for_task=False
        if change=='not_prior':row.baseline_snapshot={**BASE,'period_end':'2029-12-30'}
        if change=='oversized':row.baseline_snapshot={**BASE,'source_note':'x'*33000}
        if change=='inconsistent':
            other=measure('other','task-0001');other.baseline_snapshot={**BASE,'minutes_per_task':'70.00'};db.add(other)
        db.commit()
    response=client(source).get('/effort/summary');assert response.status_code==200,response.text
    result=response.json();assert result['comparable_tasks']==105 and result['saved_labour_hours'] is None
    if change!='oversized':assert result['comparable_tasks']==client(source).get('/effort/report').json()['comparable_tasks']
    else:assert result['limited_baseline_snapshots']==1


def test_paged_groups_preserve_legacy_totals_and_nonadditive_task_groups(source):
    with Session(source) as db:
        other=measure('another-role-type','task-0001');other.type_code='another';db.add(other)
        db.commit()
    c=client(source);expected=c.get('/effort/report').json()['by_role_type']
    response=c.get('/effort/comparison-groups-page');assert response.status_code==200,response.text
    assert response.json()['items']==expected


def test_many_groups_use_bounded_cursors_and_filter_binding(source):
    with Session(source) as db:
        for index in range(35):
            db.add(Task(id=f'group-task-{index}',tenant_id='one',title='Grouped',role='buyer',status='done',due_at=AT))
            row=measure(f'group-entry-{index}',f'group-task-{index}',final_for_task=True)
            row.type_code=f'custom-{index:03d}';row.baseline_snapshot={**BASE,'type_code':row.type_code};db.add(row)
        db.commit()
    c=client(source);first=c.get('/effort/comparison-groups-page').json()
    assert len(first['items'])==25 and first['has_more']
    second=c.get('/effort/comparison-groups-page',params={'cursor':first['next_cursor']}).json()
    assert len(second['items'])==11 and not second['has_more']
    assert len({row['type_code'] for row in first['items']+second['items']})==36
    assert c.get('/effort/comparison-groups-page',params={'cursor':first['next_cursor'],'role':'buyer'}).status_code==422


def test_empty_registered_scope_has_no_comparable_difference_or_saving(source):
    c=client(source,{**USER,'tenant_id':'empty'})
    result=c.get('/effort/summary').json()
    assert result['measured_tasks']==0 and result['actual_minutes']=='0.00'
    assert result['difference_minutes'] is None and result['saved_labour_hours'] is None
    assert c.get('/effort/task-comparisons-page').json()['items']==[]


def test_exact_snapshot_caps_and_unknown_fields_never_leak(source):
    with Session(source) as db:
        row=db.get(TaskEffort,'entry-0001');row.baseline_snapshot={**BASE,'private_cost':'PRIVATE_UNRELATED_VALUE'};db.commit()
    result=client(source).get('/effort/measurements/entry-0001').json()
    assert result['source_state']=='available' and 'PRIVATE_UNRELATED_VALUE' not in str(result)
    with Session(source) as db:
        row=db.get(TaskEffort,'entry-0001');row.baseline_snapshot={**BASE,'source_note':'x'*33000};db.commit()
    result=client(source).get('/effort/measurements/entry-0001').json()
    assert result['source_state']=='source_limit_exceeded' and result['baseline_snapshot'] is None


def test_exact_measurement_void_and_baseline_edit_keep_original_cas(source):
    c=client(source);row=c.get('/effort/measurements/entry-0001').json()
    body={'version':row['version'],'reason':'Incorrect observation'}
    assert c.post('/effort/measurements/entry-0001/void',json=body).status_code==200
    assert c.post('/effort/measurements/entry-0001/void',json=body).status_code==422
    updated=c.get('/effort/measurements/entry-0001').json()
    assert updated['status']=='void' and updated['version']==2 and updated['can_void'] is False
    baseline=c.get('/effort/baselines/base-0001').json();baseline={key:value for key,value in baseline.items() if key in ('type_code','role','period_start','period_end','minutes_per_task','sample_tasks','source_note','enabled','version')}
    assert c.put('/effort/baselines/base-0001',json={**baseline,'type_code':'manual','period_start':'2020-01-01','period_end':'2020-02-01','version':9}).status_code==409


def test_postgres_native_json_semantics_decimal_and_date_guards(monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='effort_reads_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    monkeypatch.setattr(domain,'now',lambda:AT)
    try:
        Base.metadata.create_all(engine);seed(engine);c=client(engine)
        response=c.get('/effort/summary');assert response.status_code==200,response.text
        assert response.json()['comparable_tasks']==106 and response.json()['difference_minutes']=='5273.50'
        response=c.get('/effort/task-comparisons-page');assert response.status_code==200,response.text
        assert len(response.json()['items'])==25
        with Session(engine) as db:
            db.get(TaskEffort,'entry-0001').baseline_snapshot={**BASE,'period_end':'2029-02-29'}
            other=measure('reordered','task-0002');other.baseline_snapshot=dict(reversed(list(BASE.items())));db.add(other);db.commit()
        response=c.get('/effort/summary');assert response.status_code==200,response.text
        assert response.json()['comparable_tasks']==105
        assert c.get('/effort/comparison-groups-page').status_code==200
    finally:
        engine.dispose()
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
