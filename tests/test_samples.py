import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task, SKU
from apps.api.sample_models import SupplierSample
from apps.api.security import actor, ROLES
from test_api import client, login
from test_workspace import sku


def request_body(client, **extra):
    product = sku(client)
    supplier = client.post('/suppliers',json={'name':'Образцы поставщик','country':'Россия'}).json()
    return {'supplier_id':supplier['id'],'sku_id':product['id'],'quantity':2,'due_on':'2030-01-01',
            'criteria':['Упаковка','Комплектность'],'request_key':'unique-sample-key','note':'Внутренний запрос',**extra}


def step(client,sample,action,**extra):
    return client.patch('/samples/'+sample['id']+'/progress',json={'version':sample['version'],'action':action,**extra})


def evaluation(sample,**extra):
    return {'version':sample['version'],'reason':'Соответствует спецификации',
            'scores':[{'criterion':c,'score':4,'comment':'Проверено вручную'} for c in sample['criteria']],**extra}


def test_sample_workflow_frozen_checklist_tasks_idempotency_and_roles(client):
    login(client);body=request_body(client)
    initial_stock=next(s['stock'] for s in client.get('/catalog').json() if s['id']==body['sku_id'])
    created=client.post('/samples',json=body)
    assert created.status_code==201,created.text
    s=created.json();assert s['criteria']==body['criteria']
    repeated=client.post('/samples',json=body)
    assert repeated.status_code==200 and repeated.json()['id']==s['id']
    assert client.post('/samples',json={**body,'quantity':3}).status_code==409
    tasks=lambda:[t for t in client.get('/tasks').json() if t['object_ref']==s['id']]
    assert len(tasks())==1
    login(client,'product_manager')
    assert step(client,s,'shipped',tracking='TRACK123').status_code==403
    login(client,'buyer')
    assert step(client,s,'received').status_code==422
    assert step(client,s,'shipped',tracking='  ').status_code==422
    s=step(client,s,'shipped',tracking='TRACK123').json()
    assert step(client,{**s,'version':1},'received').status_code==409
    s=step(client,s,'received').json()
    bad=evaluation(s,scores=[{'criterion':'Замена критерия','score':5,'comment':'Хорошо'}])
    assert client.post('/samples/'+s['id']+'/evaluation',json=bad).status_code==422
    s=client.post('/samples/'+s['id']+'/evaluation',json=evaluation(s)).json()
    assert client.post('/samples/'+s['id']+'/decision',json={'version':s['version'],'action':'accepted','reason':'Подходит'}).status_code==403
    login(client,'product_manager')
    final=client.post('/samples/'+s['id']+'/decision',json={'version':s['version'],'action':'accepted','reason':'Подходит ассортименту'})
    assert final.status_code==200,final.text
    assert final.json()['status']=='accepted' and len(final.json()['history'])==5
    login(client)
    assert len(tasks())==4 and all(t['status']=='done' for t in tasks())
    assert client.post('/samples/'+s['id']+'/decision',json={'version':5,'action':'rejected','reason':'Другой итог'}).status_code==422
    assert next(s['stock'] for s in client.get('/catalog').json() if s['id']==body['sku_id'])==initial_stock


@pytest.mark.parametrize('role',list(ROLES))
def test_samples_permissions(client,role):
    login(client);body=request_body(client)
    login(client,role)
    allowed=role in {'buyer','product_manager','head','admin'}
    assert client.get('/samples').status_code==(200 if allowed else 403)
    assert client.post('/samples',json=body).status_code==(201 if allowed else 403)


def test_sample_assignment_boundary_and_tenant_isolation(client):
    login(client);body=request_body(client)
    person=client.post('/employees',json={'name':'Другой закупщик','roles':['buyer'],'subject':'demo:other'}).json()
    login(client,'buyer')
    assert client.post('/samples',json={**body,'assignee_id':person['id']}).status_code==403
    login(client)
    created=client.post('/samples',json={**body,'assignee_id':person['id']})
    assert created.status_code==201,created.text
    s=created.json()
    login(client,'buyer');assert step(client,s,'shipped',tracking='Manual').status_code==403
    assert client.put('/samples/'+s['id']+'/assignment',json={'version':1,'assignee_id':None}).status_code==403
    login(client)
    changed=client.put('/samples/'+s['id']+'/assignment',json={'version':1,'assignee_id':None})
    assert changed.status_code==200,changed.text
    s=changed.json()
    assert s['version']==2 and s['assignee_id'] is None
    assert client.put('/samples/'+s['id']+'/assignment',json={'version':1,'assignee_id':person['id']}).status_code==409
    task=next(t for t in client.get('/tasks').json() if t['object_ref']==s['id'])
    assert task['assignee_id'] is None and task['version']==2
    app.dependency_overrides[actor]=lambda:{'id':'other','roles':['head'],'tenant_id':'another','demo':False}
    assert client.get('/samples').json()==[]
    assert step(client,s,'shipped',tracking='Manual').status_code==404
    assert client.post('/samples',json=body).status_code==404
    app.dependency_overrides.clear()


def test_samples_validation_and_transaction_rollback(client):
    login(client);body=request_body(client)
    for extra in [{'criteria':['Упаковка',' упаковка ']},{'criteria':['  ']},{'due_on':'2000-01-01'},{'quantity':0}]:
        assert client.post('/samples',json={**body,**extra}).status_code==422
    with Session(app.state.engine) as db:
        assert list(db.scalars(select(SupplierSample)))==[]
        assert not list(db.scalars(select(Task).where(Task.source=='sample_action')))
    s=client.post('/samples',json=body).json()
    s=step(client,s,'shipped',tracking='MANUAL').json();s=step(client,s,'received').json()
    r=client.post('/samples/'+s['id']+'/evaluation',json=evaluation(s,reason='   '))
    assert r.status_code==422
    current=client.get('/samples').json()[0]
    assert current['version']==3 and current['status']=='received' and current['evaluation']=={}
    assert len([t for t in client.get('/tasks').json() if t['source']=='sample_action' and t['status']=='open'])==1
