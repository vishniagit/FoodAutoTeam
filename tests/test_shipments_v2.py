"""Shipments screen: every plan with planned, sent and accepted units, history and next step."""
from datetime import date,timedelta
from uuid import uuid4
from test_api import client,login
from test_workspace import sku


def screen(client):
    r=client.get('/v2/supply/shipments');assert r.status_code==200,r.text
    return r.json()


def row(client,pid):return next(i for i in screen(client)['items'] if i['id']==pid)


def grounds(**kw):return {'source_ref':'Поставка 1001','source_note':'Записал логист','idempotency_key':str(uuid4()),**kw}


def test_shipment_from_plan_to_acceptance_with_gap(client):
    login(client);product=sku(client)
    data=screen(client);prod=next(p for p in data['products'] if p['id']==product['id']);assert data['can']['write']
    day=(date.today()+timedelta(days=3)).isoformat()
    r=client.post('/shipment-plans',json=grounds(sku_id=prod['id'],sku_version=prod['version'],channel='WB',account_label='Основной',origin_label='Склад в Подольске',
        destination_label='Коледино',declared_slot=None,planned_on=day,planned_units=100));assert r.status_code==201,r.text
    pid=r.json()['plan_id'];item=row(client,pid)
    assert item['stage']=='Готовим' and item['actions']==['sent','revise','cancel'] and item['history'][0]['label']=='План создан' and not item['late']
    today=date.today().isoformat()
    r=client.post(f'/shipment-plans/{pid}/sent',json=grounds(version=item['version'],sku_version=item['sku_version'],units=60,observed_on=today));assert r.status_code==200,r.text
    item=row(client,pid);assert item['stage']=='Отправлено' and item['actions']==['sent','accepted'] and item['next']=='Отметить приёмку или досылку остатка'
    r=client.post(f'/shipment-plans/{pid}/accepted',json=grounds(version=item['version'],sku_version=item['sku_version'],units=58,observed_on=today,accepted_final=True));assert r.status_code==200,r.text
    item=row(client,pid)
    assert item['stage']=='Принято' and item['gap'] and item['task_id'] and item['actions']==[] and '2 шт.' in item['next']
    assert [(h['action'],h['units']) for h in item['history']]==[('create',None),('sent',60),('accepted',58)] and item['history'][-1]['final']
    assert {s['key']:s['count'] for s in screen(client)['statuses']}['final']>=1


def test_shipment_late_plan_and_reader_without_write(client):
    login(client);product=sku(client)
    prod=next(p for p in screen(client)['products'] if p['id']==product['id'])
    day=(date.today()-timedelta(days=2)).isoformat()
    pid=client.post('/shipment-plans',json=grounds(sku_id=prod['id'],sku_version=prod['version'],channel='Ozon',account_label='Ozon',origin_label='Склад',
        destination_label='Хоругвино',declared_slot='слот 10:00',planned_on=day,planned_units=5)).json()['plan_id']
    item=row(client,pid);assert item['late'] and item['next'].startswith('Срок отгрузки прошёл')
    r=client.post(f'/shipment-plans/{pid}/cancel',json=grounds(version=item['version'],sku_version=item['sku_version']));assert r.status_code==200,r.text
    item=row(client,pid);assert item['stage']=='Отменён' and not item['late'] and item['actions']==[]
    login(client,'buyer');data=screen(client);assert not data['can']['write'] and all(i['actions']==[] for i in data['items'])
    login(client,'designer');assert client.get('/v2/supply/shipments').status_code==403
