"""Food information by product: missing fields, energy check, confirmation."""
from uuid import uuid4
from test_api import client,login


def screen(client):
    r=client.get('/v2/products/specs');assert r.status_code==200,r.text
    return r.json()


def test_spec_states_and_energy_check(client):
    login(client)
    sku=client.post('/catalog',json={'code':'F'+uuid4().hex[:6],'name':'Батончик КБЖУ','category':'Батончики','brand':'','price':'100','cost':'40','channels':[]}).json()['id']
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku);assert item['state']=='empty' and item['version']==0
    full={'ingredients':'Финики, орехи','allergens':['Орехи'],'energy_kcal':'400','protein_g':'10','fat_g':'20','carbs_g':'45','net_weight_g':'40','shelf_life_days':180,
          'storage':'При температуре до 25 °C','manufacturer_name':'ООО Батончик','manufacturer_address':'Москва'}
    r=client.put('/food-specs/'+sku,json={'version':0,**{k:full[k] for k in ('ingredients','energy_kcal','protein_g','fat_g','carbs_g')}});assert r.status_code==200,r.text
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku)
    assert item['state']=='partial' and 'аллергены' in item['missing_names'] and item['energy_gap']==0 and screen(client)['items'][0]['state']=='partial'
    r=client.put('/food-specs/'+sku,json={'version':item['version'],**full,'energy_kcal':'300'});assert r.status_code==200,r.text
    item=next(i for i in screen(client)['items'] if i['sku_id']==sku);assert item['state']=='unconfirmed' and item['energy_gap']==25
    r=client.put('/food-specs/'+sku,json={'version':item['version'],**full,'facts_confirmed':True});assert r.status_code==200,r.text
    d=screen(client);item=next(i for i in d['items'] if i['sku_id']==sku)
    assert item['state']=='complete' and item['missing']==[] and 'Орехи' in d['allergens'] and d['can']['write']
    login(client,'designer');assert not screen(client)['can']['write']
