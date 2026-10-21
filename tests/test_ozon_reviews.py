"""Read-only Ozon reviews, with synthetic responses and tenant-scoped storage."""
import asyncio
from unittest.mock import patch
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_api import client, login
from test_marketplace_work import setup, capture, finish, due, DAY
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceFact as Fact
from apps.api.workspace_models import Review
from apps.api.connectors.http import AuthError, ResponseError
from apps.api.connectors.ozon_readonly import CapabilityError
from apps.api.connectors.ozon_reviews import REVIEWS, fetch
from apps.api.services import marketplace_work as work


def review(identity='same', status='NEW'):
    return {'id':identity,'sku':456,'rating':2,'text':'Повреждена упаковка','published_at':str(DAY)+'T10:00:00Z',
            'status':status,'comments_amount':3,'author_name':'Never stored in facts'}


class Source:
    def __init__(self,*responses):self.responses=iter(responses);self.calls=[]
    async def request(self,method,payload):
        self.calls.append((method,payload));result=next(self.responses)
        if isinstance(result,Exception):raise result
        return result


def test_review_contract_and_pages_are_read_only():
    source=Source({'reviews':[review()],'last_id':'next','has_next':True},{'reviews':[],'last_id':'','has_next':False})
    first=asyncio.run(fetch(DAY,DAY,{},source));last=asyncio.run(fetch(DAY,DAY,first[1],source))
    assert first[0]==[review()] and not first[2] and last[2]
    assert source.calls[0][0]==REVIEWS and not REVIEWS.write
    assert REVIEWS.path=='/v2/review/list'
    assert source.calls[0][1]['filters']['status']=='ALL' and source.calls[1][1]['last_id']=='next'
    assert source.calls[0][1]['limit']==100


@pytest.mark.parametrize('data',[
    {'reviews':[],'last_id':'next','has_next':True},
    {'reviews':[review()],'last_id':'same','has_next':True},
    {'reviews':[review()],'has_next':True},
    {'reviews':[review()],'has_next':'false'},
])
def test_review_cursor_does_not_certify_invalid_or_repeated_pages(data):
    with pytest.raises(ResponseError):asyncio.run(fetch(DAY,DAY,{'last_id':'same'},Source(data)))


@pytest.mark.parametrize('status',[401,403])
def test_review_access_is_explained_without_source_message_or_secret(status):
    with pytest.raises(CapabilityError) as error:
        asyncio.run(fetch(DAY,DAY,{},Source(AuthError('authentication_or_scope_failed',status))))
    assert error.value.message.startswith('Ozon не подключён:')
    assert ('Ключ отклонён' if status==401 else 'Управление отзывами') in error.value.message


def test_review_capture_is_idempotent_and_tenant_scoped(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        db.add(Review(tenant_id='other',channel='Ozon',source_id='same',sku_id='',text='Foreign',rating=5,status='new',safety_flag=False))
        db.commit()
    finish(capture(client,accounts['ozon'],'reviews'),[review(),review()])
    finish(capture(client,accounts['ozon'],'reviews'),[review()])
    with Session(app.state.engine) as db:
        facts=list(db.scalars(select(Fact).where(Fact.tenant_id=='demo',Fact.kind=='reviews')))
        assert len(facts)==1 and facts[0].revision==1 and facts[0].raw['productValuation']==2
        assert 'author_name' not in facts[0].raw
        own=db.scalar(select(Review).where(Review.tenant_id=='demo',Review.channel=='Ozon',Review.source_id=='same'))
        foreign=db.scalar(select(Review).where(Review.tenant_id=='other',Review.source_id=='same'))
        assert own.rating==2 and foreign.rating==5
    data=client.get('/v2/sales/reviews').json();assert any(row['channel']=='Ozon' for row in data['open'])


def test_processed_review_does_not_invent_seller_answer(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    finish(capture(client,accounts['ozon'],'reviews'),[review(status='PROCESSED')])
    item=next(row for row in client.get('/v2/sales/reviews').json()['answered'] if row['channel']=='Ozon')
    assert item['status']=='published' and item['answer'] is None


@pytest.mark.parametrize('kind',['reviews','questions','funnel','promos'])
def test_access_denial_stops_schedule_and_keeps_a_clear_explanation(client,monkeypatch,kind):
    from apps.worker.marketplace_cron import enable_schedules
    accounts=setup(client,monkeypatch);identity=capture(client,accounts['ozon'],kind)
    with Session(app.state.engine) as db:
        job=db.get(Job,identity);stream=db.get(Stream,job.stream_id);stream.enabled=True;stream_id=stream.id;db.commit()
    async def denied(*args,**kwargs):raise CapabilityError(kind,status=403)
    due();lease=work.claim_job(app.state.engine);assert lease['id']==identity
    with patch.object(work,'fetch_page',denied):assert asyncio.run(work.process_one(app.state.engine,lease)) is None
    with Session(app.state.engine) as db:
        stream=db.get(Stream,stream_id);job=db.get(Job,identity)
        assert not stream.enabled and stream.next_run_at is None and job.status=='failed'
        assert 'Ozon не подключён' in stream.error and 'HANDLER_ERROR' not in stream.error
    enable_schedules(app.state.engine)
    with Session(app.state.engine) as db:assert not db.get(Stream,stream_id).enabled
    account=next(row for row in client.get('/marketplace-work/sources').json()['accounts'] if row['provider']=='ozon')
    status=next(row for row in account['streams'] if row['kind']==kind)
    assert 'Ozon не подключён' in status['limitation'] and not status['enabled']


def test_review_schedule_requires_a_completed_capture(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        stream=db.scalar(select(Stream).where(Stream.account_id==accounts['ozon']['id'],Stream.kind=='reviews'));identity,version=stream.id,stream.version
    assert client.put('/marketplace-work/streams/'+identity,json={'version':version,'enabled':True,'interval_minutes':60}).status_code==422
    finish(capture(client,accounts['ozon'],'reviews'),[])
    assert client.put('/marketplace-work/streams/'+identity,json={'version':version,'enabled':True,'interval_minutes':60}).status_code==200
