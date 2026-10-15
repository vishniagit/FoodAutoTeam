"""One product's order recommendation is the same count as the order list."""
from uuid import uuid4
from test_api import client,login


def test_product_supply_line(client):
    login(client)
    items=client.get('/v2/supply/recommendations').json()['items'];assert items
    listed=items[0];line=client.get(f"/v2/products/{listed['id']}/supply").json()
    keys=('reason','quantity','lead_days','stock','days_stock','supplier_id')
    assert {k:line[k] for k in keys}=={k:listed[k] for k in keys} and line['status']=='active' and not line['enough']
    sku=client.post('/catalog',json={'code':'PS'+uuid4().hex[:6],'name':'Закупка товар','category':'Тест','brand':'','price':'100','cost':'40','channels':[]}).json()['id']
    r=client.get(f'/v2/products/{sku}/supply');assert r.status_code==200,r.text
    assert r.json()['status']!='active' and r.json()['quantity'] is None
    assert client.get('/v2/products/missing/supply').status_code==404
    login(client,'designer');assert client.get(f'/v2/products/{sku}/supply').status_code==403
