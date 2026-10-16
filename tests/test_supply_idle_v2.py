"""A product with complete sales showing none and no stock rows has stopped selling; it is not a data gap."""
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import facts
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact as Fact


def test_stopped_product_is_named_not_a_data_gap(client):
    sku,a,b=facts(client)
    with Session(app.state.engine) as db:
        db.query(Fact).filter(Fact.kind.in_(('sales','stocks'))).delete();db.commit()
    login(client)
    item=next(i for i in client.get('/v2/supply/recommendations').json()['items'] if i['id']==sku)
    assert item['idle'] and item['quantity'] is None and item['reason'].startswith('Не продавался 30 дней, на складах площадок нет')
