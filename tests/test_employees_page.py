import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, event, select, func, text
from sqlalchemy.orm import Session
from apps.api.domains import employees_page as domain
from apps.api.workspace_models import Employee
from apps.api.models import Base, Task, Audit
from apps.api.security import ROLES
from test_employee_options import AT, MANAGER, source, seed, app as make_client


@pytest.fixture
def directory(source,monkeypatch):
    monkeypatch.setattr(domain,'now',lambda:AT)
    with Session(source) as db:
        for identity,role,status,tenant in [('buyer-open','buyer','open','one'),('buyer-waiting','buyer','waiting','one'),('finance-open','finance','open','one'),('closed','buyer','done','one'),('cancelled','buyer','cancelled','one'),('foreign-task','buyer','open','two')]:
            db.add(Task(id=identity,tenant_id=tenant,title=identity,role=role,status=status,assignee_id='emp-0000',due_at=AT))
        db.commit()
    return source


def client(engine,user=MANAGER):
    result=make_client(engine,user);result.app.include_router(domain.router);return result


def test_default_all_inactive_and_page_bounded_no_full_task_rows(directory):
    sql=[]
    def record(_c,_x,s,*_):sql.append(s)
    event.listen(directory,'before_cursor_execute',record)
    response=client(directory).get('/employees-page')
    event.remove(directory,'before_cursor_execute',record)
    assert response.status_code==200,response.text
    value=response.json()
    assert len(value['items'])==25 and value['limit']==25 and value['has_more']
    assert response.headers['cache-control']=='no-store' and value['cursor_signed'] is False
    assert any(row['id']=='inactive' and not row['active'] for row in value['items'])
    assert any('LIMIT' in statement and 'employees.id' in statement for statement in sql)
    tasksql=[statement for statement in sql if 'tasks' in statement]
    assert len(tasksql)==1 and 'tasks.assignee_id IN' in tasksql[0] and 'GROUP BY' in tasksql[0]
    assert 'tasks.title' not in tasksql[0] and 'tasks.checklist' not in tasksql[0]


def test_paginated_all_employees_over1001_exact_offpage(directory):
    api=client(directory);seen=[];cursor=None
    while True:
        data=api.get('/employees-page',params={'limit':100,**({'cursor':cursor} if cursor else {})}).json()
        seen.extend(row['id'] for row in data['items'])
        if not data['has_more']:break
        cursor=data['next_cursor']
    assert len(seen)==len(set(seen))==1007
    assert 'foreign' not in seen
    exact=api.get('/employees-page/emp-0000').json()
    assert exact['subject']=='actor' and exact['open_tasks']==3 and exact['is_self']


@pytest.mark.parametrize('roles,count',[(['buyer'],2),(['finance'],1),(['viewer'],3),(['head'],3),(['designer'],0)])
def test_workload_counts_only_actor_visible_roles_and_tenant(directory,roles,count):
    api=client(directory,{**MANAGER,'roles':roles})
    row=api.get('/employees-page/emp-0000').json()
    assert row['open_tasks']==count
    if roles!=['head']:assert 'subject' not in row
    data=api.get('/employees-page',params={'q':'Сотрудник 0000'}).json()['items']
    assert len(data)==1 and data[0]['open_tasks']==count


def test_nonmanager_sql_subject_not_selected_and_exact_no_private_id(directory):
    sql=[]
    def record(_c,_x,s,*_):sql.append(s)
    event.listen(directory,'before_cursor_execute',record)
    data=client(directory,{**MANAGER,'roles':['buyer']}).get('/employees-page/emp-0001').json()
    event.remove(directory,'before_cursor_execute',record)
    assert 'subject' not in data and data['linked'] and not data['is_self']
    assert all('employees.subject,' not in statement for statement in sql)


@pytest.mark.parametrize('params,expected',[({'active':'false'},{'inactive'}),({'active':'true','q':'Дизайнер'},{'other-role'}),({'role':'designer'},{'other-role'}),({'role':'viewer'},set()),({'q':'юлия 100%_'},{'literal'})])
def test_active_role_and_literal_name_filters(directory,params,expected):
    response=client(directory).get('/employees-page',params=params)
    assert response.status_code==200
    assert {row['id'] for row in response.json()['items']}==expected


@pytest.mark.parametrize('change',['active','role','search','tenant','actor','permissions'])
def test_cursor_scope_changes_rejected(directory,change):
    user={**MANAGER};api=client(directory,user)
    token=api.get('/employees-page?limit=1').json()['next_cursor'];params={'cursor':token}
    if change=='active':params['active']='true'
    elif change=='role':params['role']='buyer'
    elif change=='search':params['q']='Сотрудник'
    elif change=='tenant':user['tenant_id']='two'
    elif change=='actor':user['id']='other-actor'
    else:user['roles']=['buyer']
    assert api.get('/employees-page',params=params).status_code==422


@pytest.mark.parametrize('params',[{'active':'inactive'},{'role':'unknown'},{'q':' '},{'limit':101},{'limit':0},{'q':'x'*121},{'cursor':'bad-cursor'}])
def test_invalid_filters_limits(directory,params):
    assert client(directory).get('/employees-page',params=params).status_code==422


def test_report_sql_global_not_page_totals_and_task_visibility(directory):
    api=client(directory,{**MANAGER,'roles':['buyer']})
    assert len(api.get('/employees-page?active=false').json()['items'])==1
    sql=[]
    def record(_c,_x,s,*_):sql.append(s)
    event.listen(directory,'before_cursor_execute',record)
    response=api.get('/employees-page/report')
    event.remove(directory,'before_cursor_execute',record)
    assert response.status_code==200,response.text
    report=response.json()
    assert report['total']==1007 and report['active']==1006 and report['inactive']==1 and report['unlinked_active']==1
    assert report['scope']=='tenant_all_employee_profiles' and report['filters_applied'] is False
    assert report['open_tasks_visible']==3 # two assigned and original role-queue task
    buyer=next(row for row in report['roles'] if row['role']=='buyer')
    assert buyer['employee_count']==1006 and buyer['open_tasks_visible']==3
    assert next(row for row in report['roles'] if row['role']=='finance')['open_tasks_visible']==0
    assert report['invalid_role_profiles']==0
    assert len(sql)==2 and all('count(' in statement.lower() for statement in sql)
    assert not any('tasks.title' in statement or 'employees.name' in statement for statement in sql)
    assert response.headers['cache-control']=='no-store'


def test_report_empty_tenant_is_zero_not_null_and_exact_tenant_404(directory):
    api=client(directory,{**MANAGER,'tenant_id':'empty'})
    report=api.get('/employees-page/report').json()
    assert all(report[key]==0 for key in ('total','active','inactive','unlinked_active','open_tasks_visible','invalid_role_profiles'))
    assert api.get('/employees-page/emp-0000').status_code==404
    assert client(directory).get('/employees-page/foreign').status_code==404


def test_invalid_role_profile_reported_unknown_not_arbitrary_group(directory):
    with Session(directory) as db:db.get(Employee,'emp-0000').roles={'buyer':True};db.commit()
    api=client(directory)
    assert api.get('/employees-page/emp-0000').json()['roles']==[]
    assert api.get('/employees-page',params={'role':'buyer','q':'Сотрудник 0000'}).json()['items']==[]
    report=api.get('/employees-page/report').json()
    assert report['invalid_role_profiles']==1
    assert next(row for row in report['roles'] if row['role']=='buyer')['employee_count']==1005


def test_editor_exact_version_cas_release_and_self_deactivation_rules_still_server_authority(directory):
    api=client(directory)
    existing=api.get('/employees-page/emp-0001').json()
    body={key:existing[key] for key in ('name','subject','roles','active','version')}
    assert api.put('/employees/emp-0001',json={**body,'version':2}).status_code==409
    with Session(directory) as db:
        db.add(Task(id='assigned',tenant_id='one',title='Assigned',role='buyer',status='open',assignee_id='emp-0001',due_at=AT));db.commit()
    result=api.put('/employees/emp-0001',json={**body,'active':False})
    assert result.status_code==200 and result.json()['released_tasks']==1
    assert api.get('/employees-page/emp-0001').json()['active'] is False
    assert result.json()['assigned']>=1
    with Session(directory) as db:
        task=db.get(Task,'assigned')
        assert task.assignee_id not in (None,'emp-0001') and task.version==3
        recipient=db.get(Employee,task.assignee_id)
        assert recipient.active and recipient.subject and 'buyer' in recipient.roles
        history=db.scalar(select(Audit).where(Audit.action=='task.assigned',Audit.detail['id'].as_string()=='assigned'))
        assert history.detail['after']==recipient.id and history.detail['basis']=='team_roles'
    own=api.get('/employees-page/emp-0000').json()
    assert api.put('/employees/emp-0000',json={key:(False if key=='active' else own[key]) for key in ('name','subject','roles','active','version')}).status_code==422


def test_paged_reads_never_mutate_or_audit(directory):
    api=client(directory)
    with Session(directory) as db:before=db.scalar(select(func.count()).select_from(Audit))
    api.get('/employees-page');api.get('/employees-page/report');api.get('/employees-page/emp-0000')
    with Session(directory) as db:assert db.scalar(select(func.count()).select_from(Audit))==before


def test_team_sql_response_same_eight_lanes_no_full_task_loading(directory):
    from apps.api.main import team
    sql=[]
    def record(_c,_x,s,*_):sql.append(s)
    event.listen(directory,'before_cursor_execute',record)
    with Session(directory) as db:
        value=team({**MANAGER,'roles':['buyer']},db)
    event.remove(directory,'before_cursor_execute',record)
    assert [row['role'] for row in value]==[role for role in ROLES if role not in ('admin','viewer')]
    assert next(row for row in value if row['role']=='buyer')['open_tasks']==3
    assert next(row for row in value if row['role']=='finance')['open_tasks']==0
    assert len(sql)==1 and 'GROUP BY tasks.role' in sql[0] and 'tasks.title' not in sql[0]


def test_no_team_read_denies_all_routes(directory):
    api=client(directory,{**MANAGER,'roles':[]})
    for path in ('/employees-page','/employees-page/report','/employees-page/emp-0000'):assert api.get(path).status_code==403


def test_postgresql_directory_aggregate_and_invalid_roles_are_safe(monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='employees_page_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    monkeypatch.setattr(domain,'now',lambda:AT)
    try:
        Base.metadata.create_all(engine);seed(engine)
        api=client(engine)
        assert api.get('/employees-page').status_code==200
        assert api.get('/employees-page/report').json()['total']==1007
        for raw in (None,'buyer',{'buyer':True},['buyer',None],['buyer','buyer']):
            with Session(engine) as db:db.get(Employee,'emp-0000').roles=raw;db.commit()
            report=api.get('/employees-page/report')
            assert report.status_code==200,report.text
            assert report.json()['invalid_role_profiles']==1
            response=api.get('/employees-page',params={'role':'buyer','q':'Сотрудник 0000'})
            assert response.status_code==200,response.text
            assert response.json()['items']==[]
        assert [row['id'] for row in api.get('/employees-page',params={'q':'юлия 100%_'}).json()['items']]==['literal']
    finally:
        engine.dispose()
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
