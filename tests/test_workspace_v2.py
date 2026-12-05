"""Real-assortment boundaries use synthetic identities and isolated databases."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select,func,update
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.models import SKU,Task,now
from apps.api.marketplace_work_models import MarketplaceAccount as Account,MarketplaceOffer as Offer,MarketplaceFact as Fact,MarketplaceJob as Job,MarketplaceStream as Stream
from apps.api.workspace_models import Supplier,PurchaseOrder
from apps.api.services.assortment import import_assortment
from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
from apps.api.services.workspace_signals import run


def sources(tenant='demo'):
    with Session(app.state.engine) as db:
        a=Account(tenant_id=tenant,provider='wb',account_key='test-wb',label='WB',secret_ref='env:synthetic')
        b=Account(tenant_id=tenant,provider='ozon',account_key='test-ozon',label='Ozon',secret_ref='env:synthetic')
        db.add_all([a,b]);db.flush()
        first=Offer(tenant_id=tenant,account_id=a.id,external_sku='123',article='120100',name='Гранола с клюквой 300 грамм',barcodes=['4600956004280'])
        second=Offer(tenant_id=tenant,account_id=b.id,external_sku='456',article='120100',name='Гранола',barcodes=['4600956004280'])
        db.add_all([first,second]);db.commit();return a.id,b.id,first.id,second.id


def test_name_similarity_requires_decision(client):
    a,_,_,_=sources()
    with Session(app.state.engine) as db:
        db.add(Offer(tenant_id='demo',account_id=a,external_sku='missing',article='',name='Гранола с миндалём',barcodes=[]));db.flush()
        result=import_assortment(db,'demo');db.commit()
        uncertain=next(r for r in result['needs_decision'] if r['reason']=='missing_or_invalid_article')
        assert uncertain['suggestions'][0]['code']=='ST-001'
        assert db.scalar(select(Offer).where(Offer.external_sku=='missing')).sku_id is None


def facts(client):
    a,b,o1,o2=sources();end=moscow_today();start=end-timedelta(days=29)
    with Session(app.state.engine) as db:
        import_assortment(db,'demo');db.flush()
        offers=list(db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))))
        for o in offers:o.unit_factor=1;o.confirmed_by='synthetic-confirmation'
        sku=offers[0].sku_id
        for account,external,quantity,stock in [(a,'123',60,10),(b,'456',30,5)]:
            job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind='sales',since=start,until=end,status='done',next_attempt_at=now());db.add(job);db.flush()
            db.add(Fact(tenant_id='demo',account_id=account,kind='sales',source_id='sale'+account,external_sku=external,day=end,category='sale',amount=Decimal('100.25'),quantity=quantity,raw={},payload_hash='0'*64,job_id=job.id))
            db.add(Fact(tenant_id='demo',account_id=account,kind='stocks',source_id='stock'+account,external_sku=external,day=end,category='quantity' if account==a else 'available_stock_count',amount=None,quantity=stock,warehouse='Warehouse',raw={},payload_hash='0'*64,job_id=job.id))
            from apps.api.workspace_models import SalesDay
            for offset in range(30):
                db.add(SalesDay(tenant_id='demo', sku_id=sku, channel='wb' if account==a else 'ozon', account=account, day=start+timedelta(days=offset), units=quantity//30, stock=stock, revenue=Decimal('0')))
            # Overlapping provider status must not double count stock.
            db.add(Fact(tenant_id='demo',account_id=account,kind='stocks',source_id='otherstock'+account,external_sku=external,day=end,category='valid_stock_count',amount=None,quantity=stock,raw={},payload_hash='0'*64,job_id=job.id))
        db.commit();return sku,a,b


def test_observe_dedupe_and_close_only_confirmed_signal(client):
    sku,a,b=facts(client)
    with Session(app.state.engine) as db:
        r=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S1'));r.mode='observe'
        assert run(db,r)['signals']==1
        assert db.scalar(select(func.count(Task.id)).where(Task.source=='v2.s1'))==0
        r.mode='active';assert run(db,r)['created']==1;db.flush()
        assert run(db,r)['created']==0
        db.execute(update(Fact).where(Fact.kind=='stocks',Fact.category.in_(['quantity','available_stock_count'])).values(quantity=1000))
        assert run(db,r)['closed']==1;db.commit()


def test_stockout_is_one_task_per_product_and_marketplace(client):
    sku,a,b=facts(client)
    # All confirmations need the same covered Moscow day, even near midnight.
    at=datetime.combine(moscow_today(),time(12),tzinfo=ZoneInfo('Europe/Moscow'))
    with Session(app.state.engine) as db:
        db.execute(update(Fact).where(Fact.kind=='stocks').values(updated_at=at))
        # Keep the fixed observation time: the ORM would otherwise stamp the real
        # clock, which is "in the future" before noon in Moscow and reads as stale.
        db.execute(update(Fact).where(Fact.kind=='stocks',Fact.account_id==b).values(quantity=0,updated_at=at))
        # A second empty Ozon warehouse must not raise a second task.
        db.add(Fact(tenant_id='demo',account_id=b,kind='stocks',source_id='stock2',external_sku='456',day=moscow_today(),category='available_stock_count',amount=None,quantity=0,warehouse='Other',raw={},payload_hash='0'*64,job_id='x',updated_at=at))
        old=Task(tenant_id='demo',source='v2.s2',object_ref=b+':456:Warehouse',title='old',role='logistician',priority='high',due_at=now())
        db.add(old);db.flush()
        r=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S2'));r.mode='active'
        checks=0
        def check():
            nonlocal checks
            result=run(db,r,at+timedelta(minutes=checks*6));checks+=1;db.flush();return result
        assert check()['created']==0
        result=check();db.flush()
        assert result['signals']==1 and result['created']==1 and result['closed']==1
        task=db.scalar(select(Task).where(Task.source=='v2.s2',Task.status!='done'))
        assert task.object_ref==sku+':'+b and 'Гранола' in task.title and '30 шт.' in task.title
        assert run(db,r,at+timedelta(minutes=6))['created']==0
        # Below the monthly sales threshold the task closes.
        r.config={'min_sold':31};db.flush();assert check()['closed']==0;assert check()['closed']==1
        r.config={};db.flush();assert check()['created']==0;assert check()['created']==1
        # Sold this week from the seller's own warehouse (FBS): not out of stock.
        for sale in db.scalars(select(Fact).where(Fact.kind=='sales',Fact.account_id==b)):sale.raw={**(sale.raw or {}),'posting':{'delivery_schema':'Fbs'}};sale.day=moscow_today()-timedelta(days=1)
        db.flush();assert check()['closed']==0;assert check()['closed']==1


def test_recommendation_uses_channels_with_known_stock(client):
    sku,a,b=facts(client)
    with Session(app.state.engine) as db:
        db.execute(update(Fact).where(Fact.kind=='stocks',Fact.account_id==a).values(updated_at=now()-timedelta(days=3)))
        db.query(Fact).filter(Fact.kind=='stocks',Fact.account_id==a).delete();db.commit()
    login(client)
    item=next(i for i in client.get('/v2/supply/recommendations').json()['items'] if i['id']==sku)
    # A known Ozon balance cannot establish a safe order with missing WB stock.
    assert item['reason']=='Обновите продажи и остатки всех площадок перед заказом' and item['stock']==5 and item['quantity'] is None
    assert item['estimate_quantity'] is None and not item['parameters_complete']
    assert item['lead_days'] is None and item['moq'] is None
    assert item['note']=='Без учёта WB: нет данных'
    assert item['excluded_accounts'] == [{'provider': 'wb', 'label': 'WB'}]
    assert item['cover']['provider'] == 'ozon'
    assert item['cover']['stock'] == 5
    cover = item['cover']
    assert Decimal(item['days_stock']) == (
        Decimal(cover['stock'] * cover['period_days']) / cover['sold']).quantize(Decimal('.1'))


def test_import_confirms_one_to_one_units_only_for_same_article(client):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        db.add(Offer(tenant_id='demo',account_id=b,external_sku='789',article='999',name='Гранола',barcodes=['4600956004280']));db.flush()
        report=import_assortment(db,'demo');db.commit()
        units={o.external_sku:o.unit_factor for o in db.scalars(select(Offer).where(Offer.tenant_id=='demo'))}
        assert units['123']==1 and units['456']==1 and units['789'] is None and report['units_confirmed']==2


def test_low_stock_is_one_buyer_task_with_current_count(client):
    sku,a,b=facts(client)
    with Session(app.state.engine) as db:
        r=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S1'));r.mode='active'
        assert run(db,r)['created']==1;db.flush()
        task=db.scalar(select(Task).where(Task.source=='v2.s1'))
        assert task.object_ref=='supply' and task.title.startswith('Заказать товары: 1 поз.')
        r.config={'days':21,'lead_days':0};task.title='old';db.flush()
        assert run(db,r)['created']==0 and task.title.startswith('Заказать товары: 1 поз.')


def batch(client):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo',SKU.code=='ST-001'))
        supplier=Supplier(tenant_id='demo',name='New supplier',country='RU',language='ru',status='active',lead_days=14,moq=10,pack_size=5)
        db.add(supplier);db.flush()
        from procurement_fixtures import register
        register(db,'demo',sku.id,supplier.id,lead=14)
        db.commit()
        return {'idempotency_key':str(uuid4()),'items':[{'sku_id':sku.id,'sku_version':sku.version,'supplier_id':supplier.id,'supplier_version':1,'parameter_version':1,'quantity':10,'unit_cost':'100.25','expected_on':str(moscow_today()+timedelta(days=14))}]}


def test_day_role_tasks_and_finance(client):
    login(client,'buyer');r=client.get('/v2/me/day');assert r.status_code==200,r.text
    assert all(t['role']=='buyer' for t in r.json()['tasks'])
    assert not any(k.get('format')=='money' for k in r.json()['kpis'])


def test_sales_drop_uses_complete_weeks_and_skips_out_of_stock_marketplace(client, monkeypatch):
    # The signal logic under test, not the MP2 provisional-day lag (tests/test_mp2.py covers it).
    from apps.api.services import sales_settlement
    monkeypatch.setattr(sales_settlement, 'cutoffs', lambda db, tenant, at=None: dict.fromkeys(('wb', 'ozon', 'ym'), at or sales_settlement.today()))
    a,b,o1,o2=sources();today=moscow_today();n=0
    with Session(app.state.engine) as db:
        import_assortment(db,"demo");db.flush()
        for o in db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))):o.unit_factor=1;o.confirmed_by='synthetic-confirmation'
        sku=db.scalar(select(Offer).where(Offer.id==o1)).sku_id
        for account in (a,b):
            job=Job(tenant_id="demo",account_id=account,stream_id="synthetic",kind="sales",since=today-timedelta(days=40),until=today,status="done",next_attempt_at=now());db.add(job);db.flush()
            external="123" if account==a else "456"
            # 10 a week before, 2 in the last complete week; today is partial and ignored.
            for days,quantity in [(9,10),(16,10),(23,10),(3,0 if account==b else 2),(0,100)]:
                n+=1;db.add(Fact(tenant_id="demo",account_id=account,kind="sales",source_id=f"s{n}",external_sku=external,day=today-timedelta(days=days),category="sale",amount=Decimal(100),quantity=quantity,raw={},payload_hash="0"*64,job_id=job.id))
            if account==b:db.add(Fact(tenant_id="demo",account_id=b,kind="stocks",source_id="empty",external_sku="456",day=today,category="available_stock_count",amount=None,quantity=0,raw={},payload_hash="0"*64,job_id=job.id))
        r=db.scalar(select(Rule).where(Rule.tenant_id=="demo",Rule.code=="S3"));r.mode="active"
        assert run(db,r)["created"]==1
        task=db.scalar(select(Task).where(Task.source=="v2.s3",Task.object_ref.like('week:%')))
        # Ozon is out of stock (rule S2 covers it), so only WB is compared.
        reason=task.sla_snapshot['signal_group']['items'][0]['label']
        assert reason.startswith("Продажи упали на 80 %") and "WB 2 вместо 10" in reason and "OZON" not in reason
        r.config={**r.config,"min_units":50}
        assert run(db,r)["closed"]==1
        # Out of stock everywhere: the drop task closes, S2 owns the cause.
        r.config={**r.config,"min_units":1};assert run(db,r)["created"]==1
        db.add(Fact(tenant_id="demo",account_id=a,kind="stocks",source_id="empty-wb",external_sku="123",day=today,category="quantity",amount=None,quantity=0,raw={},payload_hash="0"*64,job_id=job.id))
        assert run(db,r)["closed"]==1;db.commit()


def test_low_rating_task_names_product_and_flags_safety(client):
    from apps.api.workspace_models import Review
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo').limit(1))
        db.add(Review(tenant_id='demo',channel='WB',source_id='r-low',sku_id=sku.id,text='Плесень внутри',rating=2,status='escalated',safety_flag=True))
        r=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S6')) or Rule(tenant_id='demo',code='S6',config={'rating':3})
        r.mode='active';db.add(r);db.flush()
        assert run(db,r)['created']>=1
        task=db.scalar(select(Task).where(Task.source=='v2.s6',Task.object_ref==db.scalar(select(Review.id).where(Review.source_id=='r-low'))))
        assert task.title==f'Безопасность продукта! Ответить на отзыв 2★ WB · {sku.name}: Плесень внутри'
        db.execute(update(Review).where(Review.source_id=='r-low').values(status='answered'))
        assert run(db,r)['closed']>=1;db.commit()
