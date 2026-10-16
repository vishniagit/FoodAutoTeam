"""How each product sells on WB against Ozon, and why one side lags."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.services.marketplace_reports import today as moscow_today

money=lambda value:{'amount':str(value),'currency':'RUB'}
OZON={'posting':{'products':[{'sku':456,'quantity':1,'commission':{'sale_amount':money(1000)}}]}}
WB={'priceWithDisc':1000,'finishedPrice':900}


def weeks(units,raw,provider):
    """Units a week over the 4 full weeks of the report, as days ago for the seed."""
    today=moscow_today();until=today-timedelta(days=1)
    last=until-timedelta(days=(until.weekday()+1)%7)
    return [(provider,(today-(last-timedelta(days=7*w+2))).days,1,raw) for w in range(4) for _ in range(units)]


def item(client,sku):
    login(client);r=client.get('/v2/sales/channels');assert r.status_code==200,r.text
    d=r.json();return d,next(x for x in d['items'] if x['id']==sku)


def test_product_selling_worse_on_ozon(client):
    sku=seed([('W1','Москва','POPULAR',10)],weeks(3,WB,'wb')+weeks(1,OZON,'ozon'))
    d,i=item(client,sku)
    wb,ozon=i['channels']
    assert d['connected'] and [p['key'] for p in d['providers']]==['wb','ozon']
    assert i['status']=='weaker' and i['lead']=='wb' and i['lag']=='ozon' and i['ratio']==3.0
    assert wb['units']==12 and wb['buyer_price']=='900' and ozon['units']==4 and ozon['stock']==10 and not ozon['out']
    # 8 units short on Ozon at Ozon's own seller price.
    assert i['gap_units']==8 and i['gap_revenue']==str(8*int(ozon['price'])) and d['gap_revenue']==i['gap_revenue']


def test_lagging_side_out_of_stock(client):
    sku=seed([('W1','Москва','POPULAR',0)],weeks(3,WB,'wb')+weeks(1,OZON,'ozon'))
    _,i=item(client,sku)
    assert i['status']=='no_stock' and i['channels'][1]['out'] and i['gap_units']==8


def test_no_card_on_the_other_marketplace(client):
    sku=seed([],weeks(3,WB,'wb'))
    with Session(app.state.engine) as db:
        for o in db.scalars(select(Offer).where(Offer.external_sku=='456')):o.sku_id=None
        db.commit()
    d,i=item(client,sku)
    assert i['status']=='no_card' and not i['channels'][1]['card'] and i['gap_units']==12
    # No sales on the lagging side: the gap is counted at the leader's price.
    assert i['gap_revenue']=='12000' and {s['key']:s['count'] for s in d['statuses']}['no_card']==1
    login(client,'buyer');assert client.get('/v2/sales/channels').status_code==403
