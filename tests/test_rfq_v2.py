"""Requests-for-quote screen: stage, deadline, stale drafts, answers linked to a quote."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4
from test_api import client,login
from test_workspace import sku


def screen(client):
    r=client.get('/v2/supply/rfq');assert r.status_code==200,r.text
    return r.json()


def at(days=0):return (datetime.now(timezone.utc)+timedelta(days=days)).isoformat()


def test_rfq_screen_from_draft_to_answer(client):
    login(client);product=sku(client)
    sid=client.post('/suppliers',json={'name':'Запрос КП тест','country':'Россия'}).json()['id']
    data=screen(client);sup=next(s for s in data['suppliers'] if s['id']==sid);prod=next(p for p in data['products'] if p['id']==product['id'])
    body={'supplier_id':sid,'sku_id':product['id'],'supplier_version':sup['version'],'sku_version':prod['version'],'quantity':500,'deadline_at':at(7),
          'conditions':'Упаковка 200 г, срок годности от 9 месяцев','conditions_source':'Спецификация продакта','idempotency_key':str(uuid4())}
    r=client.post('/rfqs',json=body);assert r.status_code==201,r.text
    row=next(i for i in screen(client)['items'] if i['supplier_id']==sid)
    assert row['stage']=='Черновик' and not row['stale'] and 'Упаковка 200 г' in row['text'] and row['history'][0]['label']=='Создан черновик'
    # Terms changed after the draft: it is stale until refreshed.
    client.put(f'/v2/supply/suppliers/{sid}',json={'version':sup['version'],'country':'Россия','language':'Русский','lead_days':20,'moq':1,'pack_size':1})
    row=next(i for i in screen(client)['items'] if i['supplier_id']==sid);assert row['stale'] and row['next'].startswith('Поставщик или товар изменились')
    r=client.put(f"/rfqs/{row['id']}",json={**body,'version':row['version'],'supplier_version':row['supplier_version'],'idempotency_key':str(uuid4())});assert r.status_code==200,r.text
    row=next(i for i in screen(client)['items'] if i['supplier_id']==sid);assert not row['stale']
    r=client.post(f"/rfqs/{row['id']}/events",json={'version':row['version'],'kind':'outgoing','occurred_at':at(),'source':'Почта','note':'Отправили письмом','idempotency_key':str(uuid4())});assert r.status_code==200,r.text
    row=next(i for i in screen(client)['items'] if i['supplier_id']==sid);assert row['stage']=='Ждём ответ' and row['cycle']==1 and not row['late']
    q=client.post('/supplier-quotes',json={'supplier_id':sid,'sku_id':product['id'],'quantity':500,'unit_price':'40','rate_date':'2026-10-01','source':'Ответ на запрос'}).json()
    row=next(i for i in screen(client)['items'] if i['supplier_id']==sid);assert row['quotes'][0]['id']==q['id']
    r=client.post(f"/rfqs/{row['id']}/events",json={'version':row['version'],'kind':'incoming','occurred_at':at(),'source':'Почта','note':'Прислали КП','quote_id':q['id'],'idempotency_key':str(uuid4())});assert r.status_code==200,r.text
    row=next(i for i in screen(client)['items'] if i['supplier_id']==sid)
    assert row['stage']=='Ответ получен' and row['history'][-1]['unit_rub']=='40.00' and [h['kind'] for h in row['history']]==['created','draft_updated','outgoing','incoming']
    login(client,'logistician');assert client.get('/v2/supply/rfq').status_code==403
