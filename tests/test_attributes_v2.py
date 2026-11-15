"""Handling notes by product: values with sources, stale after the product changes, owner roles."""
from datetime import date
from uuid import uuid4
from test_api import client,login


def screen(client):
    r=client.get('/v2/products/attributes');assert r.status_code==200,r.text
    return r.json()


def test_attributes_listing_stale_and_roles(client):
    login(client)
    code='A'+uuid4().hex[:6]
    sku=client.post('/catalog',json={'code':code,'name':'Особенности товар','category':'Тест','brand':'','price':'100','cost':'40','channels':[]}).json()['id']
    d=screen(client);item=next(i for i in d['items'] if i['sku_id']==sku)
    assert item['state']=='empty' and item['filled']==0 and len(d['keys'])==11 and all(k['may_write'] for k in d['keys'])
    body={'version':0,'sku_version':item['sku_version'],'value':12,'owner_role':'logistician','source_kind':'supplier_document','source_ref':'Спецификация поставщика',
          'effective_on':date.today().isoformat(),'idempotency_key':str(uuid4())}
    r=client.put(f'/sku-attributes/{sku}/attributes/pallet_capacity_units',json=body);assert r.status_code==200,r.text
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    v=item['values']['pallet_capacity_units']
    assert item['state']=='filled' and v['value']==12 and v['source']=='Документ поставщика' and not v['stale']
    r=client.put('/catalog/'+sku,json={'version':item['sku_version'],'code':code,'name':'Особенности товар 2','category':'Тест','price':'100','cost':'40','stock':0});assert r.status_code==200,r.text
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    assert item['state']=='stale' and item['stale']==['pallet_capacity_units']
    login(client,'designer');keys={k['key']:k['may_write'] for k in screen(client)['keys']}
    assert keys['visual_brief'] and not keys['pallet_capacity_units']
