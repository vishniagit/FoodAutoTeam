"""Payments to suppliers screen: schedule, confirmation, payments and lateness per approved order."""
from datetime import date,timedelta
from uuid import uuid4
from test_api import client,login
from procurement_fixtures import confirm as register_fixture_conditions


def screen(client):
    r=client.get('/v2/finance/supplier-payments');assert r.status_code==200,r.text
    return r.json()


def approved_order(client):
    s=client.post('/suppliers',json={'name':'Поставщик оплат '+uuid4().hex[:6],'country':'Россия','moq':1,'pack_size':1}).json()['id']
    sku=client.get('/v2/supply/orders').json()['products'][0]['id']
    register_fixture_conditions(client,sku,s)
    oid=client.post('/purchase-orders',json={'supplier_id':s,'sku_id':sku,'quantity':10,'unit_cost':'100','expected_on':(date.today()+timedelta(days=20)).isoformat()}).json()['id']
    assert client.patch('/purchase-orders/'+oid,json={'version':1,'action':'approve'}).status_code==200
    return oid


def act(client,path,body,status=200):
    r=client.request('PUT' if path.endswith('terms') else 'POST','/order-payments/orders/'+path,json={'idempotency_key':str(uuid4()),'source_ref':'Счёт 15','source_note':'По договору',**body})
    assert r.status_code==status,r.text
    return r.json()


def test_schedule_confirm_pay_and_late(client):
    login(client)
    oid=approved_order(client)
    o=next(i for i in screen(client)['items'] if i['order_id']==oid)
    assert o['state']=='none' and o['total']=='1000.00' and o['task_id'] and screen(client)['can']=={'terms':True,'pay':True}
    past=(date.today()-timedelta(days=3)).isoformat();later=(date.today()+timedelta(days=30)).isoformat()
    act(client,oid+'/terms',{'version':0,'order_version':o['order_version'],'stages':[{'stage_id':'s1','label':'Предоплата','due_on':past,'amount':'300.00'},{'stage_id':'s2','label':'Перед отгрузкой','due_on':later,'amount':'700.00'}]})
    o=next(i for i in screen(client)['items'] if i['order_id']==oid)
    assert o['state']=='draft' and o['plan']['current'] and [s['label'] for s in o['plan']['stages']]==['Предоплата','Перед отгрузкой']
    act(client,oid+'/confirm',{'version':o['plan']['version'],'order_version':o['order_version']})
    d=screen(client);o=next(i for i in d['items'] if i['order_id']==oid)
    assert o['state']=='ready' and o['late'] and o['next_due']==past and d['summary']['overdue']>='300.00'
    act(client,oid+'/payments',{'version':o['plan']['version'],'order_version':o['order_version'],'stage_id':'s1','amount':'300.00','paid_on':date.today().isoformat()})
    o=next(i for i in screen(client)['items'] if i['order_id']==oid)
    assert not o['late'] and o['paid']=='300.00' and o['remaining']=='700.00' and o['plan']['stages'][0]['state']=='paid' and o['next_due']==later


def test_payment_screen_rights(client):
    login(client);approved_order(client)
    login(client,'buyer');d=screen(client);assert d['can']=={'terms':True,'pay':False}
    login(client,'logistician');assert client.get('/v2/finance/supplier-payments').status_code==403
