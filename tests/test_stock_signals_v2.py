"""Stock by region, sales signals and actual prices of the new workspace."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import now, Task
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceJob as Job,MarketplaceAccount as Account
from apps.api.services.assortment import import_assortment

money=lambda value:{'amount':str(value),'currency':'RUB'}


def seed(stock,sales):
    a,b,o1,o2=sources();today=moscow_today()
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        for o in db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))):o.unit_factor=1
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id
        accounts={'wb':a,'ozon':b};jobs={}
        for provider,account in accounts.items():
            job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind='sales',since=today-timedelta(days=40),until=today,status='done',next_attempt_at=now());db.add(job);db.flush();jobs[provider]=job.id
        for i,(warehouse,cluster,grade,quantity) in enumerate(stock):
            db.add(Fact(tenant_id='demo',account_id=b,kind='stocks',source_id=f'st{i}',external_sku='456',day=today,category='available_stock_count',amount=None,quantity=quantity,warehouse=warehouse,
                        raw={'cluster_name':cluster,'turnover_grade_cluster':grade,'ads':50},payload_hash='0'*64,job_id=jobs['ozon']))
        for i,(provider,days,quantity,raw) in enumerate(sales):
            db.add(Fact(tenant_id='demo',account_id=accounts[provider],kind='sales',source_id=f'sa{i}',external_sku='123' if provider=='wb' else '456',day=today-timedelta(days=days),
                        category='sale',amount=Decimal(1000),quantity=quantity,raw=raw,payload_hash='0'*64,job_id=jobs[provider]))
        db.commit()
    return sku


def test_stock_by_region_uses_loaded_sales_rate_and_flags_one_region(client):
    sku=seed([('W1','Москва','POPULAR',90),('W2','Казань','SURPLUS',10),('W3','Ростов','WAS_DEFICIT',0)],[('ozon',d,1,{}) for d in range(1,29)])
    login(client);data=client.get('/v2/supply/stock').json()
    item=next(p for p in data['products'] if p['id']==sku and p['provider']=='ozon')
    # The marketplace's own per-warehouse rate (50/day) is not used.
    assert item['available']==100 and Decimal(item['daily'])==1 and item['days']=='100'
    assert item['status']=='one_region' and item['top_region']=='Москва' and item['top_share']==90 and item['deficit_regions']==['Ростов']
    assert data['missing']==['Wildberries'] and data['clusters'][0]=={'provider':'ozon','name':'Москва','available':90,'products':1,'deficit':0}


def test_wb_stock_total_has_no_regions_to_flag(client):
    sku=seed([],[('wb',d,1,{}) for d in range(1,29)])
    with Session(app.state.engine) as db:
        a=db.scalar(select(Account.id).where(Account.provider=='wb'))
        job=db.scalar(select(Job).where(Job.account_id==a)).id
        db.add(Fact(tenant_id='demo',account_id=a,kind='stocks',source_id='wb-total',external_sku='123',day=moscow_today(),category='quantity',amount=None,quantity=40,
                    warehouse='Склады WB',raw={'nmId':123,'chrtId':'all','warehouseId':'wb','warehouseName':'Склады WB','quantity':40},payload_hash='0'*64,job_id=job))
        db.commit()
    login(client);data=client.get('/v2/supply/stock').json()
    item=next(p for p in data['products'] if p['id']==sku and p['provider']=='wb')
    # One total for all WB warehouses is not "everything in one region".
    assert item['available']==40 and item['status']=='ok' and 'Wildberries' not in data['missing']

def test_signals_group_stockouts_drops_and_growth(client, monkeypatch):
    # The signal logic under test, not the MP2 provisional-day lag (tests/test_mp2.py covers it).
    from apps.api.services import sales_settlement
    monkeypatch.setattr(sales_settlement, 'cutoffs', lambda db, tenant, at=None: dict.fromkeys(('wb', 'ozon', 'ym'), at or sales_settlement.today()))
    sku=seed([('W1','Москва','WAS_DEFICIT',0)],[('ozon',d,2,{}) for d in range(8,29)]+[('wb',d,4,{}) for d in range(8,29)]+[('wb',3,2,{})])
    login(client);data=client.get('/v2/sales/signals').json()
    assert [p['id'] for p in data['stockouts']]==[sku]
    # Ozon is out of stock, so only WB is compared: 28 a week usually, 2 now.
    drop=next(p for p in data['drops'] if p['id']==sku)
    assert drop['after']==2 and Decimal(drop['before'])==28 and [c['provider'] for c in drop['channels']]==['wb'] and drop['percent']==-92
    assert data['growth']==[]
    login(client,'buyer');assert client.get('/v2/sales/signals').status_code==403


def test_prices_from_actual_sales_and_finance_fields(client):
    posting={'total_amount':money(500),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'seller_price':money(1000),'sale_amount':money(1000),'sale_price':money(800)}}]}}
    sku=seed([],[('wb',2,1,{'priceWithDisc':1000,'finishedPrice':700,'forPay':650}),('wb',10,1,{'priceWithDisc':900,'finishedPrice':630,'forPay':580}),('ozon',2,1,posting)])
    login(client);items={p['provider']:p for p in client.get('/v2/sales/prices').json()['items'] if p['id']==sku}
    wb,ozon=items['wb'],items['ozon']
    assert wb['seller_price']=='1000' and wb['previous_price']=='900' and wb['price_change']==11.1 and wb['marketplace_discount']==30.0 and wb['payout']=='650' and not wb['includes_logistics']
    assert ozon['buyer_price']=='800' and ozon['payout']=='500' and ozon['payout_share']==50.0 and ozon['cost'] is None
    r=client.patch('/v2/products/'+sku+'/cost',json={'version':ozon['version'],'cost':'200'});assert r.status_code==200,r.text
    ozon=next(p for p in client.get('/v2/sales/prices').json()['items'] if p['id']==sku and p['provider']=='ozon')
    assert ozon['profit']=='300' and ozon['margin']==30.0
    login(client,'buyer');assert client.get('/v2/sales/prices').status_code==403
    login(client,'marketplace_manager');items=client.get('/v2/sales/prices').json()['items']
    assert items and all(not {'cost','profit','margin'}&p.keys() for p in items)
    login(client,'buyer');assert all('cost' not in p for p in client.get('/v2/sales/prices').json().get('items',[]))


def test_morning_brief_compares_yesterday_with_same_weekdays(client):
    sku=seed([('W1','Москва','WAS_DEFICIT',0)],[('wb',1,3,{}),('wb',8,5,{}),('wb',15,5,{}),('wb',22,5,{}),('wb',29,5,{}),('ozon',8,5,{})])
    login(client);data=client.get('/v2/me/brief').json()
    wb=next(p for p in data['providers'] if p['provider']=='wb')
    assert wb['units']==3 and wb['usual_units']==5 and wb['revenue']=='1000.00' and wb['usual_revenue']=='1000' and wb['complete']
    assert data['attention'][0]['key']=='stockouts' and data['attention'][0]['title']=='Нет в наличии на площадках: 1 товар'
    login(client,'buyer');data=client.get('/v2/me/brief').json()
    assert data=={'day':None,'providers':[],'attention':[]}


def test_ozon_sold_from_own_warehouse_is_not_out_of_stock(client):
    fbs={'posting':{'delivery_schema':'Fbs'}}
    sku=seed([('W1','Москва','WAS_DEFICIT',0)],[('ozon',d,1,fbs) for d in range(1,29)])
    login(client);item=next(p for p in client.get('/v2/supply/stock').json()['products'] if p['id']==sku and p['provider']=='ozon')
    assert item['status']=='own' and Decimal(item['daily_own'])==1 and item['own_week']==7
    data=client.get('/v2/sales/signals').json()
    assert [p['id'] for p in data['own_stock']]==[sku] and data['stockouts']==[]


def test_ozon_plan_splits_sales_by_cluster_and_subtracts_stock(client):
    sku=seed([],[('ozon',d,2,{'posting':{'delivery_schema':'Fbo'}}) for d in range(1,29)]);today=moscow_today()
    with Session(app.state.engine) as db:
        b=db.scalar(select(Account.id).where(Account.provider=='ozon'));job=db.scalar(select(Job.id).where(Job.account_id==b))
        for i,(warehouse,cluster,quantity,rate,transit) in enumerate([('W1','Москва',30,3,0),('W2','Москва',10,3,0),('W3','Казань',0,1,4)]):
            db.add(Fact(tenant_id='demo',account_id=b,kind='stocks',source_id=f'p{i}',external_sku='456',day=today,category='available_stock_count',amount=None,quantity=quantity,warehouse=warehouse,
                        raw={'cluster_name':cluster,'ads_cluster':rate,'transit_stock_count':transit,'turnover_grade_cluster':'DEFICIT' if not quantity else 'POPULAR'},payload_hash='0'*64,job_id=job))
        db.commit()
    login(client);data=client.get('/v2/supply/ozon-plan?days=28').json()
    item=next(i for i in data['items'] if i['id']==sku)
    # 2 a day: Moscow 3/4 of demand (1.5 a day, 42 for 28 days, 40 in stock),
    # Kazan 1/4 (14 for 28 days, 4 in transit). Moscow needs 2 — below the minimum.
    lines={l['cluster']:l for l in item['clusters']}
    assert lines['Москва']['available']==40 and lines['Москва']['ship']==0 and lines['Казань']['ship']==10 and lines['Казань']['deficit']
    assert item['ship']==10 and item['own_share']==0 and data['clusters']==[{'name':'Казань','units':10,'products':1}]
    assert client.get('/v2/supply/ozon-plan?days=14').json()['items'][0]['ship']==0
    assert client.get('/v2/supply/ozon-plan?days=10').status_code==422
    login(client,'buyer');assert client.get('/v2/supply/ozon-plan').status_code in (200,403)


def test_prices_show_current_marketplace_price_and_ozon_index(client):
    posting={'total_amount':money(500),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'seller_price':money(1000),'sale_amount':money(1000),'sale_price':money(800)}}]}}
    sku=seed([],[('ozon',2,1,posting)])
    with Session(app.state.engine) as db:
        b=db.scalar(select(Account.id).where(Account.provider=='ozon'));job=db.scalar(select(Job.id).where(Job.account_id==b))
        db.add(Fact(tenant_id='demo',account_id=b,kind='prices',source_id='456',external_sku='456',day=moscow_today(),category='price',amount=Decimal(950),quantity=None,payload_hash='0'*64,job_id=job,
                    raw={'price':{'price':1050,'marketing_seller_price':950,'old_price':2000},'commissions':{'sales_percent_fbo':40},'price_indexes':{'color_index':'RED'},
                         'marketing_actions':{'actions':[{'title':'Октябрь','date_from':'2020-01-01T00:00:00Z','date_to':'2099-01-01T00:00:00Z'},{'title':'Старая','date_from':'2020-01-01','date_to':'2020-02-01'}]}}))
        db.commit()
    login(client);data=client.get('/v2/sales/prices').json();ozon=next(p for p in data['items'] if p['id']==sku and p['provider']=='ozon')
    assert data['current_loaded'] and ozon['current_price']=='1050' and ozon['promo_price']=='950' and ozon['commission_percent']==40
    assert ozon['price_index']=='RED' and ozon['price_index_label']=='невыгодная' and ozon['actions']==['Октябрь']
    assert any(a['key']=='price_index' and a['count']==1 for a in client.get('/v2/me/brief').json()['attention'])


def test_price_index_options_lower_ozon_or_raise_wb(client):
    posting={'total_amount':money(500),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'seller_price':money(1100),'sale_amount':money(1100),'sale_price':money(800)}}]}}
    sku=seed([],[('ozon',2,1,posting),('wb',2,1,{'priceWithDisc':1000,'finishedPrice':700,'forPay':700})])
    with Session(app.state.engine) as db:
        ids={p:db.scalar(select(Account.id).where(Account.provider==p)) for p in ('wb','ozon')}
        job=db.scalar(select(Job.id).where(Job.account_id==ids['ozon']))
        index={'color_index':'RED','external_index_data':{'min_price':700,'price_index_value':1.1},'self_marketplaces_index_data':{'min_price':700,'price_index_value':1.1}}
        db.add(Fact(tenant_id='demo',account_id=ids['ozon'],kind='prices',source_id='456',external_sku='456',day=moscow_today(),category='price',amount=Decimal(1100),quantity=None,payload_hash='0'*64,job_id=job,
                    raw={'price':{'price':1100,'marketing_seller_price':1100},'price_indexes':index}))
        db.add(Fact(tenant_id='demo',account_id=ids['wb'],kind='prices',source_id='123',external_sku='123',day=moscow_today(),category='price',amount=Decimal(1000),quantity=None,payload_hash='0'*64,job_id=job,
                    raw={'sizes':[{'price':2000,'discountedPrice':1000}]}))
        db.commit()
    login(client);data=client.get('/v2/sales/prices/index').json()
    item=next(i for i in data['items'] if i['id']==sku)
    assert item['external_source']=='own' and item['buyer_price']=='770' and data['own_source']==1
    # Ozon keeps 500 of 1100: lowering to 1000 costs 45 a unit.
    assert item['ozon']=={'price':1000,'change':-100,'payout_change':-45,'weekly':-45}
    # WB keeps 70 %: raising 1000 to 1100 adds 70 a unit.
    assert item['wb']['price']==1100 and item['wb']['payout_change']==70
    login(client,'buyer');assert client.get('/v2/sales/prices/index').status_code==403


def test_drop_lists_probable_causes(client):
    posting={'total_amount':money(500),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'seller_price':money(1000),'sale_amount':money(1000),'sale_price':money(800)}}]}}
    sku=seed([('W1','Москва','POPULAR',95),('W2','Казань','DEFICIT',5)],[('ozon',d,3,posting) for d in range(8,29)]+[('ozon',2,1,posting)])
    with Session(app.state.engine) as db:
        b=db.scalar(select(Account.id).where(Account.provider=='ozon'));job=db.scalar(select(Job.id).where(Job.account_id==b))
        db.add(Fact(tenant_id='demo',account_id=b,kind='prices',source_id='456',external_sku='456',day=moscow_today(),category='price',amount=Decimal(1000),quantity=None,payload_hash='0'*64,job_id=job,
                    raw={'price':{'price':1300},'price_indexes':{'color_index':'RED'}}))
        for i,rating in enumerate((1,2,5)):
            db.add(Fact(tenant_id='demo',account_id=b,kind='reviews',source_id=f'r{i}',external_sku='456',day=moscow_today()-timedelta(days=3),category='review',amount=None,quantity=rating,payload_hash='0'*64,job_id=job,raw={}))
        db.commit()
    login(client);drop=next(p for p in client.get('/v2/sales/signals').json()['drops'] if p['id']==sku)
    assert drop['causes']==['Ozon: 95 % остатка в одном регионе (Москва)','Ozon: цена сейчас 1300 ₽ — выше, чем продавали (1000 ₽)','Ozon: индекс цены «невыгодная» — Ozon показывает реже','2 отзыва на 1–3★ за 2 недели из 3']


def test_settings_overview_lists_streams_rules_and_owner_items(client):
    from apps.api.marketplace_work_models import MarketplaceStream as Stream
    sku=seed([],[('wb',2,1,{})])
    with Session(app.state.engine) as db:
        wb=db.scalar(select(Account.id).where(Account.provider=='wb'))
        db.add(Stream(tenant_id='demo',account_id=wb,kind='stocks',interval_minutes=60,enabled=True,error='Ключ отклонён или не имеет права на чтение отчёта.'))
        db.add(Stream(tenant_id='demo',account_id=wb,kind='sales',interval_minutes=60,enabled=True,last_success_at=now()))
        db.add(Task(tenant_id='demo',source='v2.s3',object_ref=sku,title='t',role='marketplace_manager',priority='high',due_at=now()))
        db.commit()
    login(client);data=client.get('/v2/settings/overview').json()
    states={(s['provider'],s['kind']):s['state'] for s in data['streams']}
    assert states[('wb','stocks')]=='error' and states[('wb','sales')]=='ok' and data['streams'][0]['kind']=='stocks'
    keys=[o['key'] for o in data['owner']]
    assert keys[0]=='wb_token' and 'cost' in keys and 'people' in keys and data['rules'] and len(data["rules"])==13


def test_sales_only_price_preview_coefficients_history_and_change_task(client):
    posting={'total_amount':money(500),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'seller_price':money(1100),'sale_amount':money(1100),'sale_price':money(800)}}]}}
    sku=seed([],[('ozon',2,1,posting),('wb',2,1,{'priceWithDisc':1000,'finishedPrice':700,'forPay':700}),('wb',20,1,{'priceWithDisc':900,'finishedPrice':630,'forPay':630})])
    with Session(app.state.engine) as db:
        ids={p:db.scalar(select(Account.id).where(Account.provider==p)) for p in ('wb','ozon')}
        job=db.scalar(select(Job.id).where(Job.account_id==ids['ozon']))
        index={'color_index':'RED','external_index_data':{'min_price':700,'price_index_value':1.1},'self_marketplaces_index_data':{'min_price':700,'price_index_value':1.1}}
        db.add(Fact(tenant_id='demo',account_id=ids['ozon'],kind='prices',source_id='456',external_sku='456',day=moscow_today(),category='price',amount=Decimal(1100),quantity=None,payload_hash='0'*64,job_id=job,
                    raw={'price':{'price':1100,'marketing_seller_price':1100},'commissions':{'sales_percent_fbo':40},'price_indexes':index}))
        db.commit()
    login(client,'marketplace_manager');data=client.get('/v2/sales/prices/'+sku+'/preview').json()
    wb,ozon=data['channels']
    assert wb['provider']=='wb' and wb['keep']=='0.7000' and wb['fixed']=='0' and wb['units_week']==1
    # Ozon keeps 60 % after commission; delivery is the fixed rest: 1100 × 0.6 − 500.
    assert ozon['keep']=='0.6000' and ozon['fixed']=='160' and ozon['realised']=='1.0000' and ozon['index']['wb_price']=='1000'
    weeks=data['history'];assert len(weeks)==8 and weeks[-1]['channels']['wb']=={'units':1,'price':'1000'} and weeks[-3]['channels']['wb']['price']=='900'
    assert client.get('/v2/sales/prices/missing/preview').status_code==404
    r=client.post('/v2/sales/prices/'+sku+'/task',json={'provider':'ozon','price':1000,'note':'Выровнять индекс, пишите test@example.com'})
    assert r.status_code==200,r.text
    assert r.json()['external_writes']==0
    assert '1100 → 1000 ₽' in r.json()['title'] and '[EMAIL]' in r.json()['title']
    again=client.post('/v2/sales/prices/'+sku+'/task',json={'provider':'ozon','price':990}).json()
    assert again['task_id']==r.json()['task_id'] and again['title'].endswith('1100 → 990 ₽')
    with Session(app.state.engine) as db:
        task=db.get(Task,again['task_id']);assert task.role=='marketplace_manager' and task.source=='v2.price'
    login(client)
    financial={row['provider']:row for row in client.get('/v2/sales/prices/'+sku+'/preview').json()['channels']}
    assert financial['wb']['current_price'] is None
    assert financial['ozon']['index']['wb_price'] is None  # The old WB sale is not a current comparison price.
    login(client,'buyer');assert client.get('/v2/sales/prices/'+sku+'/preview').status_code==403
    assert client.post('/v2/sales/prices/'+sku+'/task',json={'provider':'ozon','price':1000}).status_code==403


def test_finance_price_preview_retains_offer_without_current_price(client):
    sku=seed([],[('wb',2,1,{'priceWithDisc':1000,'finishedPrice':700,'forPay':700})])
    login(client)
    response=client.get('/v2/sales/prices/'+sku+'/preview')
    assert response.status_code==200,response.text
    wb=next(row for row in response.json()['channels'] if row['provider']=='wb')
    assert wb['current_price'] is None and wb['payout'] is None
    assert wb['keep'] is None and wb['fixed'] is None and not wb['complete']
    assert any(action['label']=='Обновить цену' for action in wb['missing_actions'])
    task=client.post('/v2/sales/prices/'+sku+'/task',json={'provider':'wb','price':1100})
    assert task.status_code==422 and 'текущую цену' in task.json()['detail']
