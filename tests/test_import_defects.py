import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api import calendar_models  # noqa: F401
from apps.api.defect_models import DataDefect, DataDefectDecision
from apps.api.domains import import_defects, sku_matrix
from apps.api.models import Base, SKU, Task, Audit
from apps.api.security import actor
from apps.api.workspace_models import Employee, IntegrationAccount, OutboxEvent, ProductLink
from apps.api.services import import_defects as service
from test_sku_matrix import request, row, xlsx


@pytest.fixture
def defects_api():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            SKU(id='existing',tenant_id='one',code='EX-1',name='Existing',category='A',price=500,cost=250,stock=5),
            SKU(id='foreign',tenant_id='two',code='FOREIGN',name='Foreign',category='A',price=999,cost=999,stock=1),
            IntegrationAccount(id='wb-one',tenant_id='one',system='wb',name='Cabinet',secret_ref='PRIVATE_SECRET'),
            IntegrationAccount(id='foreign-account',tenant_id='two',system='wb',name='Cabinet',secret_ref='FOREIGN_SECRET'),
            Employee(id='self',tenant_id='one',name='Self',subject='pm',roles=['product_manager'],active=True),
            Employee(id='other',tenant_id='one',name='Other',subject='other',roles=['product_manager'],active=True),
            Employee(id='buyer',tenant_id='one',name='Buyer',subject='buyer',roles=['buyer'],active=True),
            Employee(id='inactive',tenant_id='one',name='Inactive',roles=['product_manager'],active=False),
            Employee(id='foreign-person',tenant_id='two',name='Foreign',subject='foreign',roles=['product_manager'],active=True),
        ]);db.commit()
    app=FastAPI();app.state.engine=engine
    app.include_router(sku_matrix.router);app.include_router(import_defects.router)
    user={'id':'head','tenant_id':'one','roles':['head'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app,raise_server_exceptions=False) as client:yield client,engine,user
    engine.dispose()


def preview_body(client,payload=None,**options):
    payload=payload or request()
    result=client.post('/sku-matrix/preview',json=payload)
    assert result.status_code==200,result.text
    return {**payload,'source_sha256':result.json()['source_sha256'],'catalog_hash':result.json()['catalog_hash'],**options}


def counts(engine):
    with Session(engine) as db:return {model.__tablename__:db.scalar(select(func.count()).select_from(model))
        for model in (DataDefect,DataDefectDecision,Task,Audit,OutboxEvent)}


def record(client,body):
    response=client.post('/import-defects/record-preview',json=body)
    assert response.status_code==200,response.text
    return response.json()


def test_explicit_registration_atomic_task_repeat_and_no_private_snapshots(defects_api):
    client,engine,_=defects_api
    source=row();source[1]='PRIVATE_ROW_NAME';source[3]='12345,67';source[4]='7654,32'
    body=preview_body(client,request(xlsx([source])))
    assert all(value==0 for value in counts(engine).values())
    result=record(client,body)
    assert result['created']==1 and result['record_count']==1
    initial=counts(engine)
    assert all(value==1 for value in initial.values())
    again=record(client,body)
    assert again['created']==0 and again['existing']==1 and counts(engine)==initial
    items=client.get('/import-defects').json()['items']
    assert items[0]['kind']=='unmatched_row' and items[0]['can_decide']
    assert items[0]['owner_role']=='product_manager'
    with Session(engine) as db:
        task=db.scalar(select(Task));assert task.source=='import_defect' and task.object_ref==items[0]['id']
        evidence=json.dumps([db.scalar(select(DataDefect)).details,db.scalar(select(Audit)).detail,db.scalar(select(OutboxEvent)).payload])
    assert not any(value in json.dumps(items)+evidence for value in ['PRIVATE_ROW_NAME','12345,67','7654,32','PRIVATE_SECRET',body['xlsx_base64']])
    assert client.get('/import-defects').headers['cache-control']=='no-store'


def test_resolution_cas_history_permanent_dedup(defects_api):
    client,engine,_=defects_api;body=preview_body(client);result=record(client,body);identity=result['defect_ids'][0]
    patch={'version':1,'status':'resolved','reason':'Исправлено в источнике'}
    changed=client.patch('/import-defects/'+identity+'/decision',json=patch)
    assert changed.status_code==200 and changed.json()['version']==2
    assert not changed.json()['can_decide']
    assert client.patch('/import-defects/'+identity+'/decision',json=patch).status_code==409
    assert record(client,body)['existing']==1
    with Session(engine) as db:
        assert db.scalar(select(Task)).status=='done'
        assert db.scalar(select(func.count()).select_from(Task))==1
    history=client.get('/import-defects/'+identity+'/decisions').json()['items']
    assert [item['action'] for item in history]==['decided','created']
    assert history[0]['reason']==patch['reason'] and history[0]['from_status']=='open'
    assert client.get('/import-defects/report').json()['states']==[{'status':'resolved','count':1}]


def test_current_catalog_and_config_hash_guard_no_partial_registration(defects_api):
    client,engine,_=defects_api;body=preview_body(client)
    with Session(engine) as db:
        sku=db.get(SKU,'existing');sku.version+=1;db.commit()
    assert client.post('/import-defects/record-preview',json=body).status_code==409
    assert all(value==0 for value in counts(engine).values())
    body=preview_body(client)
    changed={**body,'mapping':{key:value for key,value in body['mapping'].items() if key!='cost'}}
    assert client.post('/import-defects/record-preview',json=changed).status_code==409
    assert all(value==0 for value in counts(engine).values())
    changed=preview_body(client,{key:value for key,value in changed.items() if key in sku_matrix.Preview.model_fields})
    result=record(client,changed)
    assert result['created']==2  # unmatched + grouped invalid new-product fields
    assert {item['kind'] for item in client.get('/import-defects').json()['items']}=={'unmatched_row','invalid_new_product'}


def test_missing_link_only_explicit_config_no_invented_onec(defects_api):
    client,_,_=defects_api;source=row(wb='')
    record(client,preview_body(client,request(xlsx([source]))))
    items=client.get('/import-defects').json()['items']
    missing=next(item for item in items if item['kind']=='missing_configured_link')
    assert missing['details']['systems']==['wb']
    assert 'onec' not in json.dumps(items)


def test_link_conflict_and_foreign_reference_validation(defects_api):
    client,engine,_=defects_api
    with Session(engine) as db:
        db.add(SKU(id='different',tenant_id='one',code='DIFF',name='Different',category='A',price=1,cost=1,stock=1))
        db.add(ProductLink(tenant_id='one',sku_id='different',system='wb',account='wb-one',external_id='10001'));db.commit()
    record(client,preview_body(client,request(xlsx([row(code='EX-1')]))))
    assert [item['kind'] for item in client.get('/import-defects').json()['items']]==['link_conflict']
    before=counts(engine)
    with Session(engine) as db:
        link=db.scalar(select(ProductLink));link.sku_id='foreign';db.commit()
    assert client.post('/import-defects/record-preview',json=preview_body(client)).status_code==422
    assert counts(engine)==before


@pytest.mark.parametrize('employee,status',[('foreign-person',404),('inactive',422),('buyer',422)])
def test_employee_tenant_active_role_validation(defects_api,employee,status):
    client,engine,_=defects_api
    assert client.post('/import-defects/record-preview',json=preview_body(client,assignee_id=employee)).status_code==status
    assert all(value==0 for value in counts(engine).values())


def test_assignment_permissions_and_actual_task_owner(defects_api):
    client,engine,user=defects_api;user.update(id='pm',roles=['product_manager'])
    assert client.post('/import-defects/record-preview',json=preview_body(client,assignee_id='other')).status_code==403
    assert client.post('/import-defects/record-preview',json=preview_body(client,owner_role='buyer')).status_code==403
    result=record(client,preview_body(client,assignee_id='self'));identity=result['defect_ids'][0]
    options=client.get('/import-defects/options').json()
    assert [item['id'] for item in options['employees']]==['self'] and not options['can_assign_other']
    user.update(id='head',roles=['head'])
    assignment={'version':1,'owner_role':'product_manager','assignee_id':'other','reason':'Назначено другому исполнителю'}
    assert client.patch('/import-defects/'+identity+'/assignment',json=assignment).status_code==200
    assert client.patch('/import-defects/'+identity+'/assignment',json=assignment).status_code==409
    user.update(id='pm',roles=['product_manager'])
    assert not client.get('/import-defects').json()['items'][0]['can_decide']
    assert client.patch('/import-defects/'+identity+'/decision',json={'version':2,'status':'dismissed','reason':'Проверено вручную'}).status_code==403
    with Session(engine) as db:assert db.scalar(select(Task)).assignee_id=='other'


def test_readonly_roles_and_tenant_scoped_counts_history_cursor(defects_api):
    client,_,user=defects_api;body=preview_body(client);identity=record(client,body)['defect_ids'][0]
    user.update(id='viewer',roles=['viewer'])
    assert client.get('/import-defects').status_code==200
    assert client.post('/import-defects/record-preview',json=body).status_code==403
    assert client.patch('/import-defects/'+identity+'/decision',json={'version':1,'status':'resolved','reason':'Проверено'}).status_code==403
    user.update(id='head',roles=['head'],tenant_id='two')
    assert client.get('/import-defects').json()['items']==[]
    assert client.get('/import-defects/report').json()['total']==0
    assert client.get('/import-defects/'+identity+'/decisions').status_code==404


def test_all_effects_roll_back_when_audit_fails(defects_api,monkeypatch):
    client,engine,_=defects_api;body=preview_body(client)
    def fail(*args):raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(service,'log',fail)
    assert client.post('/import-defects/record-preview',json=body).status_code==500
    assert all(value==0 for value in counts(engine).values())


def test_malformed_xlsx_no_queue_writes(defects_api):
    client,engine,_=defects_api;body=preview_body(client)
    assert client.post('/import-defects/record-preview',json={**body,'xlsx_base64':'aW52YWxpZA=='}).status_code==422
    assert all(value==0 for value in counts(engine).values())


def test_decisions_orm_append_only(defects_api):
    client,engine,_=defects_api;record(client,preview_body(client))
    with Session(engine) as db:
        entry=db.scalar(select(DataDefectDecision));entry.reason='replacement'
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback();db.delete(entry)
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback()


def test_new_config_distinct_source_fingerprint_and_pagination(defects_api):
    client,_,_=defects_api
    record(client,preview_body(client))
    payload=request();payload['links']=[]
    record(client,preview_body(client,payload))
    first=client.get('/import-defects?limit=1').json()
    assert first['has_more'] and len(first['items'])==1
    second=client.get('/import-defects',params={'limit':1,'cursor':first['next_cursor']}).json()
    assert second['items'][0]['id']!=first['items'][0]['id']
    assert client.get('/import-defects',params={'limit':1,'cursor':first['next_cursor'],'status':'resolved'}).status_code==422
    assert client.get('/import-defects/report').json()['total']==2


def test_missing_code_requires_explicit_code_mapping(defects_api):
    client,_,_=defects_api
    record(client,preview_body(client,request(xlsx([row(code='')]))))
    missing=[item for item in client.get('/import-defects').json()['items'] if item['kind']=='missing_code']
    assert len(missing)==1 and missing[0]['details']['fields']==['code']
    payload=request(xlsx([row(code='')]))
    payload['mapping']={'name':'Название'}
    record(client,preview_body(client,payload))
    assert len([item for item in client.get('/import-defects').json()['items'] if item['kind']=='missing_code'])==1


def test_multiple_ids_for_code_only_explicit_onec_account(defects_api):
    client,engine,_=defects_api
    with Session(engine) as db:
        db.add(IntegrationAccount(id='onec-one',tenant_id='one',system='onec',name='1C',secret_ref='PRIVATE'));db.commit()
    payload=request(xlsx([row(code='EX-1',wb='guid-one'),row(code='EX-1',wb='guid-two')]))
    payload['links']=[{'system':'onec','account_id':'onec-one','column':'WB ID'}]
    record(client,preview_body(client,payload))
    issues=[item for item in client.get('/import-defects').json()['items'] if item['kind']=='multiple_external_for_code']
    assert len(issues)==2 and all(item['details']['systems']==['onec'] for item in issues)
    assert 'guid-one' not in json.dumps(issues) and 'guid-two' not in json.dumps(issues)


def test_preview_never_fetches_financial_or_secret_columns(defects_api):
    client,engine,user=defects_api;user.update(id='pm',roles=['product_manager'])
    queries=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().startswith('SELECT'):queries.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        body=preview_body(client)
        record(client,body)
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert any('FROM skus' in query for query in queries)
    assert all(not any(field in query for field in ('skus.cost','skus.price','integration_accounts.secret_ref','integration_accounts.scopes')) for query in queries)


def test_live_task_assignment_drives_display_acl_and_decision_snapshot(defects_api):
    client,engine,user=defects_api
    result=record(client,preview_body(client,assignee_id='other'))
    with Session(engine) as db:
        task=db.scalar(select(Task));task.assignee_id='self';task.version+=1;db.commit()
    user.update(id='pm',roles=['product_manager'])
    current=client.get('/import-defects').json()['items'][0]
    assert current['assignee_id']=='self' and current['can_decide']
    response=client.patch('/import-defects/'+result['defect_ids'][0]+'/decision',json={'version':1,'status':'resolved','reason':'Проверено новым исполнителем'})
    assert response.status_code==200
    with Session(engine) as db:
        defect=db.scalar(select(DataDefect));latest=db.scalar(select(DataDefectDecision).order_by(DataDefectDecision.version.desc()))
        assert defect.assignee_id==latest.assignee_id=='self'


@pytest.mark.parametrize('endpoint',['decision','assignment'])
def test_concurrent_generic_task_assignment_cas_rolls_back_queue_change(defects_api,monkeypatch,endpoint):
    client,engine,_=defects_api;identity=record(client,preview_body(client))['defect_ids'][0]
    original=service.task_for_write
    def competing_assignment(db,user,row):
        task=original(db,user,row)
        # Another committed transaction changes the actual task after it was read.
        with Session(engine) as other:
            competing=other.get(Task,task.id);competing.assignee_id='other';competing.version+=1;other.commit()
        return task
    monkeypatch.setattr(service,'task_for_write',competing_assignment)
    body={'version':1,'reason':'Ручная проверка','status':'resolved'} if endpoint=='decision' else {'version':1,'reason':'Назначение','owner_role':'product_manager','assignee_id':'self'}
    response=client.patch('/import-defects/'+identity+'/'+endpoint,json=body)
    assert response.status_code==409
    with Session(engine) as db:
        defect=db.get(DataDefect,identity);task=db.get(Task,defect.task_id)
        assert defect.version==1 and defect.status=='open' and defect.assignee_id is None
        assert task.assignee_id=='other' and task.version==2
        assert db.scalar(select(func.count()).select_from(DataDefectDecision))==1


def test_waiting_completion_requires_existing_approval_permission(defects_api):
    client,engine,user=defects_api;identity=record(client,preview_body(client))['defect_ids'][0]
    with Session(engine) as db:
        task=db.scalar(select(Task));task.status='waiting';task.version+=1;db.commit()
    user.update(id='pm',roles=['product_manager'])
    response=client.patch('/import-defects/'+identity+'/decision',json={'version':1,'status':'resolved','reason':'Проверено'})
    assert response.status_code==403
    user.update(id='head',roles=['head'])
    assert client.patch('/import-defects/'+identity+'/decision',json={'version':1,'status':'resolved','reason':'Согласовано'}).status_code==200


def test_closed_task_cannot_be_reassigned_but_defect_needs_explicit_decision(defects_api):
    client,engine,_=defects_api;identity=record(client,preview_body(client))['defect_ids'][0]
    with Session(engine) as db:
        task=db.scalar(select(Task));task.status='done';task.version+=1;db.commit()
    item=client.get('/import-defects').json()['items'][0]
    assert item['status']=='open' and item['can_decide'] and not item['can_assign']
    assert client.patch('/import-defects/'+identity+'/assignment',json={'version':1,'owner_role':'product_manager','assignee_id':'self','reason':'Новое назначение'}).status_code==409
    assert client.patch('/import-defects/'+identity+'/decision',json={'version':1,'status':'dismissed','reason':'Не является дефектом'}).status_code==200
