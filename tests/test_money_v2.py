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
from apps.api.services.payouts_v2 import period_of

money=lambda value:{'amount':str(value),'currency':'RUB'}


def seed(rows,since,until,wb_finance=False):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        for o in db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))):o.unit_factor=1
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id
        jobs={}
        for account,kind in [(a,'sales'),(b,'sales'),(b,'finance')]+([(a,'finance')] if wb_finance else []):
            # wb_finance='queued' leaves the WB finance report loading: its rows exist but cover nothing.
            job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind=kind,since=since,until=until,status='queued' if (account,kind)==(a,'finance') and wb_finance=='queued' else 'done',next_attempt_at=now());db.add(job);db.flush();jobs[account,kind]=job.id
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


def test_revenue_contract_explains_windows_accruals_and_orders(client):
    """The home link opens the same sales period; accruals retain their source."""
    end=moscow_today()-timedelta(days=1);start=end-timedelta(days=29)
    posting={'total_amount':money(630),'posting':{'products':[{'sku':456,'quantity':1,
        'commission':{'sale_amount':money(700),'sale_commission':money(-70)}}]}}
    seed([('wb','sales','123',end,'sale',Decimal(1000),2,{'forPay':800}),
          ('wb','sales','123',end,'return',Decimal(-200),-1,{'forPay':-160}),
          ('ozon','sales','456',end,'sale',Decimal(500),1,{}),
          ('ozon','finance','',end,'unclassified',None,None,posting)],start-timedelta(days=30),end)
    login(client)
    params={'since':str(start),'until':str(end)}
    sales=client.get('/v2/sales/overview',params=params).json()
    home=client.get('/v2/me/metrics',params={'until':str(end)}).json()
    finance=client.get('/v2/finance/overview',params=params).json()
    assert Decimal(home['revenue']['value'])==Decimal(sales['total']['current']['net'])==1300
    assert home['since']==sales['since'] and home['until']==sales['until']
    assert home['revenue']['basis']==sales['revenue_basis']
    assert home['revenue']['period_kind']=='complete_moscow_days'
    assert Decimal(finance['total']['revenue'])==1500
    assert finance['revenue_basis']['key']=='marketplace_accruals_net_returns'
    assert sales['revenue_basis']['key']=='operational_sales_net_returns'
    assert sales['units_basis']=='sold_marketplace_units_before_returns'
    assert home['orders']['unit']=='ordered_marketplace_units'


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
    assert data['total']['profit'] is None and {g['key'] for g in data['gaps']}=={'cost','access:wb','ads_source'}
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
    assert {l['key']:Decimal(l['amount']) for l in wb['lines']}=={'wb_estimate':-300,'ads':-200} and Decimal(wb['payout'])==500
    assert {u['key'] for u in wb['unknown']}=={'logistics','storage','penalties'} and 'реклам' in wb['source']
    assert Decimal(next(p for p in data['products'] if p['id']==sku)['payout'])==500
    gap=next(g for g in data['gaps'] if g['key']=='access:wb')
    assert gap['title']=='Wildberries: нет финансового отчёта' and 'Пока учтены совокупные удержания из продаж и реклама.' in gap['description']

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


def wb_rows(day):
    sale={'rrdId':1,'nmId':123,'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'retailPriceWithDisc':1000,'forPay':700}
    back={**sale,'rrdId':3,'docTypeName':'Возврат','sellerOperName':'Возврат'}
    service=lambda i,op,**money:{'rrdId':i,'nmId':123,'docTypeName':'','sellerOperName':op,'quantity':0,'forPay':0,**money}
    raws=[sale,{**sale,'rrdId':2},back,service(4,'Доставка',deliveryService=80),{**service(5,'Хранение',paidStorage=30),'nmId':0},
          service(6,'Штраф',penalty=50),{**service(7,'Удержание',deduction=100),'bonusTypeName':'Оказание услуг «WB Продвижение», документ №1'}]
    return [('wb','finance',str(r['nmId'] or ''),day,'unclassified',None,None,r) for r in raws]


def test_wb_finance_report_replaces_sales_estimate_and_books_every_withholding(client):
    end=moscow_today();start=end-timedelta(days=29)
    seed(wb_rows(end)+[('wb','sales','123',end,'sale',Decimal(1000),1,{'forPay':700})],start,end,wb_finance=True)
    login(client);data=client.get('/v2/finance/overview').json()
    wb=next(p for p in data['providers'] if p['provider']=='wb')
    assert wb['source']=='финансовый отчёт WB' and wb['unknown']==[] and wb['complete']
    lines={l['key']:Decimal(l['amount']) for l in wb['lines']}
    assert Decimal(wb['revenue'])==1000 and Decimal(wb['payout'])==440
    assert lines=={'commission':Decimal(-300),'logistics':Decimal(-80),'storage':Decimal(-30),'penalties':Decimal(-50),'ads':Decimal(-100)}
    assert not any(g['key']=='access:wb' for g in data['gaps'])


def test_wb_finance_report_is_ignored_until_it_covers_the_period(client):
    end=moscow_today();start=end-timedelta(days=29)
    seed(wb_rows(end)+[('wb','sales','123',end,'sale',Decimal(1000),1,{'forPay':700})],start,end,wb_finance='queued')
    login(client);data=client.get('/v2/finance/overview').json()
    wb=next(p for p in data['providers'] if p['provider']=='wb')
    assert wb['source'].startswith('продажи') and Decimal(wb['payout'])==700 and wb['unknown']
    gap=next(g for g in data['gaps'] if g['key']=='access:wb')
    assert gap['title']=='Wildberries: финансовый отчёт за период ещё загружается'


def test_wb_weekly_payout_uses_the_finance_report_when_the_week_is_covered(client):
    end=moscow_today();day=end-timedelta(days=14)
    seed(wb_rows(day)+[('wb','sales','123',day,'sale',Decimal(1000),1,{'forPay':700})],end-timedelta(days=60),end,wb_finance=True)
    login(client);r=client.get('/v2/finance/payouts');assert r.status_code==200,r.text
    since,_=period_of('wb',day)
    weeks=[i for i in r.json()['items'] if i['provider']=='wb' and i['since']==str(since)]
    assert len(weeks)==1 and Decimal(weeks[0]['amount'])==440 and weeks[0]['without']==[] and weeks[0]['complete']


def test_wb_operations_add_up_to_the_row_payout():
    from apps.api.services.money_v2 import wb_operations
    total,parts,sold=wb_operations({'nmId':5,'docTypeName':'Возврат','sellerOperName':'Возврат','quantity':1,'retailPriceWithDisc':'1000.00','forPay':'700.00'})
    assert total==Decimal(-700) and sold==[('5',Decimal(-1000),-1)] and ('5','commission',Decimal(300)) in parts
    total,parts,_=wb_operations({'nmId':0,'docTypeName':'Продажа','sellerOperName':'Добровольная компенсация при возврате','forPay':'425','additionalPayment':'5'})
    assert total==Decimal(430) and all(group=='compensation' and sku=='' for sku,group,_ in parts)


def test_wb_fees_report_reads_the_finance_report(client):
    end=moscow_today();day=end-timedelta(days=1)
    seed(wb_rows(day),end-timedelta(days=60),end,wb_finance=True)
    login(client);r=client.get('/v2/finance/wb-fees');assert r.status_code==200,r.text
    d=r.json();t=d['total']
    assert d['connected'] and Decimal(t['revenue'])==1000 and Decimal(t['payout'])==440 and t['units']==2 and t['returns']==1
    assert Decimal(t['logistics'])==80 and {l['key'] for l in d['lines']}=={'commission','logistics','storage','penalties','ads'}
    assert d['items'] and d['fbs']['products']==0
    login(client,'analyst');assert client.get('/v2/finance/wb-fees').status_code in (200,403)


def test_returns_use_the_dated_cost_only_when_it_is_unambiguous(client):
    from apps.api.calculation_models import ProductCostVersion
    end=moscow_today();start=end-timedelta(days=29)
    sku=seed([('wb','sales','123',end-timedelta(days=1),'sale',Decimal(1000),2,{'forPay':1400}),
              ('wb','sales','123',end,'return',Decimal(500),1,{'forPay':700})],start,end)

    def version(number,day,cost):
        with Session(app.state.engine) as db:
            db.add(ProductCostVersion(tenant_id='demo',sku_id=sku,version=number,effective_on=day,state='confirmed',unit='шт',currency='RUB',
                unit_cost=Decimal(cost),source_ref='Тест',source_row_id=None,lines=[],snapshot={},request_key=f'r{number}',request_hash=f'{number}'*64,created_by='test'))
            db.commit()
    # One cost for the whole sales history: the return is reversed at it.
    version(1,end-timedelta(days=1),'100')
    login(client);data=client.get('/v2/finance/overview').json()
    row=next(p for p in data['products'] if p['id']==sku)
    assert Decimal(row['cogs'])==100 and Decimal(row['profit'])==600 and Decimal(data['total']['profit'])==600
    assert not {g['key'] for g in data['gaps']}&{'cost','cost_returns'}
    # The cost changed before the return: its sale could be at either price.
    # Owner 17.11.2026: value it at the cost on the return date and say so.
    version(2,end,'120')
    data=client.get('/v2/finance/overview').json()
    row=next(p for p in data['products'] if p['id']==sku)
    assert Decimal(row['cogs'])==80 and Decimal(row['profit'])==620 and Decimal(data['total']['profit'])==620
    assert not {g['key'] for g in data['gaps']}&{'cost','cost_returns'}
    note=next(n for n in data['notes'] if n['key']=='cost_returns_estimated')
    assert note['sku_ids']==[sku] and note['count']==1
    # A superseding version on the same date replaces the earlier one.
    version(3,end,'100')
    data=client.get('/v2/finance/overview').json()
    row=next(p for p in data['products'] if p['id']==sku)
    assert Decimal(row['cogs'])==100 and not data['notes']


def test_wb_report_that_lags_the_period_says_how_far_it_is_loaded(client):
    end=moscow_today();start=end-timedelta(days=29);through=end-timedelta(days=2)
    seed(wb_rows(through)+[('wb','sales','123',end,'sale',Decimal(1000),1,{'forPay':700})],start,end,wb_finance=True)
    with Session(app.state.engine) as db:
        job=db.scalar(select(Job).where(Job.kind=='finance',Job.stream_id=='synthetic',Job.until==end,Job.account_id.in_(select(Fact.account_id).where(Fact.kind=='finance'))))
        job.until=through;db.commit()
    login(client);data=client.get('/v2/finance/overview').json()
    gap=next(g for g in data['gaps'] if g['key']=='access:wb')
    assert gap['title']==f'Wildberries: финансовый отчёт загружен по {through:%d.%m.%Y}'
    assert gap['href']==f'/finance?period=custom&from={start}&to={through}' and gap['action']==f'Показать по {through:%d.%m}'
    assert f'выберите период до {through:%d.%m.%Y}.' in gap['description'] and '{through' not in gap['description']
    # The suggested period is covered by the report.
    data=client.get(f'/v2/finance/overview?since={start}&until={through}').json()
    assert next(p for p in data['providers'] if p['provider']=='wb')['source']=='финансовый отчёт WB'
    assert not any(g['key']=='access:wb' for g in data['gaps'])


def test_days_before_a_proven_account_start_need_no_load(client):
    from datetime import date
    from apps.api.models import now
    from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceFact as Fact
    from apps.api.services import money_v2
    with Session(app.state.engine) as db:
        account = Account(tenant_id='demo', provider='ym', account_key='start-proof', label='Synthetic', secret_ref='synthetic'); db.add(account); db.flush()
        stream = Stream(tenant_id='demo', account_id=account.id, kind='orders', interval_minutes=60); db.add(stream); db.flush()
        def job(kind, since, until):
            row = Job(tenant_id='demo', account_id=account.id, stream_id=stream.id, kind=kind, since=since, until=until, status='done', next_attempt_at=now())
            db.add(row); db.flush(); return row
        sales = job('sales', date(2026, 8, 6), date(2026, 8, 31))
        db.add(Fact(tenant_id='demo', account_id=account.id, kind='sales', source_id='s1', external_sku='x', day=date(2026, 8, 6), category='sale',
                    amount=1, quantity=1, raw={}, payload_hash='h', revision=1, job_id=sales.id)); db.flush()
        # Without a load proving the empty days before 6 August, the month is incomplete.
        assert not money_v2.complete(db, 'demo', account.id, 'sales', date(2026, 8, 1), date(2026, 8, 31))
        job('orders', date(2026, 7, 24), date(2026, 8, 22))
        assert money_v2.complete(db, 'demo', account.id, 'sales', date(2026, 8, 1), date(2026, 8, 31))
        assert money_v2.complete(db, 'demo', account.id, 'sales', date(2026, 7, 1), date(2026, 7, 31))
        assert not money_v2.complete(db, 'demo', account.id, 'sales', date(2026, 9, 1), date(2026, 9, 30))
        db.rollback()

