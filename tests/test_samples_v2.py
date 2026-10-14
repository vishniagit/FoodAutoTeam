"""Samples screen: each sample at its stage with the next step and who may take it."""
from test_api import client,login
from test_samples import request_body,step,evaluation


def screen(client,sku=None):
    r=client.get('/v2/products/samples'+(f'?sku_id={sku}' if sku else ''));assert r.status_code==200,r.text
    return r.json()


def test_samples_screen_follows_a_sample_from_request_to_decision(client):
    login(client);body=request_body(client,request_key='screen-sample-key')
    s=client.post('/samples',json=body).json()
    data=screen(client,body['sku_id'])
    row=data['items'][0];assert len(data['items'])==1 and data['product']['id']==body['sku_id']
    assert row['stage']=='Запрошен' and row['next']=='Отметить отправку и трек-номер' and row['action']=='ship' and not row['late']
    assert any(p['id']==body['sku_id'] for p in data['products']) and any(x['name']=='Образцы поставщик' for x in data['suppliers'])
    assert data['can']=={'request':True,'decide':True}
    login(client,'product_manager')
    assert screen(client,body['sku_id'])['items'][0]['action'] is None  # shipping is the buyer's work
    login(client,'buyer')
    s=step(client,s,'shipped',tracking='TRACK-9').json()
    row=screen(client,body['sku_id'])['items'][0];assert row['stage']=='В пути' and row['tracking']=='TRACK-9' and row['action']=='receive'
    s=step(client,s,'received').json()
    s=client.post('/samples/'+s['id']+'/evaluation',json=evaluation(s,scores=[{'criterion':'Упаковка','score':5,'comment':'Целая'},{'criterion':'Комплектность','score':4,'comment':'Без вкладыша'}])).json()
    row=screen(client,body['sku_id'])['items'][0]
    assert row['stage']=='Оценён' and row['average']==4.5 and row['action'] is None and screen(client)['can']['decide'] is False
    login(client);assert screen(client,body['sku_id'])['items'][0]['action']=='decide'  # the head both works and decides
    login(client,'product_manager')
    assert screen(client,body['sku_id'])['items'][0]['action']=='decide'
    client.post('/samples/'+s['id']+'/decision',json={'version':s['version'],'action':'accepted','reason':'Подходит'})
    row=screen(client,body['sku_id'])['items'][0];assert row['stage']=='Принят' and row['decision']=='Подходит' and row['action'] is None
    login(client,'logistician');assert client.get('/v2/products/samples').status_code==403
