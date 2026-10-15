"""Who supplies each product: primary, reserve, replacing the primary."""
from datetime import date
from uuid import uuid4
from test_api import client,login


def screen(client):
    r=client.get('/v2/supply/sourcing');assert r.status_code==200,r.text
    return r.json()


def test_primary_reserve_and_replacement(client):
    login(client)
    sku=client.post('/catalog',json={'code':'S'+uuid4().hex[:6],'name':'Снабжение товар','category':'Тест','brand':'','price':'100','cost':'40','channels':[]}).json()['id']
    a=client.post('/suppliers',json={'name':'Основной '+uuid4().hex[:4],'country':'Россия','lead_days':10,'moq':50,'pack_size':10}).json()['id']
    b=client.post('/suppliers',json={'name':'Запасной '+uuid4().hex[:4],'country':'Китай','lead_days':40,'moq':500,'pack_size':50}).json()['id']
    d=screen(client);item=next(i for i in d['items'] if i['sku_id']==sku);sup={s['id']:s for s in d['suppliers']}
    assert item['state']=='none' and d['can']['write'] and d['items'].index(item)<len([i for i in d['items'] if i['state']=='none'])
    put=lambda supplier,body:client.put(f'/supplier-sku-conditions/pair/{sku}/{supplier}',json={'sku_version':item['sku_version'],'supplier_version':sup[supplier]['version'],'state':'active','source_ref':'Переписка','effective_on':date.today().isoformat(),'idempotency_key':str(uuid4()),**body})
    r=put(a,{'version':0,'assignment':'primary','lead_days':12,'moq':60,'pack_units':10});assert r.status_code==200,r.text
    r=put(b,{'version':0,'assignment':'reserve','lead_days':45});assert r.status_code==200,r.text
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    assert item['state']=='covered' and [x['role'] for x in item['bindings']]==['Основной','Резервный'] and item['bindings'][0]['lead_days']==12
    old=item['bindings'][0];new=item['bindings'][1]
    r=put(b,{'version':new['version'],'assignment':'primary','replace_primary':{'binding_id':old['id'],'version':old['version']}});assert r.status_code==200,r.text
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    assert [(x['supplier_id'],x['assignment']) for x in item['bindings']]==[(b,'primary'),(a,'reserve')]
    login(client,'logistician');assert not screen(client)['can']['write']
    login(client,'designer');assert client.get('/v2/supply/sourcing').status_code==403
