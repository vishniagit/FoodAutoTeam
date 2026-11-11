"""Lots by shelf life: soon, quarantine, write-off with approval."""
from datetime import timedelta
from uuid import uuid4
from test_api import client,login
from procurement_fixtures import confirm as register_fixture_conditions
# Business days are Moscow days, as in the service.
from apps.api.services.recurring_v2 import today


def screen(client):
    r=client.get('/v2/supply/lots');assert r.status_code==200,r.text
    return r.json()


def received_lot(client,days,qty=20,defective=0):
    s=client.post('/suppliers',json={'name':'Партии '+uuid4().hex[:6],'country':'Россия','moq':1,'pack_size':1}).json()['id']
    sku=client.get('/v2/supply/orders').json()['products'][0]['id']
    register_fixture_conditions(client,sku,s)
    oid=client.post('/purchase-orders',json={'supplier_id':s,'sku_id':sku,'quantity':qty,'unit_cost':'10','expected_on':(today()+timedelta(days=3)).isoformat()}).json()['id']
    assert client.patch('/purchase-orders/'+oid,json={'version':1,'action':'approve'}).status_code==200
    assert client.patch('/purchase-orders/'+oid,json={'version':2,'action':'ship'}).status_code==200
    r=client.post(f'/purchase-orders/{oid}/receipt',json={'version':3,'received':qty,'defective':defective,'expires_on':(today()+timedelta(days=days)).isoformat(),'lot':'L-'+uuid4().hex[:5]});assert r.status_code==201,r.text
    return next(i for i in screen(client)['items'] if i['order_id']==oid)


def test_lot_soon_quarantine_and_write_off(client):
    login(client)
    far=received_lot(client,300);lot=received_lot(client,10,qty=20,defective=2)
    assert far['state']=='ok' and far['actions']==['quarantine'] and far['life_left']==100
    assert lot['state']=='soon' and lot['remaining']==18 and lot['days_left']==10 and screen(client)['summary']['soon']>=18
    r=client.put(f"/inventory/lots/{lot['id']}/quarantine",json={'version':lot['version'],'active':True,'reason':'Вздутие упаковки'});assert r.status_code==200,r.text
    lot=next(i for i in screen(client)['items'] if i['id']==lot['id'])
    assert lot['state']=='quarantine' and lot['actions']==['release','dispose'] and lot['quarantine_reason']=='Вздутие упаковки'
    r=client.post('/inventory/disposals',json={'reference':'СП-'+uuid4().hex[:6],'receipt_id':lot['id'],'receipt_version':lot['version'],'quantity':5,'reason':'Вздутие','disposition':'destruction'});assert r.status_code==201,r.text
    lot=next(i for i in screen(client)['items'] if i['id']==lot['id']);d=lot['disposals'][0]
    assert d['status']=='pending' and d['actions']==['approve','reject'] and d['way']=='Уничтожение' and screen(client)['summary']['pending']>=1
    assert client.patch('/inventory/disposals/'+d['id'],json={'version':d['version'],'action':'approve','reason':'Согласовано'}).status_code==200
    d=next(i for i in screen(client)['items'] if i['id']==lot['id'])['disposals'][0]
    assert client.patch('/inventory/disposals/'+d['id'],json={'version':d['version'],'action':'execute','reason':'Уничтожено','execution_reference':'Акт 7'}).status_code==200
    lot=next(i for i in screen(client)['items'] if i['id']==lot['id'])
    assert lot['remaining']==13 and lot['disposals'][0]['status']=='executed'
    assert lot['cost'] is None and screen(client)['can']['costs']
    login(client,'logistician');d=screen(client);assert d['can']=={'write':True,'approve':False,'costs':False} and all(i['cost'] is None for i in d['items'])
    login(client,'designer');assert client.get('/v2/supply/lots').status_code==403


def test_tasks_about_lots_documents_and_contracts_open_their_screens(client):
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.services.operations import exception_task
    login(client)
    with Session(app.state.engine) as db:
        ids=[exception_task(db,'demo',kind,ref,'Проверка ссылки '+kind,'head').id for kind,ref in [('lot_expiring','L1'),('inventory_disposal_approve','D1'),('quality_doc_expiring','Q1'),('contract_review','C1')]]
        db.commit()
    hrefs=[client.get('/v2/tasks/'+i).json()['href'] for i in ids]
    assert hrefs==['/supply/lots?lot=L1','/supply/lots?disposal=D1','/products/documents?doc=Q1','/supply/contracts?contract=C1']
