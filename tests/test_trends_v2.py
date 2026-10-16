"""Products growing, falling, new or no longer selling, with stock on the marketplace warehouses."""
from datetime import timedelta
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.services.trends_v2 import status

money=lambda value:{'amount':str(value),'currency':'RUB'}
OZON={'posting':{'products':[{'sku':456,'quantity':1,'commission':{'sale_amount':money(1000)}}]}}
WB={'priceWithDisc':1000}


def ago(week,units,raw,provider):
    """Sales in one of the 8 full weeks (0 is the oldest), as days ago for the seed."""
    today=moscow_today();until=today-timedelta(days=1)
    last=until-timedelta(days=(until.weekday()+1)%7);start=last-timedelta(days=55)
    day=start+timedelta(days=7*week+2)
    return [(provider,(today-day).days,1,raw)]*units


def test_status_of_weekly_units():
    assert status([3,3,3,3,6,6,6,6])=='up' and status([6,6,6,6,3,3,3,3])=='down' and status([5,5,5,5,5,5,6,5])=='steady'
    assert status([0,0,0,0,2,2,2,2])=='new' and status([3,3,3,3,1,1,0,0])=='stopped' and status([1,1,1,1,1,1,1,1])=='few'


def test_growing_product_with_little_stock(client):
    # WB 3 then 6 a week, Ozon 2 then 6 a week: 20 → 48 units, +140 %.
    sales=[s for w in range(8) for s in ago(w,3 if w<4 else 6,WB,'wb')+ago(w,2 if w<4 else 6,OZON,'ozon')]
    sku=seed([('W1','Москва','POPULAR',10)],sales)
    login(client);r=client.get('/v2/sales/trends');assert r.status_code==200,r.text
    d=r.json();i=next(x for x in d['items'] if x['id']==sku)
    assert i['status']=='up' and i['before']==20 and i['after']==48 and i['change']==140 and i['units']==[5]*4+[12]*4
    ozon=next(c for c in i['channels'] if c['provider']=='ozon')
    # 10 on Ozon's warehouses at 12 units in the last two weeks: 11 days.
    assert ozon['stock']==10 and ozon['days']==11 and ozon['change']==200 and i['short'] and d['short']==1
    assert {s['key']:s['count'] for s in d['statuses']}['up']==1 and len(d['weeks'])==8


def test_stopped_product_that_ran_out(client):
    sku=seed([('W1','Москва','POPULAR',0)],[s for w in range(4) for s in ago(w,3,OZON,'ozon')])
    login(client);d=client.get('/v2/sales/trends').json();i=next(x for x in d['items'] if x['id']==sku)
    assert i['status']=='stopped' and i['out_of_stock'] and i['channels'][0]['out'] and i['after']==0 and d['items'][0]['id']==sku
    login(client,'buyer');assert client.get('/v2/sales/trends').status_code==403
