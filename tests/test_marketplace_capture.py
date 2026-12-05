"""Marketplace capture scenarios using synthetic source responses."""
import asyncio
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceFact as Fact
from apps.api.services import marketplace_work as service
from apps.api.connectors.marketplace_work import fetch_page, request_interval
from apps.api.connectors.http import ResponseError
from test_api import client, login
from test_marketplace_work import DAY, setup, capture, due, wb, finish, FakeClient


def feedback(identity,rating,text='Вкусно',answer=None,nm=123):
    return {'id':identity,'productValuation':rating,'text':text,'pros':'','cons':'','createdDate':str(DAY)+'T09:00:00Z','userName':'Покупатель','state':'none',
            'answer':{'text':answer} if answer else None,'productDetails':{'nmId':nm,'supplierArticle':'ST-001','productName':'Synthetic product'}}


def test_wb_reviews_unanswered_first_then_answered_since_window():
    source=FakeClient({'data':{'feedbacks':[feedback('f1',5)]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','reviews',DAY,DAY,{},client=source))
    assert not done and cursor=={'answered':True,'skip':0} and source.calls[0]==('/api/v1/feedbacks',{'isAnswered':'false','take':1000,'skip':0,'order':'dateDesc'})
    rows,cursor,done=asyncio.run(fetch_page('wb','reviews',DAY,DAY,cursor,client=source))
    assert done and source.calls[1][1]['isAnswered']=='true' and source.calls[1][1]['dateFrom']==1791590400
    with pytest.raises(ResponseError):asyncio.run(fetch_page('wb','reviews',DAY,DAY,{},client=FakeClient({'data':{}})))


def test_price_pages_for_both_marketplaces():
    source=FakeClient({'data':{'listGoods':[{'nmID':1,'sizes':[{'price':200,'discountedPrice':100}]}]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','prices',DAY,DAY,{},client=source))
    assert done and cursor=={'offset':1} and source.calls[0]==('/api/v2/list/goods/filter',{'limit':1000,'offset':0})
    source=FakeClient({'items':[{'offer_id':'A'}]*1000,'cursor':'next'})
    rows,cursor,done=asyncio.run(fetch_page('ozon','prices',DAY,DAY,{},client=source))
    assert not done and cursor=={'cursor':'next'} and source.calls[0][1]=={'filter':{'visibility':'ALL'},'limit':1000,'cursor':''}
    with pytest.raises(ResponseError):asyncio.run(fetch_page('ozon','prices',DAY,DAY,cursor,client=source))


def test_prices_capture_is_a_snapshot_per_offer(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        for sku,article in (('111','ART-1'),('112','ART-1')):db.add(Offer(tenant_id='demo',account_id=accounts['ozon']['id'],external_sku=sku,article=article))
        db.commit()
    ozon=lambda article,price:{'offer_id':article,'product_id':9,'price':{'price':price,'marketing_seller_price':price-10,'old_price':price*2},
        'commissions':{'sales_percent_fbo':40},'price_indexes':{'color_index':'RED'},'marketing_actions':{'actions':[]}}
    finish(capture(client,accounts['ozon'],'prices'),[ozon('ART-1',500),ozon('NEW',300)])
    with Session(app.state.engine) as db:
        facts={f.external_sku:f for f in db.scalars(select(Fact).where(Fact.kind=='prices'))}
        # One Ozon article sold under two Ozon SKUs: both get the price.
        assert set(facts)=={'111','112','product:9'} and facts['111'].amount==Decimal(490)
    finish(capture(client,accounts['ozon'],'prices'),[ozon('ART-1',600)])
    with Session(app.state.engine) as db:
        assert {f.external_sku:f.amount for f in db.scalars(select(Fact).where(Fact.kind=='prices'))}=={'111':Decimal(590),'112':Decimal(590)}
    finish(capture(client,accounts['wb'],'prices'),[{'nmID':123,'discount':50,'sizes':[{'price':1000,'discountedPrice':500}]}])
    with Session(app.state.engine) as db:
        assert db.scalar(select(Fact.amount).where(Fact.kind=='prices',Fact.external_sku=='123'))==Decimal(500)
    with pytest.raises(AssertionError):finish(capture(client,accounts['wb'],'prices'),[{'nmID':124,'sizes':[]}])


def test_wb_questions_unanswered_first_then_answered_since_window():
    client=FakeClient({'data':{'questions':[{'id':'q1','text':'?','createdDate':'2026-10-01T10:00:00Z'}]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','questions',DAY,DAY,{},client=client))
    assert not done and cursor=={'answered':True,'skip':0} and client.calls[0][0]=='/api/v1/questions' and client.calls[0][1]['isAnswered']=='false'
    rows,cursor,done=asyncio.run(fetch_page('wb','questions',DAY,DAY,cursor,client=client))
    assert done and client.calls[1][1]['isAnswered']=='true' and 'dateFrom' in client.calls[1][1]


def test_wb_ads_list_then_statistics_by_fifty():
    groups={'adverts':[{'type':9,'status':9,'count':1,'advert_list':[{'advertId':1,'changeTime':'2025-01-01T00:00:00+03:00'}]},
                       {'type':9,'status':7,'count':2,'advert_list':[{'advertId':2,'changeTime':str(DAY)+'T10:00:00+03:00'},{'advertId':3,'changeTime':'2025-01-01T00:00:00+03:00'}]},
                       {'type':8,'status':8,'count':1,'advert_list':[{'advertId':4,'changeTime':str(DAY)+'T10:00:00+03:00'}]}]}
    listing=FakeClient(groups)
    rows,cursor,done=asyncio.run(fetch_page('wb','ads',DAY,DAY,{},client=listing))
    # Active campaigns always; completed ones only if they ran in the window; declined never.
    assert rows==[] and not done and cursor=={'stage':'stats','ids':[1,2],'offset':0} and listing.calls[0][0]=='/adv/v1/promotion/count'
    stats=FakeClient([{'advertId':1,'days':[]}])
    rows,cursor,done=asyncio.run(fetch_page('wb','ads',DAY,DAY,cursor,client=stats))
    assert done and stats.calls[0]==('/adv/v3/fullstats',{'ids':'1,2','beginDate':str(DAY),'endDate':str(DAY)})
    assert asyncio.run(fetch_page('wb','ads',DAY,DAY,{'stage':'stats','ids':[1],'offset':0},client=FakeClient(None)))[0]==[]
    assert request_interval('wb','ads')>=3600


def test_status_hides_streams_that_can_never_load(client,monkeypatch):
    from apps.api.connectors.marketplace_work import CONTRACTS
    setup(client,monkeypatch)
    r=client.get('/v2/integrations/status');assert r.status_code==200,r.text
    shown={(i['provider'],i['kind']) for i in r.json()['items']}
    # Supported but unverified optional sources are visible as switched off.
    assert ('wb','questions') in shown and ('wb','funnel') in shown and not shown-set(CONTRACTS)
    assert ('ozon','reviews') in shown and ('ozon','ads') not in shown and ('ozon','funnel') in shown
    # A stream paused with an old error is shown as off, not as a failed load.
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).join(Account,Account.id==Stream.account_id).where(Account.provider=='wb',Stream.kind=='finance'))
        stream.enabled,stream.error=False,'Ключ отклонён или не имеет права на чтение отчёта.';db.commit()
    items={(i['provider'],i['kind']):i for i in client.get('/v2/integrations/status').json()['items']}
    assert items['wb','finance']['status']=='off' and items['wb','finance']['has_error']


def test_saved_page_resets_attempts_so_backoff_counts_failures_only(client,monkeypatch):
    from apps.api.connectors.http import TransientError
    account=setup(client,monkeypatch)['ozon']
    job_id=capture(client,account,'sales',DAY,DAY+timedelta(days=2))
    with Session(app.state.engine) as db:db.get(Job,job_id).attempts=40;db.commit()
    due();lease=service.claim_job(app.state.engine)
    async def page(*args,**kwargs):return [], {'day':str(DAY+timedelta(days=1)),'last_id':''}, False
    with patch.object(service,'fetch_page',page):assert asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:assert db.get(Job,job_id).attempts==0
    due();lease=service.claim_job(app.state.engine)
    async def down(*args,**kwargs):raise TransientError('network_unavailable')
    with patch.object(service,'fetch_page',down):assert not asyncio.run(service.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:
        job=db.get(Job,job_id)
        # One failure after progress waits about a minute, not an hour.
        assert job.status=='retry' and job.attempts==1 and (service.instant(job.next_attempt_at)-now()).total_seconds()<120
        # A single network error is not yet a task for the administrator.
        assert not db.scalar(select(Task).where(Task.source=='marketplace_sync',Task.status!='done'))


def test_source_outage_retried_by_the_job_is_not_a_worker_failure(client,monkeypatch):
    from apps.api.connectors.http import TransientError
    account=setup(client,monkeypatch)['ozon'];job_id=capture(client,account,'sales',DAY,DAY+timedelta(days=2))
    async def down(*args,**kwargs):raise TransientError('source_unavailable',500)
    with patch.object(service,'fetch_page',down):
        due();assert service.tick(app.state.engine)=={'processed':1,'failed':0,'deferred':0,'retried':1}
        # The third failure in a row needs a person: the worker reports it.
        with Session(app.state.engine) as db:db.get(Job,job_id).attempts=2;db.commit()
        due();assert service.tick(app.state.engine)['failed']==1



def test_request_limit_does_not_count_toward_the_outage_threshold(client,monkeypatch):
    from apps.api.connectors.http import RateLimitError,TransientError
    account=setup(client,monkeypatch)['ozon'];job_id=capture(client,account,'sales',DAY,DAY+timedelta(days=2))
    with Session(app.state.engine) as db:db.get(Job,job_id).attempts=1;db.commit()
    async def limited(*args,**kwargs):
        error=RateLimitError('retry_limit_exceeded',429);error.retry_after=1;raise error
    with patch.object(service,'fetch_page',limited):
        due();assert service.tick(app.state.engine)=={'processed':1,'failed':0,'deferred':1}
    with Session(app.state.engine) as db:
        job=db.get(Job,job_id);assert job.status=='retry' and job.attempts==1
    async def down(*args,**kwargs):raise TransientError('source_unavailable',500)
    with patch.object(service,'fetch_page',down):
        # 500 after a 429: the second outage, still retried by the job itself.
        due();assert service.tick(app.state.engine)=={'processed':1,'failed':0,'deferred':0,'retried':1}

def test_s13_flags_streams_with_errors_and_streams_gone_quiet(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
    from apps.api.services.workspace_signals import run
    with Session(app.state.engine) as db:
        streams={(a.provider,s.kind):s for s,a in db.execute(select(Stream,Account).join(Account,Account.id==Stream.account_id))}
        for s in streams.values():s.enabled=True;s.error=None;s.last_success_at=now()
        # Never loaded, with an error; and a one-off error after a fresh success.
        streams['wb','sales'].error='Ключ отклонён';streams['wb','sales'].last_success_at=None
        streams['ozon','prices'].error='Нет связи с API площадки.'
        # Loaded yesterday, hourly: the loader stopped without recording an error.
        streams['ozon','stocks'].last_success_at=now()-timedelta(days=1)
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code=='S13'))
        if rule is None:rule=Rule(tenant_id='demo',code='S13',mode='active',config={});db.add(rule)
        rule.mode='active';db.flush()
        assert run(db,rule)['created']==2
        titles=sorted(t.title for t in db.scalars(select(Task).where(Task.source=='marketplace_sync',Task.status!='done')))
        assert titles[0].startswith('Загрузка OZON · остатки не обновлялась с') and titles[1]=='Исправить загрузку WB · продажи: Ключ отклонён'
        streams['ozon','stocks'].last_success_at=now();db.flush()
        assert run(db,rule)['closed']==1
        db.rollback()


def test_archived_ozon_card_links_its_sales_to_an_archived_product(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    live={'id':1,'sku':101,'offer_id':'1209000001','name':'Живой набор','is_archived':False,'sources':[{'sku':101}]}
    old={'id':2,'sku':202,'offer_id':'1209000002','name':'Старый набор','is_archived':True,'sources':[{'sku':202}]}
    finish(capture(client,accounts['ozon'],'catalog'),[live,old])
    with Session(app.state.engine) as db:
        status={code:status for code,status in db.execute(select(SKU.code,SKU.status).where(SKU.code.in_(['1209000001','1209000002'])))}
        assert status=={'1209000001':'active','1209000002':'archived'}
        assert db.scalar(select(Offer.sku_id).where(Offer.external_sku=='202')) is not None


def test_job_queued_behind_a_rate_limited_one_shows_when_that_one_retries(client,monkeypatch):
    from uuid import uuid4
    from sqlalchemy.orm import make_transient
    accounts=setup(client,monkeypatch)
    blocking=capture(client,accounts['wb'],'finance',DAY,DAY+timedelta(days=6))
    retry_at=now()+timedelta(hours=3)
    with Session(app.state.engine) as db:
        first=db.get(Job,blocking);first.status,first.next_attempt_at,first.error='retry',retry_at,'Площадка ограничила запросы. Повторите через 719 мин.'
        db.get(Stream,first.stream_id).enabled=True;db.commit()
        # A later history chunk of the same stream, due two hours ago but waiting its turn.
        second=db.get(Job,blocking);db.expunge(second);make_transient(second)
        second.id,second.status,second.error=str(uuid4()),'scheduled',None
        second.next_attempt_at,second.created_at=now()-timedelta(hours=2),now()+timedelta(seconds=1)
        db.add(second);db.commit()
    login(client)
    item=next(i for i in client.get('/v2/integrations/status').json()['items'] if (i['provider'],i['kind'])==('wb','finance'))
    assert item['status']=='waiting' and item['next_step'].startswith('В очереди за предыдущей загрузкой')
    assert item['next_attempt_at'][:16]==retry_at.isoformat()[:16]


def test_ym_scheduler_reloads_partial_and_missing_history_before_the_rolling_window(client,monkeypatch):
    setup(client,monkeypatch)
    monkeypatch.setenv('YANDEX_API_TOKEN','synthetic-yandex-secret');monkeypatch.setenv('YANDEX_BUSINESS_ID','9')
    monkeypatch.setattr(service.legacy,'today',lambda:DAY)
    with Session(app.state.engine) as db:
        account=next(a for a in service.ensure_accounts(db,'demo') if a.provider=='ym')
        stream=db.scalar(select(Stream).where(Stream.account_id==account.id,Stream.kind=='sales'))
        def run():
            stream.enabled=True;stream.next_run_at=now()-timedelta(seconds=1);db.commit()
            service.schedule(db);db.commit()
            return db.scalars(select(Job).where(Job.stream_id==stream.id).order_by(Job.created_at.desc())).first()
        first=run()
        recent=DAY-timedelta(days=29)
        assert (first.since,first.until)==(recent,DAY)  # first load: the rolling window
        first.status='done';first.result={'coverage_scope':'partial'};db.commit()
        # Without any account activity there is no history to repair.
        assert (run().since,run().until)==(recent,DAY)
        # The account started 70 days before the rolling window: history begins there, not 120 days back.
        started=recent-timedelta(days=70)
        db.add(Fact(tenant_id='demo',account_id=account.id,kind='orders',day=started,external_sku='x',category='order',source_id='synthetic-order',job_id=first.id,
                    amount=Decimal('1'),quantity=1,payload_hash='h',revision=1,raw={}));db.commit()
        for job in db.scalars(select(Job).where(Job.stream_id==stream.id)):job.status='done';job.result={'coverage_scope':'partial'}
        db.commit()
        gap=run()
        assert (gap.since,gap.until)==(started,started+timedelta(days=29))
        gap.status='done';gap.result={'coverage_scope':'partial'};db.commit()
        # A window retried within a day and still partial does not block the next gap.
        later=run()
        assert (later.since,later.until)==(started+timedelta(days=30),started+timedelta(days=59))


def test_wb_reviews_answered_pages_skipped_while_fresh():
    """Basic token: 5 feedback requests an hour for reviews and questions together (prod 26.11)."""
    source=FakeClient({'data':{'feedbacks':[feedback('f1',5)]}})
    rows,cursor,done=asyncio.run(fetch_page('wb','reviews',DAY,DAY,{'unanswered_only':True},client=source))
    assert done and len(source.calls)==1 and source.calls[0][1]['isAnswered']=='false'
    assert cursor=={'answered':False,'skip':1,'unanswered_only':True}


def test_wb_answered_reviews_reread_every_six_hours(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).where(Stream.account_id==accounts['wb']['id'],Stream.kind=='reviews'))
        assert not service.answered_recently(db,stream,now())
        common=dict(tenant_id=stream.tenant_id,account_id=stream.account_id,stream_id=stream.id,kind='reviews',status='done',since=DAY,until=DAY,next_attempt_at=now())
        db.add(Job(**common,checkpoint={'answered':True,'skip':3},updated_at=now()-timedelta(hours=2)))
        db.add(Job(**common,checkpoint={'answered':False,'skip':1,'unanswered_only':True},updated_at=now()-timedelta(minutes=30)))
        db.commit()
        assert service.answered_recently(db,stream,now())
        assert not service.answered_recently(db,stream,now()+timedelta(hours=5))


def test_wb_finance_reads_a_short_page_as_the_last_one():
    from apps.api.connectors import marketplace_work as connector
    class Finance:
        def __init__(self,rows):self.rows,self.calls=rows,[]
        async def request(self,method,body,params=None):
            self.calls.append(body);return self.rows
    rows=[{'rrdId':i} for i in range(1,4)]
    source=Finance(rows)
    got,cursor,done=asyncio.run(fetch_page('wb','finance',DAY,DAY,{},client=source))
    assert got==rows and done and source.calls[0]['limit']==connector.WB_FINANCE_PAGE==100000 and source.calls[0]['rrdId']==0
    full=Finance([{'rrdId':i} for i in range(1,connector.WB_FINANCE_PAGE+1)])
    got,cursor,done=asyncio.run(fetch_page('wb','finance',DAY,DAY,{},client=full))
    assert not done and cursor=={'rrdId':connector.WB_FINANCE_PAGE}
    got,cursor,done=asyncio.run(fetch_page('wb','finance',DAY,DAY,{'rrdId':5},client=Finance([])))
    assert got==[] and done


def test_wb_statistics_orders_and_sales_do_not_share_a_cooldown():
    from apps.api.connectors.marketplace_work import wb_peers
    assert wb_peers('orders')==() and wb_peers('sales')==()
    assert wb_peers('reviews')==('questions',) and wb_peers('questions')==('reviews',)
