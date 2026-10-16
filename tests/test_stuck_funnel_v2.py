"""Problem stock on Ozon, rule S16 and the WB funnel of all cards."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceJob as Job,MarketplaceStream as Stream
from apps.api.services.assortment import import_assortment
from apps.api.services.stuck_v2 import main_kind


def job(db,account,kind):
    j=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind=kind,since=moscow_today()-timedelta(days=40),until=moscow_today(),status='done',next_attempt_at=now())
    db.add(j);db.flush();return j.id


def seed_stuck(fresh=True):
    a,b,o1,o2=sources();today=moscow_today()
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        sku=db.scalar(select(Offer).where(Offer.id==o2)).sku_id
        stocks,sales=job(db,b,'stocks'),job(db,b,'sales')
        rows=[('456','ДОМОДЕДОВО_РФЦ','expiring_stock_count',30,['MARKABLE']),('456','ГРИВНО_РФЦ','return_to_seller_stock_count',3,[]),
              ('456','ДОМОДЕДОВО_РФЦ','available_stock_count',5,[]),('456','ГРИВНО_РФЦ','excess_stock_count',0,[]),('999','ГРИВНО_РФЦ','stock_defect_stock_count',4,[])]
        for i,(external,warehouse,category,quantity,tags) in enumerate(rows):
            db.add(Fact(tenant_id='demo',account_id=b,kind='stocks',source_id=f'st{i}',external_sku=external,day=today,category=category,amount=None,quantity=quantity,
                        warehouse=warehouse,raw={'warehouse_name':warehouse,'item_tags':tags},payload_hash='0'*64,job_id=stocks))
        db.add(Fact(tenant_id='demo',account_id=b,kind='sales',source_id='sa',external_sku='456',day=today-timedelta(days=3),category='sale',amount=Decimal(2000),quantity=2,raw={},payload_hash='0'*64,job_id=sales))
        db.add(Stream(tenant_id='demo',account_id=b,kind='stocks',enabled=True,interval_minutes=60,last_success_at=now() if fresh else now()-timedelta(days=3)))
        db.commit()
    return sku


def test_problem_stock_by_kind_with_value_and_warehouses(client):
    sku=seed_stuck()
    login(client);d=client.get('/v2/supply/stuck').json()
    assert d['connected'] and d['loaded'] and d['value_known'] and d['units']==33 and d['unlinked_units']==4
    assert [(k['kind'],k['units'],k['products'],k['value']) for k in d['kinds']]==[('expiring',30,1,'30000'),('return',3,1,'3000')]
    item=d['items'][0]
    assert item['id']==sku and item['kinds']=={'expiring':30,'return':3} and item['kind']=='expiring' and item['available']==5
    assert item['markable'] and item['price']=='1000' and item['value']=='33000'
    assert [(w['name'],w['kind'],w['units']) for w in item['warehouses']]==[('ДОМОДЕДОВО_РФЦ','expiring',30),('ГРИВНО_РФЦ','return',3)]


def test_main_kind_is_the_one_with_most_units():
    assert main_kind({'expiring':1,'return':83})=='return'
    assert main_kind({'other':5,'expiring':5})=='expiring'


def run_s16():
    from apps.api.services.workspace_signals import candidates
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    with Session(app.state.engine) as db:
        rule=Rule(tenant_id='demo',code='S16',mode='active',config={})
        return candidates(db,rule,now())


def test_rule_s16_sets_a_task_per_product_on_fresh_stock(client):
    sku=seed_stuck()
    active,known=run_s16()
    assert sku in known and list(active)==[sku]
    title,priority=active[sku]
    # Expiring stock is high priority; the rule itself is normal.
    assert 'Истекает срок годности — 30 шт., ждёт вывоза — 3 шт. Продать быстрее' in title and priority=='high'


def test_rule_s16_neither_sets_nor_closes_on_stale_stock(client):
    seed_stuck(fresh=False)
    assert run_s16()==({},set())


def card(opens,cart,orders,before=None):
    def step(o,c,n):return {'period':None,'openCount':o,'cartCount':c,'orderCount':n,'orderSum':n*1000,'buyoutCount':n}
    selected,past=step(opens,cart,orders),step(*(before or (opens,cart,orders)))
    selected['period']={'start':'2026-10-08','end':'2026-10-14'};past['period']={'start':'2026-10-01','end':'2026-10-07'}
    return {'product':{'productRating':4.5},'selected':selected,'past':past}


def test_funnel_overview_flags_cards_below_the_usual_conversion(client):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        for external,article,barcode in (('124','120101','4600000000017'),('125','120102','4600000000024'),('126','120103','4600000000031')):
            db.add(Offer(tenant_id='demo',account_id=a,external_sku=external,article=article,name='Товар '+article,barcodes=[barcode]))
        db.flush();import_assortment(db,'demo');db.flush()
        j=job(db,a,'funnel')
        cards={'123':card(1000,200,80,(2000,400,160)),'124':card(1000,180,20),'125':card(1000,50,20),'126':card(50,2,0)}
        for external,raw in cards.items():
            db.add(Fact(tenant_id='demo',account_id=a,kind='funnel',source_id='f'+external,external_sku=external,day=moscow_today()-timedelta(days=1),category='week',amount=None,quantity=None,raw=raw,payload_hash='0'*64,job_id=j))
        ids={o.external_sku:o.sku_id for o in db.scalars(select(Offer).where(Offer.account_id==a))}
        db.commit()
    assert len(set(ids.values()))==4
    login(client);d=client.get('/v2/sales/funnel').json()
    assert d['connected'] and d['period']['now']=={'start':'2026-10-08','end':'2026-10-14'} and d['unlinked']==0
    # Medians of the cards opened at least 100 times: to cart 20, 18, 5 → 18; to order 40, 11.1, 40 → 40.
    assert d['norm']=={'to_cart':18.0,'to_order':40.0,'ready_hours':None}
    flags={i['id']:i['flags'] for i in d['items']}
    assert flags[ids['125']]==['cart'] and flags[ids['124']]==['order'] and flags[ids['123']]==[] and flags[ids['126']]==[]
    assert d['totals']['now']['openCount']==3050 and d['totals']['before']['openCount']==4050
    first=d['items'][0]
    assert first['id']==ids['123'] and any('открывали на 50 % реже' in c for c in first['causes'])


def test_rule_s16_comes_with_the_assortment_and_its_task_opens_product_stock(client):
    sku=seed_stuck()
    login(client)
    rule=next(r for r in client.get('/v2/automation/rules').json()['items'] if r['code']=='S16')
    assert rule['mode']=='active' and rule['role']=='logistician'
    result=next(r for r in client.post('/v2/automation/run').json()['items'] if r['code']=='S16')
    assert result['created']==1 and result['external_writes']==0
    task=next(t for t in client.get('/v2/tasks').json()['items'] if t['source']=='v2.s16')
    assert task['href']=='/products/'+sku+'/stock' and task['source_name']=='S16 · Проблемный запас на Ozon'
    r=client.patch('/v2/automation/rules',json={'code':'S16','version':rule['version'],'mode':'disabled','config':{}});assert r.status_code==200,r.text
