from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session
from apps.api.models import Base, Task
from apps.api.workspace_models import Customer, Deal, CRMActivity, Employee
from apps.api.domains import crm_reads as domain
from apps.api.domains.crm import router as legacy_router
from apps.api.security import actor

AT = datetime(2030, 1, 1, 10, tzinfo=timezone.utc)
USER = {'id':'actor', 'tenant_id':'one', 'roles':['head']}


def client(engine, user=None):
    app = FastAPI(); app.state.engine = engine
    app.include_router(domain.router); app.include_router(legacy_router)
    app.dependency_overrides[actor] = lambda: user or USER
    return TestClient(app)


def seed(engine):
    with Session(engine) as db:
        db.add_all([Customer(id=f'customer-{index:04d}', tenant_id='one', name=f'Клиент {index:04d}', company='Компания',
            note='PRIVATE_FULL_NOTE'*200, email='private@example.invalid', phone='private-phone', active=index!=0,
            created_at=AT-timedelta(minutes=1)) for index in range(1002)])
        db.add_all([Customer(id='literal', tenant_id='one', name='ЮЛИЯ 100%_', company='Тест', created_at=AT),
            Customer(id='lookalike', tenant_id='one', name='Юлия 100XX', company='Тест', created_at=AT),
            Customer(id='foreign', tenant_id='two', name='FOREIGN_PRIVATE_CUSTOMER', created_at=AT)])
        db.add_all([Employee(id='self', tenant_id='one', name='Ответственный', subject='actor', active=True, roles=['product_manager']),
            Employee(id='other-person', tenant_id='one', name='Коллега', subject='private-subject', active=True, roles=['product_manager']),
            Employee(id='foreign-person', tenant_id='two', name='FOREIGN_PRIVATE_EMPLOYEE', subject='foreign-subject', active=True, roles=['product_manager'])])
        db.add_all([Deal(id=f'deal-{index:04d}', tenant_id='one', customer_id=f'customer-{index:04d}', title=f'Сделка {index:04d}',
            amount=Decimal('10.01'), owner_role='product_manager', assignee_id='self' if index%2 else None,
            expected_on=date(2030, 2, 1), stage='won' if index<5 else 'lost' if index<10 else 'new',
            loss_reason='PRIVATE_LOSS_REASON', created_at=AT-timedelta(seconds=index)) for index in range(105)])
        db.add_all([Deal(id='foreign-deal', tenant_id='two', customer_id='foreign', title='FOREIGN_PRIVATE_DEAL', amount=Decimal('999.99'), owner_role='product_manager', expected_on=date(2030,2,1), created_at=AT),
            Deal(id='broken-parent', tenant_id='one', customer_id='foreign', title='Сломанная связь', amount=Decimal('1.99'), owner_role='product_manager', assignee_id='foreign-person', expected_on=date(2030,2,1), created_at=AT),
            Deal(id='colleague-deal', tenant_id='one', customer_id='customer-0001', title='Коллега', amount=Decimal('0'), owner_role='product_manager', assignee_id='other-person', expected_on=date(2030,2,1), created_at=AT)])
        db.add_all([Task(id='visible-task', tenant_id='one', title='Видимая задача', role='product_manager', due_at=AT),
            Task(id='hidden-task', tenant_id='one', title='PRIVATE_HIDDEN_TASK', role='finance', due_at=AT),
            Task(id='foreign-task', tenant_id='two', title='FOREIGN_PRIVATE_TASK', role='product_manager', due_at=AT)])
        db.add_all([CRMActivity(id=f'activity-{index:04d}', tenant_id='one', deal_id='deal-0001', kind='note', text='X'*4000,
            actor='actor', task_id=['visible-task','hidden-task','foreign-task',None][index%4], created_at=AT-timedelta(seconds=index)) for index in range(110)])
        db.add(CRMActivity(id='foreign-activity', tenant_id='two', deal_id='deal-0001', kind='note', text='FOREIGN_PRIVATE_TEXT', actor='foreign', created_at=AT))
        db.commit()


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(domain, 'now', lambda: AT)
    engine = create_engine('sqlite:///'+str(tmp_path/'crm.db'))
    Base.metadata.create_all(engine); seed(engine)
    yield engine
    engine.dispose()


def collect(client, path, params=None):
    result=[]; cursor=None
    while True:
        response=client.get(path, params={**(params or {}), **({'cursor':cursor} if cursor else {})})
        assert response.status_code==200,response.text
        body=response.json();result.extend(body['items'])
        if not body['has_more']: return result
        cursor=body['next_cursor']


def test_customers_bounded_metadata_and_offpage_exact(source):
    c=client(source);response=c.get('/crm/customers-page');body=response.json()
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert len(body['items'])==25 and body['has_more'] and body['cursor_signed'] is False
    assert not any(key in body['items'][0] for key in ('email','phone','note'))
    all_rows=collect(c,'/crm/customers-page')
    assert len(all_rows)==len({row['id'] for row in all_rows})==1004
    exact=c.get('/crm/customers/customer-0000').json()
    assert exact['active'] is False and exact['version']==1 and exact['note'].startswith('PRIVATE_FULL_NOTE')
    selected=c.get('/crm/customer-options/customer-0000').json()
    assert selected['selectable'] is False and 'note' not in selected and 'email' not in selected
    assert c.get('/crm/customer-options').json()['items'] and all(row['active'] for row in collect(c,'/crm/customer-options'))


def test_customer_query_is_literal_unicode_and_active_filters(source):
    c=client(source)
    assert [row['id'] for row in c.get('/crm/customers-page',params={'q':'юлия 100%_'}).json()['items']]==['literal']
    assert [row['id'] for row in c.get('/crm/customers-page?active=false').json()['items']]==['customer-0000']
    assert c.get('/crm/customers-page?q=   ').status_code==422


@pytest.mark.parametrize('path',['/crm/customers/foreign','/crm/customer-options/foreign','/crm/deals/foreign-deal','/crm/deals/foreign-deal/activities-page','/crm/deals/deal-0001/activities/foreign-activity'])
def test_foreign_exact_resources_are_404(source,path):
    response=client(source).get(path)
    assert response.status_code==404 and 'FOREIGN_PRIVATE' not in response.text


@pytest.mark.parametrize('role',['buyer','finance','viewer','designer'])
def test_read_rights_unchanged_without_crm_read(source,role):
    c=client(source,{**USER,'roles':[role]})
    for path in ('/crm/customers-page','/crm/customer-options','/crm/deals-page','/crm/deals-report','/crm/deals/deal-0001/activities-page'):
        assert c.get(path).status_code==403


def test_deal_money_preserves_legacy_crm_read_and_current_assignment_acl(source):
    c=client(source,{**USER,'roles':['product_manager']})
    own=c.get('/crm/deals/deal-0001').json()
    assert own['can_update'] and own['amount']=='10.01' and own['loss_reason']=='PRIVATE_LOSS_REASON'
    assert c.get('/crm/deals/colleague-deal').json()['can_update'] is False
    assert c.get('/crm/deals/deal-0000').json()['can_update']
    with Session(source) as db:
        db.get(Employee,'self').active=False;db.commit()
    assert c.get('/crm/deals/deal-0001').json()['can_update'] is False
    assert client(source).get('/crm/deals/deal-0001').json()['can_update']


def test_deals_page_joins_only_tenant_parents_and_minimal_employee_facts(source):
    sql=[]
    def record(_c,_x,statement,*_):sql.append(statement)
    event.listen(source,'before_cursor_execute',record)
    try:response=client(source).get('/crm/deals-page')
    finally:event.remove(source,'before_cursor_execute',record)
    assert response.status_code==200 and len(response.json()['items'])==25
    assert len([statement for statement in sql if statement.startswith('SELECT')])==2
    assert not any('crm_customers.note' in statement or 'crm_customers.email' in statement or 'tasks.' in statement for statement in sql)
    serialized=json.dumps(response.json())
    assert 'private-subject' not in serialized and 'FOREIGN_PRIVATE' not in serialized and 'PRIVATE_LOSS_REASON' not in serialized
    broken=client(source).get('/crm/deals/broken-parent').json()
    assert broken['customer_name'] is None and broken['assignee_name'] is None and broken['parent_links_complete'] is False


def test_deal_report_uses_sql_global_totals_not_page_and_legacy_rounding(source):
    c=client(source);report=c.get('/crm/deals-report').json()
    assert report['total']==107 and report['scope']=='tenant_all_deals' and report['filters_applied'] is False
    assert report['open_amount']=='952.94' and report['won_amount']=='50.05'
    assert len(c.get('/crm/deals-page?stage=won').json()['items'])==5
    assert len(collect(c,'/crm/deals-page'))==107
    assert dict((row['stage'],row['count']) for row in report['stages'])['new']==97


def test_cursor_binds_actor_roles_filters_parent_and_created_upper_bound(source):
    user={**USER};c=client(source,user)
    token=c.get('/crm/deals-page').json()['next_cursor']
    for params in ({'stage':'new'},{'q':'Сделка'},{'owner_role':'marketplace_manager'},{'customer_id':'customer-0001'}):
        assert c.get('/crm/deals-page',params={'cursor':token,**params}).status_code==422
    user['roles']=['product_manager']
    assert c.get('/crm/deals-page',params={'cursor':token}).status_code==422
    user['roles']=['head'];user['id']='different'
    assert c.get('/crm/deals-page',params={'cursor':token}).status_code==422
    with Session(source) as db:
        db.add(Customer(id='later',tenant_id='one',name='Позже',created_at=AT+timedelta(seconds=1)));db.commit()
    assert 'later' not in {row['id'] for row in collect(client(source),'/crm/customers-page')}
    activity_token=client(source).get('/crm/deals/deal-0001/activities-page').json()['next_cursor']
    assert client(source).get('/crm/deals/deal-0002/activities-page',params={'cursor':activity_token}).status_code==422


def test_activity_page_is_two_selects_excerpt_only_and_filters_linked_task_visibility(source):
    user={**USER,'roles':['product_manager']};c=client(source,user);sql=[]
    def record(_c,_x,statement,*_):sql.append(statement)
    event.listen(source,'before_cursor_execute',record)
    try:response=c.get('/crm/deals/deal-0001/activities-page')
    finally:event.remove(source,'before_cursor_execute',record)
    body=response.json();assert response.status_code==200 and len(body['items'])==25
    assert len([statement for statement in sql if statement.startswith('SELECT')])==2
    assert all(len(row['text_excerpt'])==200 and row['text_truncated'] and 'text' not in row and 'actor' not in row for row in body['items'])
    assert 'PRIVATE_HIDDEN_TASK' not in json.dumps(body) and 'FOREIGN_PRIVATE' not in json.dumps(body)
    exact=c.get('/crm/deals/deal-0001/activities/activity-0001').json()
    assert len(exact['text'])==4000 and exact['task_id'] is None and exact['task_visibility']=='not_visible_or_unavailable'
    assert c.get('/crm/deals/deal-0001/activities/activity-0000').json()['task_title']=='Видимая задача'
    assert c.get('/crm/deals/deal-0002/activities/activity-0000').status_code==404
    assert len(collect(c,'/crm/deals/deal-0001/activities-page'))==110


@pytest.mark.parametrize('params',[{'limit':0},{'limit':101},{'q':'X'*121},{'active':'bad'},{'cursor':'bad'}])
def test_invalid_customer_page_inputs(source,params):
    assert client(source).get('/crm/customers-page',params=params).status_code==422


def test_new_read_detail_preserves_existing_write_cas_and_owner_rules(source):
    c=client(source);row=c.get('/crm/customers/customer-0001').json()
    body={key:row[key] for key in ('name','company','email','phone','source','note','active','version')}
    body['name']='Изменённый клиент'
    assert c.put('/crm/customers/customer-0001',json=body).status_code==200
    assert c.put('/crm/customers/customer-0001',json=body).status_code==409
    exact=c.get('/crm/deals/deal-0011').json()
    with Session(source) as db:
        db.get(Deal,'deal-0011').version+=1;db.commit()
    assert c.patch('/crm/deals/deal-0011',json={'version':exact['version'],'stage':'qualified'}).status_code==409
    peer=client(source,{**USER,'roles':['product_manager']})
    assert peer.patch('/crm/deals/colleague-deal',json={'version':1,'stage':'qualified'}).status_code==403


def test_postgres_native_bounded_unicode_and_decimal(tmp_path,monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='crm_reads_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    monkeypatch.setattr(domain,'now',lambda:AT)
    try:
        Base.metadata.create_all(engine);seed(engine);c=client(engine)
        assert len(c.get('/crm/deals-page').json()['items'])==25
        assert [row['id'] for row in c.get('/crm/customers-page',params={'q':'юлия 100%_'}).json()['items']]==['literal']
        assert c.get('/crm/deals-report').json()['open_amount']=='952.94'
        assert len(collect(c,'/crm/deals/deal-0001/activities-page'))==110
    finally:
        engine.dispose()
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_sqlite_large_cent_sum_equals_each_persisted_decimal_not_float_sum(source):
    with Session(source) as db:
        rows=list(db.scalars(select(Deal).where(Deal.tenant_id=='one',Deal.stage=='new')))
        for row in rows: row.amount=Decimal('123456789012.34')
        db.commit()
        expected=sum(db.scalars(select(Deal.amount).where(Deal.tenant_id=='one',Deal.stage.not_in(('won','lost')))),Decimal(0))
    assert client(source).get('/crm/deals-report').json()['open_amount']==format(expected,'.2f')
