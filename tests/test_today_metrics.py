"""Daily facts, source coverage, historical stock and permission boundaries."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from test_api import client, login
from test_workspace_v2 import sources
from test_money_v2 import seed, money
from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplacePage as Page
from apps.api.services import money_v2, marketplace_orders
from apps.api.connectors import marketplace_orders as connector
from apps.api.connectors.http import ResponseError
import pytest

END = date(2026, 10, 18)
START = END-timedelta(days=29)
BEFORE = START-timedelta(days=30)


def job(db, account, kind, since=BEFORE, until=END, tenant='demo', at=None, status='done'):
    row=Job(tenant_id=tenant,account_id=account,stream_id='fixture',kind=kind,since=since,until=until,status=status,next_attempt_at=now())
    db.add(row);db.flush()
    if at: row.updated_at=at
    return row


def test_orders_cover_equal_periods_count_units_exclude_cancels_and_isolate_tenant(client):
    a,b,_,_=sources()
    with Session(app.state.engine) as db:
        for account in [a,b]: job(db,account,'orders')
        for account,day,count,category,tenant,identity in [(a,END,2,'ordered','demo','w'),(b,END,3,'ordered','demo','o'),(a,BEFORE,10,'ordered','demo','old'),(a,END,99,'cancelled','demo','cancel'),(a,END,900,'ordered','other','foreign')]:
            db.add(Fact(tenant_id=tenant,account_id=account,kind='orders',source_id=identity,external_sku='x',day=day,category=category,quantity=count,raw={},payload_hash='0'*64,job_id='fixture'))
        db.commit()
    login(client);r=client.get('/v2/me/metrics',params={'until':str(END)});assert r.status_code==200,r.text
    value=r.json()['orders'];assert value['value']==5 and value['previous']==10 and value['delta']=='-50.0'
    assert len(value['daily'])==30 and sum(x['value'] for x in value['daily'])==5
    assert value['daily'][0]['day']==str(START) and value['daily'][-1]['day']==str(END)
    login(client,'buyer');data=client.get('/v2/me/metrics',params={'until':str(END)}).json();assert 'margin' not in data and 'revenue' not in data


def test_missing_orders_are_unknown_and_a_future_period_is_rejected(client):
    sources();login(client)
    data=client.get('/v2/me/metrics',params={'until':str(END)}).json()['orders']
    assert data['value'] is None and data['previous'] is None and data['delta'] is None
    assert all(x['value'] is None for x in data['daily'])
    assert client.get('/v2/me/metrics?until=2099-01-01').status_code==422
    assert client.get('/v2/me/metrics?until=0001-01-01').status_code==422


def test_capture_during_a_day_does_not_certify_the_complete_order_day(client):
    a,b,_,_=sources()
    with Session(app.state.engine) as db:
        for account in [a,b]:job(db,account,'orders',at=datetime(2026,10,18,12,tzinfo=connector.MOSCOW))
        db.commit()
    login(client)
    data=client.get('/v2/me/metrics',params={'until':str(END)}).json()['orders']
    assert not data['complete'] and data['value'] is None and data['daily'][-1]['value'] is None
    assert data['daily'][-2]['value']==0
    with Session(app.state.engine) as db:
        db.execute(update(Job).where(Job.kind=='orders').values(updated_at=datetime(2026,10,19,0,tzinfo=connector.MOSCOW)));db.commit()
    data=client.get('/v2/me/metrics',params={'until':str(END)}).json()['orders']
    assert data['complete'] and data['value']==0 and data['daily'][-1]['value']==0


def test_wb_cancellation_corrects_same_order_without_duplicate_and_ozon_counts_quantities(client):
    a,b,_,_=sources()
    with Session(app.state.engine) as db:
        wb=db.get(Account,a);ozon=db.get(Account,b);first=job(db,a,'orders')
        row={'srid':'r','nmId':123,'date':str(END)+'T10:00:00','lastChangeDate':str(END)+'T11:00:00','isCancel':False}
        marketplace_orders.capture(db,first,wb,[row,row]);db.flush()
        assert len(list(db.scalars(select(Fact).where(Fact.kind=='orders'))))==1
        second=job(db,a,'orders');marketplace_orders.capture(db,second,wb,[{**row,'isCancel':True,'lastChangeDate':str(END)+'T12:00:00'}]);db.flush()
        fact=db.scalar(select(Fact).where(Fact.kind=='orders'));assert fact.category=='cancelled' and fact.revision==2
        # UTC 21:30 is the next Moscow day; FBO/FBS identities stay separate.
        raw={'posting_number':'p','created_at':str(END-timedelta(days=1))+'T21:30:00Z','status':'awaiting_deliver','products':[{'sku':456,'quantity':3}]}
        other=job(db,b,'orders');marketplace_orders.capture(db,other,ozon,[{**raw,'_schema':'fbo'},{**raw,'_schema':'fbs'}]);db.flush()
        rows=list(db.scalars(select(Fact).where(Fact.account_id==b,Fact.kind=='orders')))
        assert len(rows)==2 and sum(x.quantity for x in rows)==6 and {x.day for x in rows}=={END}
        with pytest.raises(ResponseError): marketplace_orders.capture(db,other,ozon,[{**raw,'_schema':'fbo','products':[{'sku':456,'quantity':True}]}])


class Source:
    def __init__(self,responses): self.responses=iter(responses);self.calls=[]
    async def request(self,method,payload): self.calls.append((method,payload));return next(self.responses)


def test_order_transport_follows_wb_cursor_and_both_ozon_schemas(monkeypatch):
    monkeypatch.setattr(connector,'WB_STATISTICS_PAGE',2)
    source=Source([[{'lastChangeDate':str(END)+'T10:00:00'}, {'lastChangeDate':str(END)+'T09:00:00'}],
                   [{'lastChangeDate':str(END)+'T11:00:00'}]])
    first=asyncio.run(connector.fetch('wb',START,END,{},source));assert first[2] is False
    last=asyncio.run(connector.fetch('wb',START,END,first[1],source));assert last[2] is True
    assert source.calls[1][1]['dateFrom']==str(END)+'T10:00:00'
    assert last[1]['cursor']==str(END)+'T11:00:00'
    source=Source([{'postings':[{'posting_number':'fbo'}],'cursor':'opaque-next','has_next':True},{'postings':[],'cursor':'','has_next':False},{'postings':[{'posting_number':'fbs'}],'cursor':'','has_next':False}])
    first=asyncio.run(connector.fetch('ozon',START,END,{},source));second=asyncio.run(connector.fetch('ozon',START,END,first[1],source));last=asyncio.run(connector.fetch('ozon',START,END,second[1],source))
    assert first[0][0]['_schema']=='fbo' and not first[2] and second[1]['schema']=='fbs' and last[0][0]['_schema']=='fbs' and last[2]
    assert source.calls[0][1]['filter']['since'].endswith('21:00:00Z')
    assert [method.path for method,_ in source.calls]==['/v3/posting/fbo/list','/v3/posting/fbo/list','/v4/posting/fbs/list']
    assert source.calls[1][1]['cursor']=='opaque-next' and source.calls[2][1]['cursor']==''
    assert all(body['limit']==100 and body['sort_dir']=='asc' and 'offset' not in body and 'status' not in body['filter'] for _,body in source.calls)
    assert all(not method.write for method,_ in source.calls)
    with pytest.raises(ResponseError): asyncio.run(connector.fetch('ozon',START,END,{},Source([{'result':{}}])))


def test_short_wb_order_pages_finish_without_chasing_new_orders():
    source=Source([[{'lastChangeDate':str(END)+f'T{hour}:00:00'}] for hour in ['10','11','12']])
    for _ in range(3):
        rows,checkpoint,done=asyncio.run(connector.fetch('wb',START,END,{},source))
        assert done and checkpoint['cursor']==rows[0]['lastChangeDate']
    assert len(source.calls)==3


@pytest.mark.parametrize('rows,cursor,error',[
    ([{}],str(START)+'T00:00:00','missing_pagination_cursor'),
    ([{'lastChangeDate':''}],str(START)+'T00:00:00','missing_pagination_cursor'),
    ([{'lastChangeDate':str(START)+'T01:00:00'}],str(END)+'T00:00:00','pagination_cursor_did_not_advance'),
])
def test_wb_order_cursor_validation_is_preserved(rows,cursor,error):
    with pytest.raises(ResponseError,match=error):
        asyncio.run(connector.fetch('wb',START,END,{'cursor':cursor},Source([rows])))


def test_wb_orders_empty_and_inclusive_boundary_complete_but_full_stuck_page_fails(monkeypatch):
    cursor=str(END)+'T10:00:00'
    assert asyncio.run(connector.fetch('wb',START,END,{'cursor':cursor},Source([[]])))==([],{'cursor':cursor},True)
    row={'lastChangeDate':cursor}
    assert asyncio.run(connector.fetch('wb',START,END,{'cursor':cursor},Source([[row]])))[2]
    monkeypatch.setattr(connector,'WB_STATISTICS_PAGE',2)
    with pytest.raises(ResponseError,match='pagination_cursor_did_not_advance'):
        asyncio.run(connector.fetch('wb',START,END,{'cursor':cursor},Source([[row,row]])))


@pytest.mark.parametrize('payload',[
    {'postings':[],'cursor':'next','has_next':True},
    {'postings':[{}],'cursor':'same','has_next':True},
    {'postings':[{}],'cursor':'','has_next':True},
    {'postings':[{}],'cursor':'next'},
    {'postings':[{}],'cursor':'next','has_next':'false'},
])
def test_ozon_order_cursor_does_not_claim_complete_for_invalid_pages(payload):
    with pytest.raises(ResponseError):
        asyncio.run(connector.fetch('ozon',START,END,{'schema':'fbs','cursor':'same'},Source([payload])))


def test_daily_finance_uses_actual_days_and_keeps_missing_cost_unknown(client):
    posting=lambda amount,quantity:{'total_amount':money(amount),'posting':{'products':[{'sku':456,'quantity':quantity,'commission':{'sale_amount':money(1000),'sale_commission':money(-100)}}]}}
    sku=seed([('ozon','finance','',END,'unclassified',None,None,posting(900,2))],BEFORE,END)
    with Session(app.state.engine) as db:
        db.execute(delete(Account).where(Account.provider=='wb',Account.tenant_id=='demo'))
        db.execute(update(SKU).where(SKU.id==sku).values(cost=Decimal(100)));db.commit()
        result=money_v2.finance(db,{'tenant_id':'demo'},START,END,include_daily=True)
        row=result['daily'][-1];assert row['complete'] and row['revenue']=='1000' and Decimal(row['profit'])==700 and row['margin']=='70.0'
        assert result['daily'][0]['complete'] and result['daily'][0]['margin'] is None
        db.execute(update(SKU).where(SKU.id==sku).values(cost=0));db.commit()
        result=money_v2.finance(db,{'tenant_id':'demo'},START,END,include_daily=True)
        assert result['daily'][-1]['margin'] is None and not result['daily'][-1]['complete']


def test_stock_history_uses_only_successful_captures_of_that_day(client):
    a,b,o1,o2=sources()
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));identity=sku.id
        db.execute(update(SKU).where(SKU.tenant_id=='demo',SKU.id!=identity).values(status='archived'))
        for offer in db.scalars(select(Offer).where(Offer.id.in_([o1,o2]))): offer.sku_id=identity;offer.unit_factor=1;offer.confirmed_by='synthetic-confirmation'
        for account,external in [(a,'123'),(b,'456')]:
            job(db,account,'sales',since=BEFORE-timedelta(days=29))
            db.add(Fact(tenant_id='demo',account_id=account,kind='sales',source_id=account,external_sku=external,day=END,category='sale',quantity=30,amount=100,raw={},payload_hash='0'*64,job_id='fixture'))
            stamp=datetime.combine(END,datetime.min.time(),timezone.utc)+timedelta(hours=10)
            capture=job(db,account,'stocks',at=stamp)
            raw={'nmId':123,'quantity':1} if account==a else {'sku':456,'available_stock_count':1}
            db.add(Page(tenant_id='demo',job_id=capture.id,number=0,request_cursor={},next_cursor={},payload=[raw],payload_hash='0'*64))
        db.commit()
    login(client);stock=client.get('/v2/me/metrics',params={'until':str(END)}).json()['stock']
    assert stock['daily'][-1]['value']==1
    assert stock['daily'][-2]['value'] is None and stock['previous'] is None


def test_order_capture_uses_the_durable_worker_and_does_not_wait_for_wb_sales_cooldown(client,monkeypatch):
    from test_marketplace_work import setup,capture,finish,DAY,due
    from apps.api.services import marketplace_work as work
    from apps.api.marketplace_work_models import MarketplaceStream as Stream
    accounts=setup(client,monkeypatch)
    identity=capture(client,accounts['wb'],'orders',DAY,DAY)
    finish(identity,[{'srid':'worker-order','nmId':123,'date':str(DAY)+'T10:00:00','lastChangeDate':str(DAY)+'T11:00:00','isCancel':False}])
    with Session(app.state.engine) as db:
        fact=db.scalar(select(Fact).where(Fact.kind=='orders'));assert fact.quantity==1 and fact.category=='ordered'
        assert db.get(Job,identity).status=='done'
        assert db.scalar(select(Offer).where(Offer.external_sku=='123')) is None
        from apps.api.models import Task
        assert not list(db.scalars(select(Task).where(Task.source=='marketplace_mapping')))
    identity=capture(client,accounts['wb'],'orders',DAY,DAY)
    due()
    with Session(app.state.engine) as db:
        db.execute(update(Stream).where(Stream.account_id==accounts['wb']['id'],Stream.kind=='sales').values(next_request_at=now()+timedelta(hours=1)))
        db.commit()
    # Orders and sales have separate per-method limits for WB statistics.
    claimed=work.claim_job(app.state.engine)
    assert claimed and claimed["id"]==identity and claimed["kind"]=="orders"


def test_wb_orders_finish_saved_pages_then_backfill_once_from_oldest_missing_day(client,monkeypatch):
    from test_marketplace_work import setup,capture,due
    from apps.api.services import marketplace_work as work
    from apps.api.marketplace_work_models import MarketplaceStream as Stream
    from apps.api.connectors.marketplace_work import fetch_page
    accounts=setup(client,monkeypatch)
    monkeypatch.setattr(work.legacy,'today',lambda:END)
    identity=capture(client,accounts['wb'],'orders',END,END)
    first={'srid':'saved','nmId':123,'date':str(END)+'T09:00:00','lastChangeDate':str(END)+'T10:00:00','isCancel':False}
    latest={**first,'srid':'latest','lastChangeDate':str(END)+'T11:00:00'}
    with Session(app.state.engine) as db:
        row=db.get(Job,identity);row.pages=1;row.checkpoint={'cursor':first['lastChangeDate']}
        original=Page(tenant_id='demo',job_id=identity,number=0,request_cursor={},next_cursor=row.checkpoint,
                      payload=[first],payload_hash=work.digest([first]))
        db.add(original);db.flush();page_id=original.id
        stream=db.get(Stream,row.stream_id);stream.enabled=True;stream.next_run_at=now()+timedelta(days=1);stream_id=stream.id
        db.commit()
    source=Source([[latest]])
    async def fetch(*args,**kwargs): return await fetch_page(*args,**kwargs,client=source)
    due();lease=work.claim_job(app.state.engine);assert lease['id']==identity
    monkeypatch.setattr(work,'fetch_page',fetch)
    assert asyncio.run(work.process_one(app.state.engine,lease))
    with Session(app.state.engine) as db:
        row=db.get(Job,identity);assert row.status=='done' and row.pages==2
        assert db.get(Page,page_id).payload==[first] and db.get(Page,page_id).payload_hash==work.digest([first])
        facts=list(db.scalars(select(Fact).where(Fact.kind=='orders')));assert {f.source_id for f in facts}=={'saved','latest'}
        assert db.get(Stream,stream_id).last_success_at and work.instant(db.get(Stream,stream_id).next_run_at)<=now()
        work.schedule(db);db.commit()
        backfill=db.scalar(select(Job).where(Job.stream_id==stream_id,Job.status=='queued'))
        assert backfill.since==END-timedelta(days=89) and backfill.until==END
        backfill_id=backfill.id
    source.responses=iter([[first,latest,first]])
    due();lease=work.claim_job(app.state.engine);assert lease['id']==backfill_id
    assert asyncio.run(work.process_one(app.state.engine,lease))
    assert len(source.calls)==2 and source.calls[-1][1]=={'dateFrom':str(END-timedelta(days=89))+'T00:00:00','flag':0}
    with Session(app.state.engine) as db:
        assert db.get(Job,backfill_id).status=='done'
        facts=list(db.scalars(select(Fact).where(Fact.kind=='orders')))
        assert len(facts)==2 and all(f.revision==1 for f in facts)


def test_enabled_orders_backfills_the_next_window_without_waiting_for_normal_interval(client,monkeypatch):
    from test_marketplace_work import setup,capture,finish,DAY
    from apps.api.marketplace_work_models import MarketplaceStream as Stream
    from apps.api.services.marketplace_work import instant
    accounts=setup(client,monkeypatch)
    identity=capture(client,accounts['ozon'],'orders',DAY,DAY)
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).where(Stream.account_id==accounts['ozon']['id'],Stream.kind=='orders'));stream.enabled=True;stream.next_run_at=now()+timedelta(hours=2);stream_id=stream.id;db.commit()
    finish(identity,[])
    with Session(app.state.engine) as db:
        stream=db.get(Stream,stream_id);assert instant(stream.next_run_at)<=now()


def test_orders_do_not_claim_source_coverage_older_than_available_history(client,monkeypatch):
    from test_marketplace_work import setup
    accounts=setup(client,monkeypatch)
    for account in accounts.values():
        response=client.post('/marketplace-work/accounts/'+account['id']+'/capture',json={'kind':'orders','since':'2000-01-01','until':'2000-01-02'})
        assert response.status_code==422
    with Session(app.state.engine) as db: assert not list(db.scalars(select(Job).where(Job.kind=='orders')))
