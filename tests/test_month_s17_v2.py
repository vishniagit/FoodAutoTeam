"""Month so far and forecast; rule S17 on price rises that buyers saw."""
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from test_stuck_funnel_v2 import job
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact
from apps.api.services.assortment import import_assortment
from apps.api.services import month_v2
from apps.api.services.price_effect_v2 import WEEKS


def daily_sales(first,last,amount=1000):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush();j=job(db,a,'sales');d,n=first,0
        while d<=last:
            n+=1;db.add(Fact(tenant_id='demo',account_id=a,kind='sales',source_id=f'm{n}',external_sku='123',day=d,category='sale',amount=Decimal(amount),quantity=1,raw={},payload_hash='0'*64,job_id=j));d+=timedelta(days=1)
        db.commit()


def test_month_so_far_same_days_and_forecast(client,monkeypatch):
    monkeypatch.setattr(month_v2,'moscow_today',lambda:date(2026,10,15))
    daily_sales(date(2026,8,1),date(2026,10,14))
    login(client);d=client.get('/v2/sales/month').json()
    assert d['month']=='октябрь' and d['since']=='2026-10-01' and d['until']=='2026-10-14' and d['days']==31 and d['elapsed']==14
    assert d['previous']=={'month':'сентябрь','since':'2026-09-01','until':'2026-09-30','same_until':'2026-09-14'}
    t=d['total']
    # 1000 ₽ every day: no weekday pattern, so the rest of the month is 17 × 1000.
    assert t['so_far']=='14000' and t['same_days']=='14000' and t['vs_same_days']==0 and t['daily_rate']=='1000'
    assert t['forecast']=='31000' and t['previous_month']=='30000' and t['vs_previous_month']==3.3
    assert {c['provider'] for c in d['channels']}=={'wb','ozon'}
    assert len(d['by_day'])==31 and d['by_day'][13]=={'day':'2026-10-14','actual':'1000','previous':'1000'} and d['by_day'][14]['actual'] is None and d['by_day'][30]['previous'] is None


def test_on_the_first_day_the_month_before_is_complete(client,monkeypatch):
    monkeypatch.setattr(month_v2,'moscow_today',lambda:date(2026,11,1))
    daily_sales(date(2026,8,1),date(2026,10,31))
    login(client);d=client.get('/v2/sales/month').json()
    assert d['month']=='октябрь' and d['elapsed']==31 and d['total']['forecast']==d['total']['so_far']=='31000'


def seed_rise(buyer_follows=True):
    """Product A (WB 123) raises its price from 100 to 120 ₽ and sells less; product B (WB 124) sells the same."""
    a,b,o1,o2=sources();until=moscow_today()-timedelta(days=1);start=until-timedelta(days=7*WEEKS-1)
    with Session(app.state.engine) as db:
        db.add(Offer(tenant_id='demo',account_id=a,external_sku='124',article='120101',name='Товар Б',barcodes=['4600000000017']))
        db.flush();import_assortment(db,'demo');db.flush();j=job(db,a,'sales')
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id
        plan={**{w:(100,7) for w in range(5,9)},9:(110,5),**{w:(120,3) for w in range(10,13)}}
        n=0
        for w in range(5,13):
            price,units=plan[w]
            for k in range(units):
                n+=1;db.add(Fact(tenant_id='demo',account_id=a,kind='sales',source_id=f'a{n}',external_sku='123',day=start+timedelta(days=7*w+k%7),category='sale',amount=Decimal(price),quantity=1,
                                 raw={'priceWithDisc':price,'finishedPrice':price*0.8 if buyer_follows else 80},payload_hash='0'*64,job_id=j))
            for k in range(20):
                n+=1;db.add(Fact(tenant_id='demo',account_id=a,kind='sales',source_id=f'b{n}',external_sku='124',day=start+timedelta(days=7*w+k%7),category='sale',amount=Decimal(100),quantity=1,
                                 raw={'priceWithDisc':100,'finishedPrice':80},payload_hash='0'*64,job_id=j))
        db.commit()
    return sku


def s17():
    from apps.api.services.workspace_signals import candidates
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    with Session(app.state.engine) as db:
        return candidates(db,Rule(tenant_id='demo',code='S17',mode='active',config={'drop_percent':15}),now())


def test_rule_s17_on_a_rise_buyers_saw_and_revenue_behind_the_marketplace(client):
    sku=seed_rise()
    active,known=s17()
    assert sku+':wb' in known and list(active)==[sku+':wb']
    title=active[sku+':wb']
    assert title.startswith('Цена Wildberries · ') and 'подняли на 20 % (100 → 120 ₽)' in title and 'выручка за 2 недели −48,6 % при −12,6 % у площадки' in title
    login(client);m=next(i for i in client.get('/v2/sales/price-effect').json()['items'] if i['id']==sku)
    assert m['buyer_before']=='80' and m['buyer_after']=='96' and m['buyer_change']==20.0 and m['verdict']=='worse'


def test_rule_s17_skips_a_rise_the_marketplace_discount_absorbed(client):
    sku=seed_rise(buyer_follows=False)
    active,known=s17()
    assert active=={} and sku+':wb' in known


def test_rule_s17_task_opens_product_sales(client):
    sku=seed_rise()
    login(client)
    rule=next(r for r in client.get('/v2/automation/rules').json()['items'] if r['code']=='S17')
    assert rule['mode']=='active' and rule['config']=={'drop_percent':15} and rule['role']=='marketplace_manager'
    result=next(r for r in client.post('/v2/automation/run').json()['items'] if r['code']=='S17')
    assert result['created']==1 and result['external_writes']==0
    task=next(t for t in client.get('/v2/tasks').json()['items'] if t['source']=='v2.s17')
    assert task['href']=='/products/'+sku+'/sales' and task['source_name']=='S17 · Подорожание ухудшило продажи'


def test_one_product_is_still_set_against_the_whole_marketplace(client):
    # The marketplace comes from all its sales, not only from the product asked for.
    sku=seed_rise()
    login(client);m=client.get('/v2/sales/price-effect?sku='+sku).json()['items'][0]
    assert m['market_change']==-12.6 and m['revenue_change']==-48.6 and m['verdict']=='worse'
