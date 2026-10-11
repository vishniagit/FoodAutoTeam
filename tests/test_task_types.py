from datetime import timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, Task, now
from apps.api.workspace_models import Employee
from apps.api.security import actor, ROLES
from apps.api.domains.task_types import CATALOG, SPECS
from test_api import client, login


def make(client,code='stock_low',**body):
    return client.post('/task-types/'+code+'/create',json=body)


def test_registry_integrity_and_honest_local_defaults(client):
    assert len(CATALOG)==len(SPECS)==27
    for code,spec in CATALOG.items():
        assert spec['code']==code and spec['role'] in ROLES
        assert spec['bpmn_link'] is None and spec['requires_team_validation']
        assert 0<spec['calendar_sla_minutes']<=525600
        assert len({item['key'] for item in spec['checklist']})==len(spec['checklist'])
        assert all(item['label'] for item in spec['checklist'])
    assert client.get('/task-types').status_code==401
    login(client)
    response=client.get('/task-types')
    assert response.headers['cache-control']=='no-store'
    assert response.json()['bpmn_available'] is False
    assert response.json()['manual_copies_autoclose'] is False
    assert len(response.json()['rows'])==27
    assert make(client,'unknown').status_code==404


@pytest.mark.parametrize('role',ROLES)
def test_catalogue_permissions_match_roles(client,role):
    login(client,role)
    rows=client.get('/task-types').json()['rows']
    if role in {'head','admin','viewer'}: assert len(rows)==27
    else: assert all(row['role']==role for row in rows)
    response=make(client)
    assert response.status_code==(201 if role in {'head','admin','buyer'} else 403)
    if role=='viewer': assert make(client,'stock_low',title='Проверочная задача').status_code==403


def test_manual_task_preserves_checklist_and_calendar_deadline(client,monkeypatch):
    login(client,'buyer')
    instant=now();monkeypatch.setattr('apps.api.domains.task_types.now',lambda:instant)
    response=make(client,title='  Проверить остаток товара  ',due_minutes=60)
    assert response.status_code==201,response.text
    task=response.json()
    assert task['title']=='Проверить остаток товара' and task['source']=='manual'
    assert task['type_code']=='stock_low' and task['object_ref'] is None
    assert task['checklist']==[{**entry,'done':False} for entry in CATALOG['stock_low']['checklist']]
    with Session(app.state.engine) as db:
        stored=db.get(Task,task['id'])
        assert stored.due_at.replace(tzinfo=instant.tzinfo)==instant+timedelta(minutes=60)
    assert client.post('/automation/run').status_code==403
    login(client)
    assert client.post('/automation/run').status_code==200
    assert next(t for t in client.get('/task-types/tasks').json() if t['id']==task['id'])['status']=='open'
    assert any(a['action']=='task.created_from_template' for a in client.get('/audit').json())
    for values in [{'title':'   '},{'due_minutes':0},{'due_minutes':525601}]: assert make(client,**values).status_code==422


def test_assignment_validation_and_self_policy(client):
    with Session(app.state.engine) as db:
        for identity,tenant,roles,active,subject in [('own','demo',['buyer'],True,'buyer-user'),('colleague','demo',['buyer'],True,'someone'),('foreign','other',['buyer'],True,'buyer-user'),('inactive','demo',['buyer'],False,'inactive-user'),('wrong','demo',['designer'],True,'designer-user')]:
            db.add(Employee(id=identity,tenant_id=tenant,name=identity,roles=roles,active=active,subject=subject))
        db.commit()
    app.dependency_overrides[actor]=lambda:{'id':'buyer-user','tenant_id':'demo','roles':['buyer'],'demo':False}
    assert make(client,assignee_id='own').status_code==201
    assert make(client,assignee_id='colleague').status_code==403
    assert make(client,assignee_id='foreign').status_code==404
    assert make(client,assignee_id='inactive').status_code==422
    assert make(client,assignee_id='wrong').status_code==422
    app.dependency_overrides.clear();login(client)
    assert make(client,assignee_id='colleague').status_code==201


def test_checklist_version_validation_permissions_and_terminal_state(client):
    login(client,'buyer');task=make(client).json();url='/task-types/tasks/'+task['id']+'/checklist'
    response=client.put(url,json={'version':1,'done_keys':['item_1']})
    assert response.status_code==200,response.text
    task=response.json();assert task['version']==2 and task['checklist'][0]['done'] and task['status']=='open'
    assert client.put(url,json={'version':1,'done_keys':[]}).status_code==409
    assert client.put(url,json={'version':2,'done_keys':['unknown']}).status_code==422
    assert client.put(url,json={'version':2,'done_keys':['item_1','item_1']}).status_code==422
    assert client.put(url,json={'version':2,'done_keys':[]}).json()['checklist'][0]['done'] is False
    login(client,'designer');assert client.put(url,json={'version':3,'done_keys':[]}).status_code==403
    assert all(t['id']!=task['id'] for t in client.get('/task-types/tasks').json())
    login(client,'viewer');assert client.put(url,json={'version':3,'done_keys':[]}).status_code==403
    login(client,'head')
    assert client.patch('/tasks/'+task['id'],json={'version':3,'status':'cancelled'}).status_code==200
    assert client.put(url,json={'version':4,'done_keys':[]}).status_code==422
    manual=client.post('/tasks',json={'title':'Обычная задача','role':'buyer'}).json()
    assert client.put('/task-types/tasks/'+manual['id']+'/checklist',json={'version':1,'done_keys':[]}).status_code==422


def test_tenant_isolation_and_assigned_checklist(client):
    login(client);task=make(client).json()
    with Session(app.state.engine) as db:
        employee=Employee(id='assigned',tenant_id='demo',name='Коллега',roles=['buyer'],active=True,subject='colleague')
        db.add(employee);db.flush();db.get(Task,task['id']).assignee_id=employee.id;db.commit()
    login(client,'buyer')
    url='/task-types/tasks/'+task['id']+'/checklist'
    assert client.put(url,json={'version':1,'done_keys':[]}).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'other','roles':['head'],'demo':False}
    assert client.get('/task-types/tasks').json()==[]
    assert client.put(url,json={'version':1,'done_keys':[]}).status_code==404
    foreign=make(client).json()
    app.dependency_overrides.clear();login(client)
    assert all(t['id']!=foreign['id'] for t in client.get('/task-types/tasks').json())
    with Session(app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.tenant_id=='other',Audit.action=='task.created_from_template')) is not None

def test_checklist_snapshot_labels_are_not_replaced_by_new_catalogue(client,monkeypatch):
    login(client);task=make(client).json()
    old=task['checklist'][0]['label']
    changed={**CATALOG['stock_low'],'checklist':[{'key':'new_item','label':'Новая версия шаблона'}]}
    monkeypatch.setitem(CATALOG,'stock_low',changed)
    response=client.put('/task-types/tasks/'+task['id']+'/checklist',json={'version':1,'done_keys':['item_1']})
    assert response.status_code==200,response.text
    assert response.json()['checklist'][0]['label']==old
    assert response.json()['checklist'][0]['done'] is True
    assert client.put('/task-types/tasks/'+task['id']+'/checklist',json={'version':2,'done_keys':['new_item']}).status_code==422
