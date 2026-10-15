"""Product readiness gathers food info, documents, suppliers and lots per product."""
from datetime import date,timedelta
from uuid import uuid4
from test_api import client,login


def screen(client):
    r=client.get('/v2/products/readiness');assert r.status_code==200,r.text
    return r.json()


def test_readiness_checks_and_rights(client):
    login(client)
    sku=client.post('/catalog',json={'code':'R'+uuid4().hex[:6],'name':'Готовность товар','category':'Тест','brand':'','price':'100','cost':'40','channels':[]}).json()['id']
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    assert [c['key'] for c in item['checks']]==['specs','documents','primary','reserve','lots'] and item['done']==1 and item['checks'][4]['ok']
    t=date.today()
    client.post('/master-data/documents',json={'sku_id':sku,'kind':'declaration','number':'№'+uuid4().hex[:6],'valid_from':(t-timedelta(days=1)).isoformat(),'valid_until':(t+timedelta(days=300)).isoformat(),'file_ref':'https://d.example/x'})
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    docs=next(c for c in item['checks'] if c['key']=='documents');assert docs['ok'] and docs['href'].startswith('/products/documents?doc=')
    d=screen(client);assert d['checks'][0]['label']=='Пищевая информация' and d['checks'][0]['missing']>=1
    login(client,'designer');d=screen(client);keys=[c['key'] for c in d['checks']]
    assert keys==['specs'] and all(len(i['checks'])==1 for i in d['items'])
