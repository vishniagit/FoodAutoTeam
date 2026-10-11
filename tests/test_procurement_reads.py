from datetime import datetime,date,timezone,timedelta
from decimal import Decimal
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,event,select,update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,SKU
from apps.api.workspace_models import Supplier,PurchaseOrder,Receipt,InventoryIssue
from apps.api.domains import procurement_reads
from apps.api.services import procurement_reads as service
from apps.api.domains import paged_lists
AT=datetime(2026,10,6,12,tzinfo=timezone.utc)

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(procurement_reads,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);Base.metadata.create_all(engine)
    actor={'id':'reader','tenant_id':'one','roles':['logistician'],'demo':True};app=FastAPI();app.state.engine=engine;app.include_router(procurement_reads.router);app.dependency_overrides[security.actor]=lambda:actor
    with Session(engine) as db:
        for tenant,suffix in [('one',''),('two','-foreign')]:
            db.add(SKU(id='sku'+suffix,tenant_id=tenant,code='КОД100%_'+suffix,name='Товар'+suffix,category='other',stock=30,price=Decimal('500'),cost=Decimal('300')))
            db.add(Supplier(id='supplier'+suffix,tenant_id=tenant,name='Фирма'+suffix,country='Россия',language='Русский',lead_days=3,moq=1,pack_size=1))
            for index in range(30):
                identity=f'order{index:02}'+suffix;created=AT-timedelta(days=1)
                db.add(PurchaseOrder(id=identity,tenant_id=tenant,sku_id='sku'+suffix,supplier_id='supplier'+suffix,quantity=10,unit_cost=Decimal('123.45'),expected_on=date(2026,10,8),created_at=created,status='in_transit',note='PRIVATE_ORDER_NOTE',approved_by='PRIVATE_ACTOR'))
                db.add(Receipt(id=f'lot{index:02}'+suffix,tenant_id=tenant,order_id=identity,received=4,defective=1,remaining=3,expires_on=date(2026,10,7),lot='Партия100%_'+str(index),note='PRIVATE_LOT_NOTE',quarantine_reason='PRIVATE_QUARANTINE',created_at=created))
                db.add(InventoryIssue(id=f'issue{index:02}'+suffix,tenant_id=tenant,sku_id='sku'+suffix,reference='Выдача100%_'+str(index),quantity=1,purpose='PRIVATE_PURPOSE',actor='PRIVATE_ACTOR',allocations=[{'receipt_id':f'lot{index:02}'+suffix,'lot':'Партия'+str(index),'expires_on':'2026-10-07','quantity':1}],created_at=created))
        db.commit()
    with TestClient(app) as client:yield client,engine,actor
    engine.dispose()

@pytest.mark.parametrize('route,field',[('/purchase-orders-page','orders'),('/inventory/lots-page','lots'),('/inventory/issues-page','issues')])
def test_bounded_stable_ties_tenant_terminal_and_no_writes(app,route,field):
    client,engine,_=app;sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        first=client.get(route).json();second=client.get(route,params={'cursor':first['next_cursor']}).json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(first['items'])==25 and len(second['items'])==5
    assert first['has_more'] and second['has_more'] is False and second['next_cursor'] is None
    ids=[item['id'] for item in first['items']+second['items']];assert len(set(ids))==30 and not any('foreign' in key for key in ids)
    assert first['as_of']==second['as_of'] and first['cursor_signed'] is False
    assert all(not s.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for s in sql)
    assert len(sql)<=10
    joined=' '.join(sql).lower()
    if field=='issues':assert 'inventory_issues.allocations' not in joined and 'inventory_issues.actor' not in joined
    if field=='orders':assert 'purchase_orders.unit_cost' not in joined and 'purchase_orders.approved_by' not in joined
    assert 'PRIVATE_' not in str(first)

@pytest.mark.parametrize('role',['head','admin','buyer','logistician','finance','analyst','designer','product_manager','marketplace_manager','viewer'])
def test_real_permissions_and_costs_exact_legacy_policy(app,role):
    client,engine,actor=app;actor['roles']=[role];allowed='procurement.read' in security.permissions(actor);money='finance.read' in security.permissions(actor) or role=='buyer'
    sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:response=client.get('/purchase-orders-page');detail=client.get('/procurement-read/orders/order00')
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert response.status_code==detail.status_code==(200 if allowed else 403)
    if allowed:
        for data in (response.json()['items'][0],detail.json()):assert ('unit_cost' in data)==money and ('total' in data)==money
        assert ('purchase_orders.unit_cost' in ' '.join(sql).lower())==money
        if money:assert detail.json()['unit_cost']=='123.45' and detail.json()['total']=='1234.50'

@pytest.mark.parametrize('route',['/purchase-orders-page','/inventory/lots-page','/inventory/issues-page'])
def test_cursor_bound_to_actor_filter_permissions_and_invalid_tokens(app,route):
    client,_,actor=app;token=client.get(route,params={'limit':1}).json()['next_cursor']
    assert client.get(route,params={'cursor':token,'q':'100%_'}).status_code==422
    actor['tenant_id']='two';assert client.get(route,params={'cursor':token}).status_code==422
    actor['tenant_id']='one';actor['id']='other';assert client.get(route,params={'cursor':token}).status_code==422
    actor['id']='reader';actor['roles']=['buyer'];assert client.get(route,params={'cursor':token}).status_code==422
    assert client.get(route,params={'cursor':'bad!'}).status_code==422

@pytest.mark.parametrize('route',['/purchase-orders-page','/inventory/lots-page','/inventory/issues-page'])
def test_literal_unicode_search_caps_unknown_filters_and_blank(app,route):
    client,_,_=app
    assert len(client.get(route,params={'q':'100%_'}).json()['items'])==25
    assert client.get(route,params={'q':'100__'}).json()['items']==[]
    assert client.get(route,params={'q':' '*3}).status_code==422
    assert client.get(route,params={'q':'x'*121}).status_code==422
    assert client.get(route,params={'limit':101}).status_code==422

@pytest.mark.parametrize('kind,identity',[('orders','order00-foreign'),('lots','lot00-foreign'),('issues','issue00-foreign')])
def test_exact_detail_tenant404(app,kind,identity):
    client,_,_=app;assert client.get('/procurement-read/'+kind+'/'+identity).status_code==404


def test_utc_expiry_quarantine_depleted_guards_match_existing_issue_policy(app):
    client,engine,_=app
    with Session(engine) as db:
        db.execute(update(Receipt).where(Receipt.id=='lot00').values(expires_on=AT.date()))
        db.execute(update(Receipt).where(Receipt.id=='lot01').values(quarantined=True))
        db.execute(update(Receipt).where(Receipt.id=='lot02').values(remaining=0));db.commit()
    usable=client.get('/inventory/lots-page',params={'state':'usable','limit':100}).json()['items'];assert len(usable)==27
    assert all(item['usable'] and item['expiry_guard_timezone']=='UTC' for item in usable)
    for state,identity in [('expired','lot00'),('quarantined','lot01'),('depleted','lot02')]:assert client.get('/inventory/lots-page',params={'state':state}).json()['items'][0]['id']==identity
    assert client.get('/inventory/lots-page',params={'state':'fake'}).status_code==422


def test_missing_foreign_parents_never_reveal_labels_or_private_finance(app):
    client,engine,_=app
    with Session(engine) as db:
        db.execute(update(PurchaseOrder).where(PurchaseOrder.id=='order00').values(sku_id='sku-foreign',supplier_id='supplier-foreign'));db.commit()
    order=client.get('/procurement-read/orders/order00').json();lot=client.get('/procurement-read/lots/lot00').json()
    assert order['sku_name'] is None and order['supplier_name'] is None and not order['parent_links_complete']
    assert lot['sku_name'] is None and lot['supplier_name'] is None and not lot['parent_links_complete']
    assert 'unit_cost' not in order
    assert client.get('/inventory/lots-page',params={'sku_id':'sku'}).json()['items'][0]['id']!='lot00'


def test_issue_allocations_only_explicit_detail_and_foreign_source_redacted(app):
    client,engine,_=app
    result=client.get('/procurement-read/issues/issue00');assert result.status_code==200 and result.json()['allocations'][0]['source_available']
    assert result.json()['purpose']=='PRIVATE_PURPOSE' and 'actor' not in result.json()
    with Session(engine) as db:
        db.execute(update(InventoryIssue).where(InventoryIssue.id=='issue00').values(allocations=[{'receipt_id':'lot00-foreign','lot':'FOREIGN_SECRET','expires_on':'2026-10-07','quantity':1}]));db.commit()
    result=client.get('/procurement-read/issues/issue00').json()['allocations'][0]
    assert result=={'receipt_id':None,'lot':None,'expires_on':None,'quantity':1,'source_available':False}

@pytest.mark.parametrize('corruption',['count','size','shape','quantity','date'])
def test_detail_cap_invalid_allocations_fail_no_partial(app,corruption):
    client,engine,_=app
    data=[{'receipt_id':'lot00','lot':'Партия','expires_on':'2026-10-07','quantity':1}]
    if corruption=='count':data=data*1001
    elif corruption=='size':data[0]['lot']='x'*(2*1024*1024+1)
    elif corruption=='quantity':data[0]['quantity']=2
    elif corruption=='date':data[0]['expires_on']='bad'
    else:data[0]['private_actor']='secret'
    with Session(engine) as db:db.execute(update(InventoryIssue).where(InventoryIssue.id=='issue00').values(allocations=data));db.commit()
    assert client.get('/procurement-read/issues/issue00').status_code==422
    assert client.get('/inventory/issues-page').status_code==200


def test_order_receipt_aggregates_tenant_gross_include_defective_preserve_cas(app):
    client,_,actor=app;actor['roles']=['buyer']
    response=client.get('/procurement-read/orders/order00');assert response.status_code==200
    assert response.json()['accepted']==4 and response.json()['outstanding']==6 and response.json()['version']==1
    assert response.headers['cache-control']=='no-store'
