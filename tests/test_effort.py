from datetime import timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.domains.effort import router
from apps.api.models import Base,Task,now
from apps.api.workspace_models import Employee
from apps.api.effort_models import TaskEffort
from apps.api.security import actor


@pytest.fixture
def effort():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app=FastAPI();app.state.engine=engine;app.include_router(router)
    user={'id':'worker','roles':['head'],'tenant_id':'one','demo':False}
    app.dependency_overrides[actor]=lambda:user
    with Session(engine) as db:
        db.add(Task(id='task',tenant_id='one',title='Measured task',role='buyer',type_code='stock_low',source='manual',status='done',due_at=now(),created_at=now()-timedelta(days=3)))
        db.add(Task(id='open',tenant_id='one',title='Open task',role='buyer',type_code='stock_low',source='manual',status='open',due_at=now(),created_at=now()-timedelta(days=3)))
        db.add(Task(id='foreign',tenant_id='two',title='Other tenant',role='buyer',source='manual',status='done',due_at=now()))
        db.commit()
    with TestClient(app) as c:yield c,engine,user
    engine.dispose()


def baseline(c,minutes='60.00'):
    result=c.post('/effort/baselines',json={'type_code':'stock_low','role':'buyer',
        'period_start':(now().date()-timedelta(days=30)).isoformat(),'period_end':(now().date()-timedelta(days=10)).isoformat(),
        'minutes_per_task':minutes,'sample_tasks':20,'source_note':'Manual audit of complete tasks'})
    assert result.status_code==201,result.text
    return result.json()


def body(operation='prep',**overrides):
    return {'task_id':'task','task_version':1,'operation_key':operation,'idempotency_key':'entry-'+operation,
        'worked_on':now().date().isoformat(),'minutes':'10.25','source_note':'Timer observation',**overrides}


def measure(c,**overrides):
    result=c.post('/effort/measurements',json=body(**overrides))
    assert result.status_code==201,result.text
    return result.json()


def test_complete_task_multiple_operations_count_baseline_only_once(effort):
    c,_,_=effort;baseline(c)
    measure(c)
    measure(c,operation='complete',minutes='15.50',final_for_task=True)
    result=c.get('/effort/report').json()
    assert result['actual_minutes']=='25.75' and result['comparable_tasks']==1
    assert result['comparable_baseline_minutes']=='60.00' and result['difference_minutes']=='34.25'
    assert result['tasks'][0]['operations']==2 and result['saved_labour_hours'] is None
    assert result['by_role_type'][0]['role']=='buyer' and result['by_role_type'][0]['type_code']=='stock_low'
    assert result['by_role_type'][0]['actual_minutes']=='25.75'


def test_idempotency_and_same_operation_cannot_double_count(effort):
    c,engine,_=effort
    first=measure(c)
    duplicate=c.post('/effort/measurements',json=body())
    assert duplicate.json()['id']==first['id'] and duplicate.json()['unchanged']
    assert c.post('/effort/measurements',json=body(minutes='11')).status_code==409
    assert c.post('/effort/measurements',json=body(idempotency_key='other-key')).status_code==409
    assert c.post('/effort/measurements',json=body(operation='other',idempotency_key='entry-prep')).status_code==409
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(TaskEffort))==1


def test_baseline_changes_do_not_rewrite_task_comparison(effort):
    c,_,_=effort
    base=baseline(c);measure(c)
    updated={key:value for key,value in base.items() if key!='id'};updated['minutes_per_task']='120'
    assert c.put('/effort/baselines/'+base['id'],json=updated).status_code==200
    measure(c,operation='complete',minutes='15',final_for_task=True)
    assert c.get('/effort/report').json()['comparable_baseline_minutes']=='60.00'
    assert c.put('/effort/baselines/'+base['id'],json=updated).status_code==409


def test_missing_baseline_and_unfinished_tasks_never_become_savings(effort):
    c,_,_=effort
    measure(c,final_for_task=True)
    result=c.get('/effort/report').json()
    assert result['comparable_tasks']==0 and result['difference_minutes'] is None
    baseline(c)
    # Late baseline insertion doesn't backfill the first measurement's missing evidence.
    assert c.get('/effort/report').json()['difference_minutes'] is None
    assert c.post('/effort/measurements',json=body(operation='open',task_id='open',final_for_task=True)).status_code==422
    measure(c,operation='open',task_id='open')
    assert not next(row for row in c.get('/effort/report').json()['tasks'] if row['task_id']=='open')['comparable']


def test_report_partial_date_window_and_actor_scope_are_not_comparable(effort):
    c,_,user=effort;baseline(c)
    measure(c,worked_on=(now().date()-timedelta(days=1)).isoformat())
    user['id']='second-worker'
    measure(c,operation='complete',minutes='15',final_for_task=True)
    filtered=c.get('/effort/report',params={'start':now().date().isoformat()}).json()
    assert filtered['comparable_tasks']==0
    user['roles']=['buyer']
    own=c.get('/effort/report').json()
    assert own['scope']=='own_measurements' and own['actual_minutes']=='15.00' and own['comparable_tasks']==0
    user['roles']=['head']
    assert c.get('/effort/report').json()['comparable_tasks']==1


def test_final_boundary_void_and_corrected_measurement(effort):
    c,_,_=effort;baseline(c)
    final=measure(c,final_for_task=True)
    assert c.post('/effort/measurements',json=body(operation='late')).status_code==422
    assert c.post(f"/effort/measurements/{final['id']}/void",json={'version':2,'reason':'Incorrect timer'}).status_code==409
    assert c.post(f"/effort/measurements/{final['id']}/void",json={'version':1,'reason':'Incorrect timer'}).status_code==200
    measure(c,operation='corrected',minutes='70',final_for_task=True)
    result=c.get('/effort/report').json()
    assert result['actual_minutes']=='70.00' and result['difference_minutes']=='-10.00'


def test_permissions_assignment_tenant_and_stale_task(effort):
    c,engine,user=effort
    assert c.post('/effort/measurements',json=body(task_id='foreign')).status_code==404
    assert c.post('/effort/measurements',json=body(task_version=2)).status_code==409
    user['roles']=['designer']
    assert c.post('/effort/measurements',json=body()).status_code==403
    user['roles']=['buyer']
    assert c.post('/effort/baselines',json={'type_code':'manual'}).status_code in (403,422)
    with Session(engine) as db:
        db.add(Employee(id='assigned',tenant_id='one',name='Assigned worker',subject='another',roles=['buyer'],active=True))
        db.get(Task,'task').assignee_id='assigned';db.commit()
    assert c.post('/effort/measurements',json=body()).status_code==403
    user['roles']=['head'];row=measure(c)
    user['roles']=['buyer'];user['id']='another'
    assert c.post(f"/effort/measurements/{row['id']}/void",json={'version':1,'reason':'Other actor'}).status_code==403
    user['tenant_id']='two';user['roles']=['head']
    assert c.get('/effort/report').json()['actual_minutes']=='0.00'
    assert c.post(f"/effort/measurements/{row['id']}/void",json={'version':1,'reason':'Other tenant'}).status_code==404


@pytest.mark.parametrize('changes',[{'minutes':'0'},{'minutes':'1440.01'},
    {'worked_on_offset':1},
    {'worked_on_offset':-4},{'source_note':'   '}])
def test_invalid_measurements_cannot_pollute_actuals(effort,changes):
    # Resolve relative dates at execution, including suites crossing UTC midnight.
    changes=dict(changes)
    if 'worked_on_offset' in changes:
        changes['worked_on']=(now().date()+timedelta(days=changes.pop('worked_on_offset'))).isoformat()
    c,_,_=effort
    assert c.post('/effort/measurements',json=body(**changes)).status_code==422
    assert c.get('/effort/report').json()['actual_minutes']=='0.00'
