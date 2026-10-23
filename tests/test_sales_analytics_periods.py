from datetime import timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.services.price_effect_conclusions import conclusion
from test_api import client, login
from test_stock_signals_v2 import seed
from test_trends_v2 import WB, OZON


def test_exact_dates_equal_previous_period_platforms_active_only_and_cache(client):
    today = moscow_today(); since = today-timedelta(days=12); until = today-timedelta(days=3)
    sku = seed([], [('wb', 12, 3, WB), ('wb', 3, 4, WB), ('wb', 13, 2, WB),
                    ('wb', 23, 9, WB), ('wb', 2, 5, WB), ('ozon', 6, 1, OZON)])
    with Session(app.state.engine) as db:
        account = db.scalar(select(Account).where(Account.tenant_id=='demo', Account.provider=='wb'))
        job = db.scalar(select(Job).where(Job.account_id==account.id, Job.kind=='sales'))
        for status in ['archived', 'draft']:
            product=SKU(tenant_id='demo',code=status,name=status,category='Food',stock=0,price=1000,cost=0,status=status)
            db.add(product);db.flush()
            db.add(Offer(tenant_id='demo',account_id=account.id,external_sku=status,article=status,name=status,sku_id=product.id))
            db.add(Fact(tenant_id='demo',account_id=account.id,kind='sales',source_id=status,external_sku=status,
                day=since,category='sale',amount=50000,quantity=50,raw=WB,payload_hash='0'*64,job_id=job.id))
        db.add(Fact(tenant_id='other',account_id=account.id,kind='sales',source_id='foreign',external_sku='123',
            day=since,category='sale',amount=999000,quantity=999,raw=WB,payload_hash='0'*64,job_id=job.id))
        db.commit()
    login(client)
    data=client.get('/v2/sales/trends',params={'since':str(since),'until':str(until)}).json()
    assert data['since']==str(since) and data['until']==str(until) and data['days']==10
    assert data['previous']=={'since':str(since-timedelta(days=10)),'until':str(since-timedelta(days=1))}
    assert data['active_only'] and [i['id'] for i in data['items']]==[sku]
    item=data['items'][0];assert item['before']==2 and item['after']==8 and item['revenue_after']=='8000'
    assert sum(item['units'][:data['half']])==2 and sum(item['units'][data['half']:])==8
    assert len(data['timeline'])==10 and data['timeline'][0]['values']['wb']['units']==3 and data['timeline'][-1]['values']['wb']['units']==4
    assert sum(p['values']['ozon']['units'] or 0 for p in data['timeline'])==1
    single=client.get('/v2/sales/trends',params={'since':str(until),'until':str(until)}).json()
    assert single['days']==1 and single['items'][0]['after']==4 and len(single['timeline'])==1


def test_missing_days_are_not_zero_sales_or_confirmed_stoppage(client):
    today=moscow_today();sku=seed([], [('wb',8,10,WB)])
    login(client);params={'since':str(today-timedelta(days=7)),'until':str(today-timedelta(days=1))}
    loaded=client.get('/v2/sales/trends',params=params).json()
    assert loaded['items'][0]['status']=='stopped'
    assert all(p['values']['wb']['units']==0 for p in loaded['timeline'])
    with Session(app.state.engine) as db:
        account=db.scalar(select(Account).where(Account.tenant_id=='demo',Account.provider=='wb'))
        for job in db.scalars(select(Job).where(Job.account_id==account.id,Job.kind=='sales')):job.status='failed'
        db.commit()
    missing=client.get('/v2/sales/trends',params=params).json()
    assert not missing['complete'] and missing['items'][0]['id']==sku and missing['items'][0]['status']=='few'
    assert all(p['values']['wb']['units'] is None for p in missing['timeline'])
    assert all(p['values']['ozon']['units']==0 for p in missing['timeline'])


def test_graph_and_product_revenue_preserve_kopecks(client):
    seed([], [('wb',1,3,{'priceWithDisc':'1000.25'})]);login(client)
    day=str(moscow_today()-timedelta(days=1))
    data=client.get('/v2/sales/trends',params={'since':day,'until':day}).json()
    assert data['items'][0]['revenue_after']=='3000.75'
    assert data['timeline'][0]['values']['wb']['revenue']=='3000.75'


def test_current_day_is_preliminary_even_if_a_job_already_finished(client):
    seed([], [('wb',0,3,WB)]);login(client);day=str(moscow_today())
    data=client.get('/v2/sales/trends',params={'since':day,'until':day}).json()
    assert not data['complete'] and data['previous_complete']
    assert data['timeline'][0]['values']['wb']['units']==3
    assert data['timeline'][0]['values']['ozon']['units'] is None


@pytest.mark.parametrize('case',['reverse','future','too_long','invalid'])
def test_period_validation_and_read_permissions(client,case):
    login(client);today=moscow_today();since=until=today
    if case=='reverse':since=today;until=today-timedelta(days=1)
    if case=='future':until=today+timedelta(days=1)
    if case=='too_long':since=today-timedelta(days=366)
    params={'since':'not-a-date' if case=='invalid' else str(since),'until':str(until)}
    assert client.get('/v2/sales/trends',params=params).status_code==422
    login(client,'buyer');assert client.get('/v2/sales/trends').status_code==403


def test_price_conclusions_separate_demand_revenue_and_buyer_exposure():
    move={'price_change':20,'buyer_change':20,'units_change':-20,'revenue_change':10}
    result=conclusion(move,2,2,True)
    assert result['demand']=='down' and result['revenue']=='up' and result['confidence']=='observed'
    assert 'меньшем количестве' in result['text']
    hidden=conclusion({**move,'buyer_change':0.5},2,2,True)
    assert hidden['confidence']=='preliminary' and 'почти не изменилась' in hidden['text']
    early=conclusion({**move,'units_change':None,'revenue_change':None},2,0,True)
    assert early['confidence']=='insufficient' and early['demand']=='unknown'
    partial=conclusion(move,2,1,False)
    assert partial['confidence']=='preliminary' and 'не полностью' in partial['text']
    lower=conclusion({'price_change':-20,'buyer_change':-20,'units_change':10,'revenue_change':-15},2,2,True)
    assert 'не компенсировал' in lower['text']
    flat=conclusion({**move,'units_change':2,'revenue_change':-1},2,2,True)
    assert flat['demand']==flat['revenue']=='flat'
