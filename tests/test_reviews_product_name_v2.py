"""A review of a product added by hand (no marketplace offer) still shows the product name."""
from uuid import uuid4
from test_api import client,login


def test_review_of_product_without_offer_has_its_name(client):
    login(client)
    code="N"+uuid4().hex[:8]
    sku=client.post("/catalog",json={"code":code,"name":"Батончик ручной","category":"Батончики","brand":"","price":"100","cost":"40","channels":[]}).json()
    r=client.post("/reviews",json={"source_id":"n-"+code,"channel":"WB","sku_id":sku["id"],"text":"Вкусно","rating":5});assert r.status_code==201,r.text
    item=next(i for i in client.get("/v2/sales/reviews").json()["open"] if i["id"]==r.json()["id"])
    assert item["name"]=="Батончик ручной" and item["code"]==code.upper() and item["sku_id"]==sku["id"]
