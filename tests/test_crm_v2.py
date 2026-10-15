"""Customers and deals: stages, history, the next step and the task link back to the deal."""
from datetime import date,timedelta
from uuid import uuid4
from test_api import client,login


def screen(client):
    r=client.get('/v2/sales/clients');assert r.status_code==200,r.text
    return r.json()


def test_clients_deals_history_and_task_link(client):
    login(client)
    name='Кофейни '+uuid4().hex[:6]
    c=client.post('/crm/customers',json={'name':name,'company':'ООО Кофе','phone':'+7 900 000-00-00'});assert c.status_code==201,c.text
    late=(date.today()-timedelta(days=3)).isoformat()
    deal=client.post('/crm/deals',json={'customer_id':c.json()['id'],'title':'Пастила в кофейни','amount':'125000.50','expected_on':late});assert deal.status_code==201,deal.text
    d=screen(client);x=next(i for i in d['deals'] if i['id']==deal.json()['id'])
    assert x['stage_name']=='Новая' and x['next']=='qualified' and x['late'] and x['customer']==name and x['can'] and x['open_steps']==0
    cust=next(i for i in d['customers'] if i['id']==c.json()['id']);assert cust['deals']==1 and cust['open_amount']=='125000.50'
    a=client.post(f"/crm/deals/{x['id']}/activities",json={'kind':'call','text':'Обсудить объём','due_days':2});assert a.status_code==201,a.text
    x=next(i for i in screen(client)['deals'] if i['id']==x['id'])
    assert x['open_steps']==1 and x['history'][0]['kind_name']=='Звонок' and x['history'][0]['task']['open']
    assert client.get('/v2/tasks/'+a.json()['task_id']).json()['href']==f"/sales/clients?step={a.json()['id']}"
    r=client.patch(f"/crm/deals/{x['id']}",json={'version':x['version'],'stage':'lost','reason':'Выбрали другого'});assert r.status_code==200,r.text
    x=next(i for i in screen(client)['deals'] if i['id']==x['id'])
    assert x['stage']=='lost' and not x['late'] and x['open_steps']==0 and x['loss_reason']=='Выбрали другого'
    login(client,'designer');assert client.get('/v2/sales/clients').status_code==403
