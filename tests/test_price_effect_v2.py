"""Price and sales by week, price changes against the marketplace, and WB delivery time in the funnel."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from test_stuck_funnel_v2 import job,card
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact
from apps.api.services.assortment import import_assortment
from apps.api.services.price_effect_v2 import changes,relative,WEEKS
from apps.api.services.funnel_v2 import causes


def weeks(prices,units=None):
    units=units or [7]*len(prices)
    return [[u,Decimal(p)*u if p else Decimal(0),Decimal(0)] for p,u in zip(prices,units)]


def test_a_price_step_that_held_is_a_change():
    found=changes(weeks([100,100,100,110,120,120,120],[7,7,7,7,14,14,14]))
    assert len(found)==1
    c=found[0]
    assert c['week']==3 and c['before']==100 and c['after']==120 and not c['pending']
    assert c['units_before']==7 and c['units_after']==14 and c['revenue_before']==700 and c['revenue_after']==1680


def test_a_one_week_promotion_is_not_a_change():
    assert changes(weeks([100,100,80,100,100]))==[]


def test_a_change_in_the_last_week_is_too_early():
    found=changes(weeks([100,100,100,120]))
    assert len(found)==1 and found[0]['pending'] and found[0]['units_after'] is None


def test_against_the_marketplace():
    assert relative(10,-10)==22.2 and relative(-20,-20)==0 and relative(None,5) is None


def test_price_effect_report_and_product_series(client):
    a,b,o1,o2=sources();until=moscow_today()-timedelta(days=1);start=until-timedelta(days=7*WEEKS-1)
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id;j=job(db,a,'sales')
        # Weeks 5–8 at 100 ₽, 1 a day; week 9 mixed; weeks 10–12 at 120 ₽, 2 a day.
        plan={**{w:(100,1) for w in range(5,9)},9:(110,1),**{w:(120,2) for w in range(10,13)}}
        n=0
        for w,(price,per_day) in plan.items():
            for d in range(7):
                for _ in range(per_day):
                    n+=1;db.add(Fact(tenant_id='demo',account_id=a,kind='sales',source_id=f's{n}',external_sku='123',day=start+timedelta(days=7*w+d),category='sale',
                                     amount=Decimal(price),quantity=1,raw={'priceWithDisc':price,'finishedPrice':price*0.8},payload_hash='0'*64,job_id=j))
        db.commit()
    login(client);d=client.get('/v2/sales/price-effect').json()
    assert d['weeks']==WEEKS and len(d['items'])==1
    m=d['items'][0]
    assert m['id']==sku and m['provider']=='wb' and m['week']==str(start+timedelta(days=63))
    assert m['price_before']=='100' and m['price_after']=='120' and m['price_change']==20.0
    assert m['units_before']=='7.0' and m['units_after']=='14.0' and m['units_change']==100.0 and m['revenue_change']==140.0
    # The only product is the whole marketplace: no better, no worse.
    assert m['market_change']==140.0 and m['versus_market']==0 and m['verdict']=='same'
    one=client.get('/v2/sales/price-effect?sku='+sku).json()
    wb=one['series'][0]
    assert wb['provider']=='wb' and len(wb['weeks'])==WEEKS and wb['weeks'][5]=={'start':str(start+timedelta(days=35)),'end':str(start+timedelta(days=41)),'units':7,'seller':'100','buyer':'80'}
    assert wb['weeks'][0]['seller'] is None and one['items'][0]['id']==sku
    assert client.get('/v2/sales/price-effect?sku=nope').status_code==404
    assert m['conclusion']['demand']=='up' and m['conclusion']['revenue']=='up'
    with Session(app.state.engine) as db:
        from apps.api.models import SKU
        db.get(SKU,sku).status='archived';db.commit()
    active=client.get('/v2/sales/price-effect').json()
    assert active['active_only'] and active['items']==[]
    assert client.get('/v2/sales/price-effect?sku='+sku).json()['items'][0]['id']==sku


def test_long_delivery_is_flagged_and_a_slower_week_is_a_cause(client):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        for external,article,barcode in (('124','120101','4600000000017'),('125','120102','4600000000024')):
            db.add(Offer(tenant_id='demo',account_id=a,external_sku=external,article=article,name='Товар '+article,barcodes=[barcode]))
        db.flush();import_assortment(db,'demo');db.flush();j=job(db,a,'funnel')
        for external,ready,was in (('123',50,50),('124',58,58),('125',120,60)):
            raw=card(1000,150,60);raw['selected']['timeToReady']={'days':ready//24,'hours':ready%24};raw['past']['timeToReady']={'days':was//24,'hours':was%24}
            db.add(Fact(tenant_id='demo',account_id=a,kind='funnel',source_id='f'+external,external_sku=external,day=moscow_today()-timedelta(days=1),category='week',amount=None,quantity=None,raw=raw,payload_hash='0'*64,job_id=j))
        slow=db.scalar(select(Offer.sku_id).where(Offer.account_id==a,Offer.external_sku=='125'))
        db.commit()
    login(client);d=client.get('/v2/sales/funnel').json()
    assert d['norm']['ready_hours']==58
    item=next(i for i in d['items'] if i['id']==slow)
    assert item['flags']==['delivery'] and item['now']['ready_hours']==120
    assert any('доставка стала дольше — 2 дн. 12 ч → 5 дн.' in c for c in item['causes'])
    assert causes({'now':{'openCount':0,'to_cart':None,'to_order':None,'ready_hours':80},'before':{'openCount':0,'to_cart':None,'to_order':None,'ready_hours':70,'cartCount':0,'orderCount':0}})==[]
