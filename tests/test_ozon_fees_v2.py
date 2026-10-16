"""What Ozon keeps from sales: commission, logistics by scheme and the weekly trend."""
from datetime import timedelta
from test_api import client,login
from test_money_v2 import seed,money
from apps.api.services.marketplace_reports import today as moscow_today


def posting(day,units,revenue,commission,delivery,scheme):
    return ('ozon','finance','',day,'unclassified',None,None,{'date':str(day),'total_amount':money(revenue+commission+delivery),'accrued_category':'POSTING',
        'posting':{'delivery_schema':scheme,'products':[{'sku':456,'quantity':units,'commission':{'sale_amount':money(revenue),'sale_commission':money(commission)},
        'delivery':{'services':[{'type_id':32,'accrued':money(delivery)}]}}]}})


def test_fees_per_unit_and_fbs_against_fbo(client):
    end=moscow_today()-timedelta(days=1)
    rows=[posting(end,20,20000,-8000,-3000,'Fbs'),posting(end,10,10000,-4000,-1000,'Fbo'),
          ('ozon','finance','',end,'unclassified',None,None,{'total_amount':money(-300),'accrued_category':'ITEM','item_fees':{'fees':[{'sku':456,'fees':[{'type_id':1,'accrued':money(-300)}]}]}}),
          ('ozon','finance','',end,'unclassified',None,None,{'total_amount':money(-50),'accrued_category':'NON_ITEM','non_item_fee':{'type_id':41,'accrued':money(-50)}}),
          # Older than 28 days: not in the period.
          posting(end-timedelta(days=40),5,5000,-2000,-500,'Fbs')]
    sku=seed(rows,end-timedelta(days=120),end)
    login(client);r=client.get('/v2/finance/ozon-fees');assert r.status_code==200,r.text
    d=r.json();i=next(x for x in d['items'] if x['id']==sku)
    assert i['units']==30 and i['revenue']=='30000' and i['price']=='1000' and i['commission_pct']==40.0
    assert i['logistics']=='4000' and i['logistics_unit']=='133' and i['other']=='300'
    assert i['payout']=='13700' and i['payout_pct']==45.7 and i['payout_unit']=='457'
    # FBS delivery 150 ₽ a unit against FBO 100 ₽: 50 ₽ more on 20 units.
    assert i['schemes']=={'fbs':{'units':20,'logistics_unit':'150'},'fbo':{'units':10,'logistics_unit':'100'}}
    assert i['fbs_diff']=='50' and i['fbs_extra']=='1000' and d['fbs']=={'products':1,'extra':'1000'}
    # The store-wide fee is in the totals only.
    assert d['shared']=='50' and d['total']['other']=='350' and d['total']['payout']=='13650'
    lines={l['key']:l['amount'] for l in d['lines']}
    assert lines=={'commission':'-12000','logistics':'-4000','acquiring':'-300','ads':'-50'}
    assert d['connected'] and d['complete'] and d['days']==28
    login(client,'buyer');assert client.get('/v2/finance/ozon-fees').status_code==403


def test_too_few_units_are_not_compared_and_commission_trend(client):
    end=moscow_today()-timedelta(days=1)
    last=end-timedelta(days=(end.weekday()+1)%7)
    # Eight full weeks: 30 % commission in the first four, 40 % in the last four.
    rows=[posting(last-timedelta(days=7*k+3),1,1000,-400 if k<4 else -300,-100,'Fbo') for k in range(8)]
    rows.append(posting(end,5,5000,-2000,-1000,'Fbs'))
    seed(rows,end-timedelta(days=120),end)
    login(client);d=client.get('/v2/finance/ozon-fees').json()
    assert len(d['weeks'])==8 and d['weeks'][0]['commission_pct']==30.0 and d['weeks'][-1]['commission_pct']==40.0
    assert d['trend']=={'weeks':4,'first':30.0,'last':40.0,'change':10.0}
    # 5 FBS units and at most a few FBO units: below the minimum, no comparison.
    assert d['fbs']=={'products':0,'extra':'0'} and all(i['fbs_diff'] is None for i in d['items'])
