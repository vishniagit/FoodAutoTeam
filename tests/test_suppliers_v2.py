"""Suppliers screen: funnel stage, terms, quotes with the full unit cost, samples and orders."""
from test_api import client,login
from test_workspace import sku


def screen(client):
    r=client.get('/v2/supply/suppliers');assert r.status_code==200,r.text
    return r.json()


def test_suppliers_screen_funnel_terms_and_quotes(client):
    login(client);product=sku(client)
    sid=client.post('/suppliers',json={'name':'Фабрика печенья тест','country':'Россия'}).json()['id']
    row=next(i for i in screen(client)['items'] if i['id']==sid)
    assert row['status_label']=='Найден' and row['next']=='Отправить запрос коммерческого предложения'
    assert row['moves']==[{'status':'rfq','label':'Запрос КП отправлен'},{'status':'blocked','label':'Заблокировать'}] and row['quality'] is None
    r=client.patch(f'/suppliers/{sid}',json={'version':row['version'],'status':'rfq'});assert r.status_code==200,r.text
    client.post('/supplier-quotes',json={'supplier_id':sid,'sku_id':product['id'],'quantity':100,'unit_price':'2.50','currency':'USD','exchange_rate':'90','shipping':'1000','rate_date':'2026-10-01','source':'Письмо от 01.10'})
    data=screen(client);row=next(i for i in data['items'] if i['id']==sid)
    q=row['quotes'][0];assert q['unit_rub']=='235' and q['total_rub']=='23 500' and q['currency']=='USD'
    assert next(s for s in data['statuses'] if s['key']=='rfq')['count']>=1 and data['can']=={'write':True,'samples':True}
    body={'version':row['version'],'country':'Беларусь','language':'Русский','lead_days':21,'moq':50,'pack_size':10}
    r=client.put(f'/v2/supply/suppliers/{sid}',json=body);assert r.status_code==200,r.text
    assert client.put(f'/v2/supply/suppliers/{sid}',json=body).status_code==409
    row=next(i for i in screen(client)['items'] if i['id']==sid);assert (row['country'],row['lead_days'],row['moq'],row['pack_size'])==('Беларусь',21,50,10)
    audit=[a for a in client.get('/audit').json() if a['action']=='supplier.terms_changed'][0]['detail']
    assert audit['after']=={'country':'Беларусь','lead_days':21,'moq':50,'pack_size':10} and 'language' not in audit['before']
    from test_procurement_conditions import terms
    terms(client,product,sid,moq=50,pack_units=10,lead_days=21)
    o=client.post('/purchase-orders',json={'supplier_id':sid,'sku_id':product['id'],'quantity':60,'unit_cost':'200','expected_on':'2030-01-01'});assert o.status_code==201,o.text
    row=next(i for i in screen(client)['items'] if i['id']==sid);assert row['orders']=={'open':1,'sum':'12 000','all':1}
    login(client,'logistician');assert client.get('/v2/supply/suppliers').status_code==403
    login(client,'finance');assert screen(client)['can']['write'] is False
    assert client.put(f'/v2/supply/suppliers/{sid}',json={**body,'version':row['version']}).status_code==403
