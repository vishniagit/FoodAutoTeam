from datetime import datetime, timedelta, timezone
import json
import os
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session
from apps.api.models import Base, Task
from apps.api.workspace_models import Employee
from apps.api.domains import employee_options as domain
from apps.api.domains.team import router as team_router
from apps.api.security import actor

AT=datetime(2030,1,1,10,tzinfo=timezone.utc)
MANAGER={'id':'actor','tenant_id':'one','roles':['head']}
FIELDS={'id','name','roles','active','version','is_self','selectable'}


def app(engine,user):
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.include_router(team_router)
    app.dependency_overrides[actor]=lambda:user
    return TestClient(app)


def seed(engine):
    with Session(engine) as db:
        db.add_all([Employee(id=f'emp-{i:04d}',tenant_id='one',name=f'Сотрудник {i:04d}',roles=['buyer','head'],active=True,
            subject='actor' if i==0 else f'private-subject-{i}',created_at=AT-timedelta(minutes=1)) for i in range(1002)])
        db.add(Employee(id='inactive',tenant_id='one',name='Неактивный',roles=['buyer'],subject='inactive-subject',active=False,created_at=AT))
        db.add(Employee(id='other-role',tenant_id='one',name='Дизайнер',roles=['designer'],subject='other-subject',active=True,created_at=AT))
        db.add(Employee(id='unlinked',tenant_id='one',name='demo:buyer',roles=['buyer'],subject=None,active=True,created_at=AT))
        db.add(Employee(id='literal',tenant_id='one',name='Юлия 100%_ Литерал',roles=['buyer'],subject='literal-subject',active=True,created_at=AT))
        db.add(Employee(id='lookalike',tenant_id='one',name='Юлия 100XX Литерал',roles=['buyer'],subject='lookalike-subject',active=True,created_at=AT))
        db.add(Employee(id='foreign',tenant_id='two',name='Foreign private',roles=['buyer'],subject='foreign-subject',active=True,created_at=AT))
        db.add(Task(id='task',tenant_id='one',title='Test task',role='buyer',status='open',due_at=AT))
        db.commit()


@pytest.fixture
def source(tmp_path,monkeypatch):
    monkeypatch.setattr(domain,'now',lambda:AT)
    engine=create_engine('sqlite:///'+str(tmp_path/'employees.db'))
    Base.metadata.create_all(engine);seed(engine)
    yield engine
    engine.dispose()


def test_default_bounded_page_minimal_fields_no_subject_or_task_load_sql(source):
    sql=[]
    def record(_c,_x,s,*_):sql.append(s)
    event.listen(source,'before_cursor_execute',record)
    response=app(source,MANAGER).get('/employee-options?role=buyer')
    event.remove(source,'before_cursor_execute',record)
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    body=response.json();assert len(body['items'])==25 and body['limit']==25 and body['has_more']
    assert body['scope']=='eligible_team' and body['cursor_signed'] is False
    assert all(set(item)==FIELDS and item['selectable'] for item in body['items'])
    assert not any('tasks' in statement.lower() for statement in sql)
    assert 'private-subject' not in json.dumps(body)
    assert all('employees.subject,' not in statement for statement in sql)


def test_over_1001_choices_all_reachable_and_exact_offpage_selection(source):
    client=app(source,MANAGER); seen=[];cursor=None
    while True:
        response=client.get('/employee-options',params={'role':'buyer','limit':25,**({'cursor':cursor} if cursor else {})})
        assert response.status_code==200,response.text
        data=response.json();seen.extend(item['id'] for item in data['items'])
        if not data['has_more']:break
        cursor=data['next_cursor']
    assert len(seen)==len(set(seen))==1005
    assert 'emp-0000' in seen and 'foreign' not in seen and 'inactive' not in seen and 'other-role' not in seen
    exact=client.get('/employee-options/emp-0000?role=buyer')
    assert exact.status_code==200 and exact.json()['is_self'] and exact.json()['selectable']
    assert exact.headers['cache-control']=='no-store'
    assert set(exact.json())==FIELDS


@pytest.mark.parametrize('role',['buyer','product_manager','viewer','admin','head'])
def test_nonmanager_scope_own_subject_and_actor_current_role(source,role):
    user={**MANAGER,'roles':[role]};body=app(source,user).get('/employee-options?role=buyer').json()
    if role in ('head','admin'):assert len(body['items'])==25
    elif role=='buyer':assert [row['id'] for row in body['items']]==['emp-0000'] and body['scope']=='eligible_self'
    else:assert body['items']==[]


def test_unlinked_demo_label_never_claims_self(source):
    user={**MANAGER,'id':'demo:buyer','roles':['buyer']}
    client=app(source,user)
    assert client.get('/employee-options?role=buyer').json()['items']==[]
    assert client.get('/employee-options/unlinked?role=buyer').status_code==404


def test_exact_inactive_or_changed_role_remains_readable_for_manager_and_own_only(source):
    client=app(source,MANAGER)
    assert client.get('/employee-options/inactive?role=buyer').json()['selectable'] is False
    assert client.get('/employee-options/other-role?role=buyer').json()['selectable'] is False
    user={**MANAGER,'roles':['buyer']};selfclient=app(source,user)
    assert selfclient.get('/employee-options/emp-0001?role=buyer').status_code==404
    with Session(source) as db:db.get(Employee,'emp-0000').active=False;db.commit()
    value=selfclient.get('/employee-options/emp-0000?role=buyer').json()
    assert value['is_self'] and value['active'] is False and value['selectable'] is False
    assert selfclient.get('/employee-options?role=buyer').json()['items']==[]


@pytest.mark.parametrize('path',['/employee-options/foreign?role=buyer','/employee-options/nonexistent?role=buyer'])
def test_foreign_and_unknown_exact_same_404_without_metadata(source,path):
    response=app(source,MANAGER).get(path)
    assert response.status_code==404 and response.json()=={'detail':'Сотрудник недоступен'}


@pytest.mark.parametrize('change',['task_role','search','actor','tenant','actor_roles'])
def test_cursor_bound_to_roles_permissions_actor_tenant_and_search(source,change):
    user={**MANAGER};client=app(source,user)
    first=client.get('/employee-options?role=buyer&limit=1').json();params={'role':'buyer','cursor':first['next_cursor']}
    if change=='task_role':params['role']='head'
    elif change=='search':params['q']='Сотрудник'
    elif change=='actor':user['id']='different-actor'
    elif change=='tenant':user['tenant_id']='two'
    elif change=='actor_roles':user['roles']=['buyer']
    assert client.get('/employee-options',params=params).status_code==422


@pytest.mark.parametrize('bad', ['', 'unknown', 'BUYER', ' buyer '])
def test_invalid_task_role_rejected(source,bad):
    assert app(source,MANAGER).get('/employee-options',params={'role':bad}).status_code==422


def test_viewer_task_role_is_valid_queue_but_no_employee_profile_can_offer_it(source):
    client=app(source,MANAGER)
    assert client.get('/employee-options?role=viewer').json()['items']==[]
    assert client.get('/employee-options/emp-0000?role=viewer').json()['selectable'] is False


@pytest.mark.parametrize('params',[{}, {'role':'buyer','limit':101},{'role':'buyer','limit':0},{'role':'buyer','q':'   '},{'role':'buyer','q':'x'*121},{'role':'buyer','cursor':'invalid'}])
def test_request_limits_and_missing_role(source,params):
    assert app(source,MANAGER).get('/employee-options',params=params).status_code==422


def test_literal_wildcards_cyrillic_case_search_no_storage_mutation(source):
    client=app(source,MANAGER)
    data=client.get('/employee-options',params={'role':'buyer','q':'юЛИЯ 100%_'}).json()
    assert [item['id'] for item in data['items']]==['literal']
    with Session(source) as db:assert db.get(Employee,'literal').name=='Юлия 100%_ Литерал'


@pytest.mark.parametrize('roles',[None,'buyer',{'buyer':True},[],['buyer']*10,['buyer','buyer'],['buyer','unknown'],['buyer',None],['buyer',1],['buyer',{'nested':'buyer'}],['viewer']])
def test_persisted_invalid_role_shape_never_selectable_or_causes_500(source,roles):
    with Session(source) as db:db.get(Employee,'emp-0000').roles=roles;db.commit()
    client=app(source,MANAGER)
    page=client.get('/employee-options',params={'role':'buyer','q':'Сотрудник 0000'})
    assert page.status_code==200 and page.json()['items']==[]
    exact=client.get('/employee-options/emp-0000?role=buyer')
    assert exact.status_code==200 and exact.json()['roles']==[] and exact.json()['selectable'] is False


def test_deactivation_or_changed_employee_role_between_lookup_and_assignment_rechecked(source):
    client=app(source,MANAGER)
    assert client.get('/employee-options/emp-0000?role=buyer').json()['selectable']
    with Session(source) as db:db.get(Employee,'emp-0000').roles=['designer'];db.commit()
    assert client.put('/tasks/task/assignment',json={'version':1,'employee_id':'emp-0000'}).status_code==422
    with Session(source) as db:assert db.get(Task,'task').assignee_id is None and db.get(Task,'task').version==1
    with Session(source) as db:db.get(Employee,'emp-0000').roles=['buyer'];db.get(Employee,'emp-0000').active=False;db.commit()
    assert client.put('/tasks/task/assignment',json={'version':1,'employee_id':'emp-0000'}).status_code==422


def test_existing_task_cas_and_nonmanager_other_assignment_not_bypassed(source):
    client=app(source,MANAGER)
    assert client.put('/tasks/task/assignment',json={'version':2,'employee_id':'emp-0000'}).status_code==409
    user={**MANAGER,'roles':['buyer']}
    assert app(source,user).put('/tasks/task/assignment',json={'version':1,'employee_id':'emp-0001'}).status_code==403


def test_current_role_change_after_bookmark_is_filtered_not_historical_eligibility(source):
    client=app(source,MANAGER)
    first=client.get('/employee-options?role=buyer&limit=1').json()
    with Session(source) as db:db.get(Employee,'emp-0000').roles=['designer'];db.commit()
    assert client.get('/employee-options',params={'role':'buyer','q':'Сотрудник 0000'}).json()['items']==[]
    assert client.get('/employee-options/emp-0000?role=buyer').json()['selectable'] is False
    assert client.get('/employee-options',params={'role':'buyer','cursor':first['next_cursor'],'limit':100}).status_code==200


def test_postgresql_json_role_shape_filters_and_literal_search(tmp_path,monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='employee_options_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    monkeypatch.setattr(domain,'now',lambda:AT)
    try:
        Base.metadata.create_all(engine);seed(engine)
        client=app(engine,MANAGER)
        assert client.get('/employee-options?role=buyer').status_code==200
        for roles in (None,'buyer',{'buyer':True},['buyer',None],['buyer',1],['buyer',{'nested':'buyer'}],['buyer','buyer']):
            with Session(engine) as db:db.get(Employee,'emp-0000').roles=roles;db.commit()
            response=client.get('/employee-options',params={'role':'buyer','q':'Сотрудник 0000'})
            assert response.status_code==200,response.text
            assert response.json()['items']==[]
        assert [row['id'] for row in client.get('/employee-options',params={'role':'buyer','q':'юлия 100%_'}).json()['items']]==['literal']
    finally:
        engine.dispose()
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_all_nine_working_roles_including_head_admin_preserved(source):
    roles=list(domain.WORKING_ROLES)
    with Session(source) as db:
        db.add(Employee(id='all-roles',tenant_id='one',name='All roles',roles=roles,active=True,subject='all-role-subject',created_at=AT));db.commit()
    client=app(source,MANAGER)
    for role in ('head','admin'):
        value=client.get('/employee-options/all-roles',params={'role':role}).json()
        assert value['selectable'] and value['roles']==sorted(roles)
        assert any(row['id']=='all-roles' for row in client.get('/employee-options',params={'role':role,'q':'All roles'}).json()['items'])


def test_missing_team_read_denies_page_and_exact_without_metadata(source):
    client=app(source,{**MANAGER,'roles':[]})
    assert client.get('/employee-options?role=buyer').status_code==403
    assert client.get('/employee-options/emp-0000?role=buyer').status_code==403
