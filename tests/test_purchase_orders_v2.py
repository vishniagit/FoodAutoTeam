"""Orders to suppliers screen: stage, next step, receipts and tasks of each order."""
from datetime import date,timedelta
from test_api import client,login


def screen(client):
    r=client.get('/v2/supply/orders');assert r.status_code==200,r.text
    return r.json()


def setup(client):
    s=client.post('/suppliers',json={'name':'Поставщик заказов','country':'Россия','lead_days':10,'moq':10,'pack_size':5}).json()['id']
    sku=client.get('/v2/supply/orders').json()['products'][0]['id']
    return s,sku


def test_order_goes_from_approval_to_receipt(client):
    login(client)
    s,sku=setup(client)
    from test_procurement_conditions import terms
    terms(client,{'id':sku},s,moq=10,pack_units=5,lead_days=10)
    d=screen(client);assert d['can']=={'create':True,'write':True,'approve':True,'cost':True}
    assert any(x['id']==s and x['moq']==10 for x in d['suppliers'])
    r=client.post('/purchase-orders',json={'supplier_id':s,'sku_id':sku,'quantity':20,'unit_cost':'12.50','expected_on':(date.today()+timedelta(days=10)).isoformat(),'note':'Под акцию'});assert r.status_code==201,r.text
    oid=r.json()['id']
    o=next(i for i in screen(client)['items'] if i['id']==oid)
    assert o['status']=='draft' and o['stage']=='Ждёт согласования' and o['total']=='250.00' and o['actions']==['approve','reschedule','cancel']
    assert [t['kind'] for t in o['tasks']]==['Согласовать заказ'] and o['tasks'][0]['open']
    assert client.patch('/purchase-orders/'+oid,json={'version':o['version'],'action':'approve'}).status_code==200
    o=next(i for i in screen(client)['items'] if i['id']==oid)
    assert o['actions'][0]=='ship' and {t['kind']:t['open'] for t in o['tasks']}=={'Согласовать заказ':False,'Подготовить оплату':True}
    assert client.patch('/purchase-orders/'+oid,json={'version':o['version'],'action':'ship'}).status_code==200
    o=next(i for i in screen(client)['items'] if i['id']==oid);assert o['actions'][0]=='receive' and 'Примите товар' in o['next']
    r=client.post(f'/purchase-orders/{oid}/receipt',json={'version':o['version'],'received':15,'defective':2,'expires_on':(date.today()+timedelta(days=200)).isoformat(),'lot':'L-1','close_order':True});assert r.status_code==201,r.text
    o=next(i for i in screen(client)['items'] if i['id']==oid)
    assert o['status']=='received' and o['accepted']==15 and o['defective']==2 and o['actions']==[] and o['receipts'][0]['lot']=='L-1' and o['receipts'][0]['id']
    assert {'Сверить приёмку','Претензия по браку'}<={t['kind'] for t in o['tasks'] if t['open']}
    task=client.get('/v2/tasks/'+o['tasks'][0]['id']).json();assert task['href']=='/supply/orders/'+oid


def test_order_screen_rights(client):
    login(client)
    s,sku=setup(client)
    from test_procurement_conditions import terms
    terms(client,{'id':sku},s,moq=10,pack_units=5,lead_days=1)
    oid=client.post('/purchase-orders',json={'supplier_id':s,'sku_id':sku,'quantity':10,'unit_cost':'5','expected_on':(date.today()+timedelta(days=2)).isoformat()}).json()['id']
    login(client,'logistician');d=screen(client);o=next(i for i in d['items'] if i['id']==oid)
    assert 'total' not in o and d['open_sum'] is None and not d['can']['approve'] and 'approve' not in o['actions']
    login(client);r=client.get('/v2/supply/orders',params={'supplier':s});assert r.json()['filter']['supplier']=='Поставщик заказов'
    login(client,'designer');assert client.get('/v2/supply/orders').status_code==403


def test_new_order_knows_the_primary_supplier(client):
    from uuid import uuid4
    login(client)
    s,sku=setup(client)
    d=screen(client);sup=next(x for x in d['suppliers'] if x['id']==s)
    item=next(i for i in client.get('/v2/supply/sourcing').json()['items'] if i['sku_id']==sku)
    version=next(x for x in client.get('/v2/supply/sourcing').json()['suppliers'] if x['id']==s)['version']
    r=client.put(f'/supplier-sku-conditions/pair/{sku}/{s}',json={'version':0,'sku_version':item['sku_version'],'supplier_version':version,'assignment':'primary','state':'active','lead_days':4,'source_ref':'Письмо','effective_on':date.today().isoformat(),'idempotency_key':str(uuid4())});assert r.status_code==200,r.text
    assert {'sku_id':sku,'supplier_id':s,'lead_days':4} in screen(client)['primary']
