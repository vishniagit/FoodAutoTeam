"""Sales and finance overview of the new workspace."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import SKU,now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceJob as Job
from apps.api.services.assortment import import_assortment

money=lambda value:{'amount':str(value),'currency':'RUB'}


def seed(rows,since,until):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        for o in db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))):o.unit_factor=1
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id
        jobs={}
        for account,kind in [(a,'sales'),(b,'sales'),(b,'finance')]:
            job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind=kind,since=since,until=until,status='done',next_attempt_at=now());db.add(job);db.flush();jobs[account,kind]=job.id
        accounts={'wb':a,'ozon':b}
        for i,(provider,kind,external,day,category,amount,quantity,raw) in enumerate(rows):
            account=accounts[provider]
            db.add(Fact(tenant_id='demo',account_id=account,kind=kind,source_id=f'f{i}',external_sku=external,day=day,category=category,amount=amount,quantity=quantity,raw=raw,payload_hash='0'*64,job_id=jobs[account,kind]))
        db.commit()
    return sku


def test_sales_overview_compares_periods_and_keeps_unlinked_offers(client):
    end=moscow_today();start=end-timedelta(days=29);before=start-timedelta(days=5)
    sku=seed([('wb','sales','123',end,'sale',Decimal(1000),2,{}),('wb','sales','123',end,'return',Decimal(-500),-1,{}),
              ('wb','sales','123',before,'sale',Decimal(800),1,{}),('ozon','sales','999',end,'sale',Decimal(300),1,{})],start-timedelta(days=30),end)
    login(client);r=client.get('/v2/sales/overview');assert r.status_code==200,r.text
    data=r.json()
    assert Decimal(data['total']['current']['net'])==800 and data['total']['current']['units']==3 and data['total']['current']['returns']==1
    assert Decimal(data['total']['previous']['net'])==800 and data['complete'] and data['previous_complete']
    product=next(p for p in data['products'] if p['id']==sku)
    assert Decimal(product['revenue'])==500 and Decimal(product['previous_revenue'])==800 and product['units']==2 and product['returns']==1
    assert Decimal(product['channels']['wb']['revenue'])==500
    unlinked=next(p for p in data['products'] if not p['linked'])
    assert unlinked['code']=='999' and Decimal(unlinked['revenue'])==300
    assert sum(Decimal(d.get('wb','0'))+Decimal(d.get('ozon','0')) for d in data['daily'])==800
    assert client.get('/v2/sales/overview?since=2026-01-02&until=2026-01-01').status_code==422


def test_finance_breaks_down_ozon_fees_and_marks_wb_gaps(client):
    end=moscow_today();start=end-timedelta(days=29)
    posting={'accrual_id':1,'date':str(end),'total_amount':money('1105'),'accrued_category':'POSTING','posting':{'products':[{'sku':456,'quantity':2,
        'commission':{'seller_price':money(1000),'sale_amount':money(2000),'sale_commission':money(-800)},
        'delivery':{'services':[{'type_id':32,'accrued':money(-100)}]}}]}}
    item={'accrual_id':2,'date':str(end),'total_amount':money(-20),'accrued_category':'ITEM','item_fees':{'fees':[{'sku':456,'fees':[{'type_id':1,'accrued':money(-20)}]}]}}
    shared={'accrual_id':3,'date':str(end),'total_amount':money(-50),'accrued_category':'NON_ITEM','non_item_fee':{'type_id':41,'accrued':money(-50)}}
    sku=seed([('ozon','finance','',end,'unclassified',None,None,posting),('ozon','finance','',end,'unclassified',None,None,item),('ozon','finance','',end,'unclassified',None,None,shared),
              ('wb','sales','123',end,'sale',Decimal(1000),1,{'forPay':700})],start,end)
    login(client);data=client.get('/v2/finance/overview').json()
    ozon=next(p for p in data['providers'] if p['provider']=='ozon');wb=next(p for p in data['providers'] if p['provider']=='wb')
    lines={l['key']:Decimal(l['amount']) for l in ozon['lines']}
    # The unexplained 5 ₽ stays visible as "other", so the lines add up to the payout.
    assert lines=={'commission':-800,'logistics':-100,'acquiring':-20,'ads':-50,'other':5}
    assert Decimal(ozon['revenue'])==2000 and Decimal(ozon['payout'])==1035 and Decimal(ozon['revenue'])+sum(lines.values())==Decimal(ozon['payout'])
    assert Decimal(wb['payout'])==700 and {u['key'] for u in wb['unknown']}=={'logistics','storage','ads','penalties'}
    assert data['total']['profit'] is None and {g['key'] for g in data['gaps']}=={'cost','access:wb'}
    row=next(p for p in data['products'] if p['id']==sku)
    assert row['units']==3 and Decimal(row['payout'])==1785 and row['profit'] is None
    assert Decimal(next(p for p in data['products'] if p.get('shared'))['payout'])==-50
    assert client.patch('/v2/products/'+sku+'/cost',json={'version':99,'cost':'100'}).status_code==409
    r=client.patch('/v2/products/'+sku+'/cost',json={'version':row['version'],'cost':'100'});assert r.status_code==200,r.text
    data=client.get('/v2/finance/overview').json();row=next(p for p in data['products'] if p['id']==sku)
    assert Decimal(row['cogs'])==300 and Decimal(row['profit'])==1485 and Decimal(data['total']['profit'])==Decimal(1735)-300
    with Session(app.state.engine) as db:assert db.scalar(select(SKU.cost).where(SKU.id==sku))==Decimal(100)
    login(client,'buyer')
    assert client.get('/v2/finance/overview').status_code==403
    assert client.patch('/v2/products/'+sku+'/cost',json={'version':r.json()['version'],'cost':'1'}).status_code==403


def test_finance_counts_wb_ad_spend_once_ads_are_loaded(client):
    end=moscow_today();start=end-timedelta(days=29)
    sku=seed([('wb','sales','123',end,'sale',Decimal(1000),1,{'forPay':700})],start,end)
    with Session(app.state.engine) as db:
        a=db.scalar(select(Offer.account_id).where(Offer.external_sku=='123'))
        job=Job(tenant_id='demo',account_id=a,stream_id='synthetic',kind='ads',since=start,until=end,status='done',next_attempt_at=now());db.add(job);db.flush()
        db.add(Fact(tenant_id='demo',account_id=a,kind='ads',source_id='11:x:123',external_sku='123',day=end,category='11',amount=Decimal(200),quantity=1,raw={},payload_hash='0'*64,job_id=job.id))
        db.commit()
    login(client);data=client.get('/v2/finance/overview').json()
    wb=next(p for p in data['providers'] if p['provider']=='wb')
    # Ad spend is an expense line of WB and of the product; logistics stay unknown.
    assert {l['key']:Decimal(l['amount']) for l in wb['lines']}=={'commission':-300,'ads':-200} and Decimal(wb['payout'])==500
    assert {u['key'] for u in wb['unknown']}=={'logistics','storage','penalties'} and 'реклам' in wb['source']
    assert Decimal(next(p for p in data['products'] if p['id']==sku)['payout'])==500
    gap=next(g for g in data['gaps'] if g['key']=='access:wb')
    assert gap['description'].endswith('Учтены комиссия из продаж и реклама.')

def test_payout_periods_half_month_for_ozon_and_weeks_for_wb(client):
    from apps.api.services.payouts_v2 import period_of
    from datetime import date
    assert period_of('ozon',date(2026,9,15))==(date(2026,9,1),date(2026,9,15)) and period_of('ozon',date(2026,9,16))==(date(2026,9,16),date(2026,9,30))
    assert period_of('wb',date(2026,10,8))==(date(2026,10,5),date(2026,10,11))
    end=moscow_today();start=end-timedelta(days=60)
    seed([('ozon','finance','',end,'unclassified',None,None,{'accrual_id':1,'total_amount':money(100)}),('ozon','finance','',end,'unclassified',None,None,{'accrual_id':2,'total_amount':money(-30)}),
          ('wb','sales','123',end,'sale',Decimal(1000),1,{'forPay':700}),('wb','sales','123',end,'return',Decimal(-1000),-1,{'forPay':-700}),('wb','sales','123',end,'sale',Decimal(500),1,{'forPay':350})],start,end)
    login(client);items=client.get('/v2/finance/payouts').json()['items']
    ozon=next(p for p in items if p['provider']=='ozon');wb=next(p for p in items if p['provider']=='wb')
    assert Decimal(ozon['amount'])==70 and ozon['operations']==2 and not ozon['closed']
    assert Decimal(wb['amount'])==350 and wb['without']==['логистика','хранение','штрафы']
    login(client,'buyer');assert client.get('/v2/finance/payouts').status_code==403
