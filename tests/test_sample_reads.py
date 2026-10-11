from datetime import date, datetime, timedelta, timezone
import json
import os
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from apps.api.models import Base, SKU
from apps.api.workspace_models import Supplier, Employee
from apps.api.sample_models import SupplierSample as Sample
from apps.api.domains import sample_reads as domain
from apps.api.security import actor

AT = datetime(2030, 1, 1, tzinfo=timezone.utc)
USER = {'id':'actor', 'tenant_id':'one', 'roles':['head']}


def client(engine, user=None):
    app=FastAPI(); app.state.engine=engine; app.include_router(domain.router)
    app.dependency_overrides[actor]=lambda:user or USER
    return TestClient(app)


def seed(engine):
    with Session(engine) as db:
        db.add_all([SKU(id='sku',tenant_id='one',code='SKU 100%_',name='ЮЛИЯ',category='food',stock=0,price=0,cost=999),
            SKU(id='foreign-sku',tenant_id='two',code='SECRET',name='FOREIGN_PRIVATE',category='food',stock=0,price=0,cost=0),
            Supplier(id='supplier',tenant_id='one',name='Supplier',country='RU',language='ru',lead_days=1,moq=1,pack_size=1), Supplier(id='foreign-supplier',tenant_id='two',name='FOREIGN_PRIVATE',country='RU',language='ru',lead_days=1,moq=1,pack_size=1),
            Employee(id='self',tenant_id='one',name='Self',subject='actor',roles=['buyer']),
            Employee(id='other',tenant_id='one',name='Other',subject='private-subject',roles=['buyer'])])
        history=[{'action':'requested','actor':'actor','at':AT.isoformat(),'version':index+1} for index in range(105)]
        db.add_all([Sample(id=f'sample-{index:04d}',tenant_id='one',supplier_id='supplier',sku_id='sku',
            request_key=f'key-{index}',request_hash='f'*64,quantity=1,due_on=date(2030,2,1),criteria=['Check packaging'],
            note='PRIVATE_NOTE',history=history,version=105,assignee_id='self' if index%2 else 'other',created_at=AT-timedelta(seconds=index)) for index in range(1002)])
        db.add_all([Sample(id='foreign',tenant_id='two',supplier_id='foreign-supplier',sku_id='foreign-sku',request_key='foreign-key',request_hash='f'*64,quantity=1,due_on=date(2030,2,1),criteria=['FOREIGN_PRIVATE']),
            Sample(id='broken',tenant_id='one',supplier_id='foreign-supplier',sku_id='foreign-sku',request_key='broken-key',request_hash='f'*64,quantity=1,due_on=date(2030,2,1),criteria=['Check packaging'],created_at=AT)])
        db.commit()


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(domain,'now',lambda:AT)
    engine=create_engine('sqlite:///'+str(tmp_path/'samples.db'));Base.metadata.create_all(engine);seed(engine)
    yield engine
    engine.dispose()


def test_bounded_metadata_projection_offpage_and_no_full_json(source):
    statements=[]
    event.listen(source,'before_cursor_execute',lambda conn,cursor,statement,parameters,context,executemany:statements.append(statement))
    c=client(source); response=c.get('/samples-page');body=response.json()
    assert response.status_code==200,response.text
    assert len(body['items'])==25 and body['has_more'] and response.headers['cache-control']=='no-store'
    assert not {'criteria','note','evaluation','history','request_hash','request_key','cost'} & body['items'][0].keys()
    assert 'supplier_samples.history' not in statements[0] and 'skus.cost' not in statements[0]
    all_rows=[];cursor=None
    while True:
        body=c.get('/samples-page',params={'cursor':cursor} if cursor else {}).json();all_rows+=body['items']
        if not body['has_more']:break
        cursor=body['next_cursor']
    assert len(all_rows)==len({row['id'] for row in all_rows})==1003
    exact=c.get('/sample-details/sample-1001').json()
    assert exact['note']=='PRIVATE_NOTE' and exact['history_count']==105 and 'history' not in exact
    assert exact['source_state']=='available'


def test_literal_search_and_current_assignment(source):
    c=client(source,{**USER,'roles':['buyer']})
    assert len(c.get('/samples-page?q=юлия').json()['items'])==25
    assert len(c.get('/samples-page?q=100%_').json()['items'])==25
    assert c.get('/samples-page?q=100XX').json()['items']==[]
    own=c.get('/sample-details/sample-0001').json();other=c.get('/sample-details/sample-0000').json()
    assert own['can_work'] is True and other['can_work'] is False and own['can_decide'] is False
    assert 'private-subject' not in json.dumps(other)


@pytest.mark.parametrize('path',['/sample-details/foreign','/sample-details/foreign/history-page?version=1'])
def test_tenant_and_foreign_parent_labels(source,path):
    c=client(source);assert c.get(path).status_code==404
    broken=c.get('/sample-details/broken').json()
    assert broken['parent_links_complete'] is False and broken['sku_name'] is None and broken['supplier_name'] is None
    assert not broken['can_work'] and 'FOREIGN_PRIVATE' not in json.dumps(broken)


@pytest.mark.parametrize('role',['viewer','finance','designer'])
def test_existing_read_permissions(source,role):
    c=client(source,{**USER,'roles':[role]})
    for path in ('/samples-page','/sample-details/sample-0001','/sample-details/sample-0001/history-page?version=105'):
        assert c.get(path).status_code==403


def test_cursor_bound_filters_actor_and_roles(source):
    c=client(source);token=c.get('/samples-page').json()['next_cursor']
    assert c.get('/samples-page',params={'cursor':token,'status':'requested'}).status_code==422
    assert client(source,{**USER,'id':'other'}).get('/samples-page',params={'cursor':token}).status_code==422
    assert client(source,{**USER,'roles':['buyer']}).get('/samples-page',params={'cursor':token}).status_code==422
    assert c.get('/samples-page?limit=101').status_code==422
    assert c.get('/samples-page?q=   ').status_code==422


def test_history_numeric_page_and_version_fence(source):
    c=client(source);path='/sample-details/sample-0001/history-page';params={'version':105};values=[]
    while True:
        response=c.get(path,params=params);assert response.status_code==200,response.text
        body=response.json();values+=body['items']
        if not body['has_more']:break
        params['cursor']=body['next_cursor']
    assert [v['version'] for v in values]==list(range(105,0,-1))
    first=c.get(path,params={'version':105}).json()
    with Session(source) as db:
        item=db.get(Sample,'sample-0001');item.version=106;db.commit()
    assert c.get(path,params={'version':105,'cursor':first['next_cursor']}).status_code==409


@pytest.mark.parametrize('history,state',[({},'invalid_source'),([{}]*5001,'source_limit_exceeded'),([{'x':'x'*524289}],'source_limit_exceeded'),([{'action':[],'version':1}],'invalid_source')])
def test_history_invalid_or_capped_never_zero_claim(source,history,state):
    with Session(source) as db:
        item=db.get(Sample,'sample-0001');item.history=history;db.commit()
    c=client(source);response=c.get('/sample-details/sample-0001/history-page?version=105')
    assert response.status_code==200,response.text
    body=response.json()
    assert body['state']==state and body['count'] is None and body['items']==[]


@pytest.mark.parametrize('field,value,state',[('criteria',{},'invalid_source'),('criteria',['x'*33000],'source_limit_exceeded'),('evaluation',{'scores':[]},'invalid_source'),('note','x'*4001,'invalid_source')])
def test_exact_invalid_evidence_is_explicit_unknown(source,field,value,state):
    with Session(source) as db:
        item=db.get(Sample,'sample-0001');setattr(item,field,value);db.commit()
    body=client(source).get('/sample-details/sample-0001').json()
    assert body['source_state']==state and body['criteria'] is None and body['evaluation'] is None


def test_oversized_decision_actor_is_bounded_unknown(source):
    with Session(source) as db:
        item=db.get(Sample,'sample-0001');item.decided_by='x'*10000;db.commit()
    body=client(source).get('/sample-details/sample-0001').json()
    assert body['source_state']=='source_limit_exceeded' and body['decided_by'] is None


@pytest.mark.parametrize('path',['/sample-details/sample-0001','/sample-details/sample-0001/history-page?version=105'])
def test_vanished_source_between_bounded_reads_is_not_500(source,monkeypatch,path):
    original=domain.reads.history_header;calls=0
    def disappearing(*args):
        nonlocal calls
        calls+=1
        return None if (path.endswith('0001') or calls>1) else original(*args)
    monkeypatch.setattr(domain.reads,'history_header',disappearing)
    assert client(source).get(path).status_code==404


def test_postgres_native_history_ordinality_and_bounded_projection(monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='sample_reads_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    monkeypatch.setattr(domain,'now',lambda:AT)
    try:
        Base.metadata.create_all(engine);seed(engine);c=client(engine)
        response=c.get('/samples-page?q=юлия');assert response.status_code==200,response.text
        assert len(response.json()['items'])==25
        path='/sample-details/sample-0001/history-page'
        response=c.get(path,params={'version':105});assert response.status_code==200,response.text
        body=response.json();assert [row['version'] for row in body['items']]==list(range(105,80,-1))
        second=c.get(path,params={'version':105,'cursor':body['next_cursor']})
        assert second.status_code==200,second.text
        assert [row['version'] for row in second.json()['items']]==list(range(80,55,-1))
        assert c.get('/sample-details/sample-0001').json()['source_state']=='available'
    finally:
        engine.dispose()
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
