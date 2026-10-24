"""Comparable units, source boundaries, immutable history and tenant isolation."""
import asyncio
from datetime import timedelta
from decimal import Decimal
import json
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceStream as Stream
from apps.api.competition_models import CompetitionObservation as Observation
from apps.api.security import actor
from test_api import client, login
from test_marketplace_work import setup as accounts
from test_yandex_market import Client, CONNECTION, DAY
from apps.api.connectors import yandex_market as api


def setup(client,monkeypatch):
    monkeypatch.setenv('YANDEX_API_TOKEN','synthetic')
    monkeypatch.setenv('YANDEX_BUSINESS_ID','9')
    own=accounts(client,monkeypatch)
    result={}
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        for provider,account in own.items():
            offer=Offer(tenant_id='demo',account_id=account['id'],external_sku='A',name='Granola',sku_id=sku.id,unit_factor=1)
            db.add(offer);db.flush();result[provider]=offer.id
            raw={'_market_recommendation':{'offer':{'offerId':'A','competitiveness':'AVERAGE'},'recommendation':{'competitivenessThresholds':{'optimalPrice':{'value':450,'currencyId':'RUR'}}}}} if provider=='ym' else {'price_indexes':{'external_index_data':{'min_price':300},'self_marketplaces_index_data':{'min_price':300}}}
            db.add(Fact(tenant_id='demo',account_id=account['id'],external_sku='A',kind='prices',source_id='A',day=DAY,category='price',amount=Decimal('500'),raw=raw,payload_hash='fixture',job_id='fixture'))
            db.scalar(select(Stream).where(Stream.account_id==account['id'],Stream.kind=='prices')).last_success_at=now()
        db.commit()
    return result


def create(client,own,**changes):
    return client.post('/competition/watches',json={'offer_id':own,'provider':'wb','seller':'Другой продавец','url':'https://www.wildberries.ru/catalog/123/detail.aspx','region':'Москва','unit':'kg','own_quantity':'0.5','rival_quantity':'0.25',**changes})


def observe(client,watch,**changes):
    return client.post('/competition/watches/'+watch+'/observations',json={'request_key':'observation-key-001','observed_at':now().isoformat(),'price':'100.00','own_price':'250.00','available':True,**changes})


def test_all_three_without_sales_and_honest_marketplace_sources(client,monkeypatch):
    own=setup(client,monkeypatch)
    data=client.get('/competition').json()
    rows={r['provider']:r for r in data['items']}
    assert set(rows)==set(own) and data['summary']['offers']==3
    assert rows['ym']['benchmark']['price']=='450.00' and rows['ym']['state']=='needs_floor'
    assert rows['ozon']['benchmark']['source_scope']=='own' and rows['ozon']['benchmark']['basis']=='buyer'
    assert rows['wb']['benchmark']['price'] is None
    response=client.post('/competition/refresh')
    assert response.status_code==202 and len(response.json()['jobs'])==3


def test_comparison_normalizes_pack_sizes_and_preserves_history(client,monkeypatch):
    own=setup(client,monkeypatch);response=create(client,own['wb']);assert response.status_code==201,response.text
    watch=response.json()['id'];assert create(client,own['wb']).json()['id']==watch
    assert observe(client,watch).status_code==201
    data=client.get('/competition').json();row=next(r for r in data['items'] if r['offer_id']==own['wb']);w=row['watches'][0]
    assert w['price_per_unit']=='400.00' and w['own_price_per_unit']=='500.00' and w['gap_percent']=='25.0'
    assert row['comparisons'][0]['minimum']=='200.00' and row['comparisons'][0]['median']=='200.00'
    assert observe(client,watch,request_key='observation-key-002',observed_at=(now()-timedelta(hours=1)).isoformat(),price='200.00').status_code==201
    history=client.get('/competition/watches/'+watch+'/history').json()['items']
    assert len(history)==2 and history[0]['price']=='100.00'
    with Session(app.state.engine) as db:
        with pytest.raises(Exception):
            db.execute(text('UPDATE competition_observations SET price=1'));db.commit()


@pytest.mark.parametrize('changes',[{'available':False},{'available':None},{'condition':'loyalty'},{'observed_at':'2020-01-01T00:00:00Z'}])
def test_stale_unavailable_or_loyalty_prices_never_enter_market_summary(client,monkeypatch,changes):
    own=setup(client,monkeypatch);watch=create(client,own['wb']).json()['id'];assert observe(client,watch,**changes).status_code==201
    row=next(r for r in client.get('/competition').json()['items'] if r['offer_id']==own['wb'])
    assert row['watches'][0]['equivalent_price'] is None and row['comparisons']==[]


def test_observation_retries_are_idempotent_and_conflicting_content_is_rejected(client,monkeypatch):
    own=setup(client,monkeypatch);watch=create(client,own['wb']).json()['id'];at=now().isoformat()
    first=observe(client,watch,observed_at=at)
    assert first.status_code==201 and observe(client,watch,observed_at=at).json()['id']==first.json()['id']
    assert observe(client,watch,observed_at=at,price='1').status_code==409
    assert observe(client,watch,request_key='future-observation',observed_at=(now()+timedelta(days=1)).isoformat()).status_code==422


def test_observation_timezone_is_normalized_before_storage(client,monkeypatch):
    from datetime import timezone
    own=setup(client,monkeypatch);watch=create(client,own['wb']).json()['id'];at=now()
    first=observe(client,watch,observed_at=at.astimezone(timezone(timedelta(hours=3))).isoformat())
    retry=observe(client,watch,observed_at=at.isoformat())
    assert first.status_code==201 and retry.status_code==201 and first.json()['id']==retry.json()['id']


def test_floor_is_versioned_finance_only_and_does_not_apply_a_market_price(client,monkeypatch):
    own=setup(client,monkeypatch);path='/competition/offers/'+own['ym']+'/floor'
    assert client.put(path,json={'version':0,'price':'470.00','source_note':'Manual full cost review'}).status_code==200
    row=next(r for r in client.get('/competition').json()['items'] if r['provider']=='ym')
    assert row['state']=='below_floor' and row['suggestion'] is None and row['current_price']=='500.00'
    assert client.put(path,json={'version':0,'price':'400.00','source_note':'Wrong version'}).status_code==409
    assert client.put(path,json={'version':1,'price':'400.00','source_note':'Rechecked economics'}).status_code==200
    row=next(r for r in client.get('/competition').json()['items'] if r['provider']=='ym')
    assert row['suggestion']=='450.00'
    login(client,'marketplace_manager');rows=client.get('/competition').json()['items'];assert all('floor' not in r for r in rows)
    assert client.put(path,json={'version':2,'price':'1.00','source_note':'No rights'}).status_code==403


def test_url_validation_and_tenant_boundaries(client,monkeypatch):
    own=setup(client,monkeypatch)
    for url in ('https://wildberries.ru.attacker.test/product','https://localhost/private','http://www.wildberries.ru/item','https://user:secret@www.wildberries.ru/item'):
        assert create(client,own['wb'],url=url).status_code==422
    watch=create(client,own['wb']).json()['id']
    app.dependency_overrides[actor]=lambda:{'id':'other','tenant_id':'other','roles':['head']}
    assert client.get('/competition').json()['items']==[]
    assert create(client,own['wb']).status_code==404
    assert client.get('/competition/watches/'+watch+'/history').status_code==404
    assert observe(client,watch).status_code==404


def test_pause_concurrency_and_read_only_viewer(client,monkeypatch):
    own=setup(client,monkeypatch);watch=create(client,own['wb']).json()['id']
    assert client.patch('/competition/watches/'+watch,json={'version':1,'enabled':False}).status_code==200
    assert client.patch('/competition/watches/'+watch,json={'version':1,'enabled':True}).status_code==409
    assert observe(client,watch).status_code==422
    login(client,'viewer');assert client.get('/competition').status_code==200
    assert create(client,own['wb']).status_code==403


def test_yandex_price_capture_has_a_durable_recommendation_stage(monkeypatch):
    monkeypatch.setenv('YANDEX_API_TOKEN','synthetic');monkeypatch.setenv('YANDEX_BUSINESS_ID','9')
    client=Client([{'result':{'offers':[{'offerId':'A','price':{'value':500,'currencyId':'RUR'}}]}},
                   {'result':{'offerRecommendations':[{'offer':{'offerId':'A'},'recommendation':{'competitivenessThresholds':{}}}]}}])
    values,checkpoint,done=asyncio.run(api.fetch('prices',DAY,DAY,CONNECTION,client=client))
    assert not done and values[0]['offerId']=='A' and checkpoint['stage']=='recommendations'
    values,_,done=asyncio.run(api.fetch('prices',DAY,DAY,checkpoint,client=client))
    assert done and values[0]['_sheet']=='price_recommendation'


def test_yandex_benchmark_survives_missing_seller_price(client,monkeypatch):
    from test_marketplace_work import capture,finish
    from apps.api.marketplace_work_models import MarketplaceAccount as Account
    own=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        account=db.scalar(select(Account).where(Account.provider=='ym',Account.tenant_id=='demo'))
        identity=account.id
    marker={'_sheet':'price_recommendation','value':{'offer':{'offerId':'A'},'recommendation':{'competitivenessThresholds':{'optimalPrice':{'value':450,'currencyId':'RUR'}}}}}
    finish(capture(client,{'id':identity},kind='prices'),[{'offerId':'A','price':{'updatedAt':'2026-10-24'}},marker])
    row=next(r for r in client.get('/competition').json()['items'] if r['offer_id']==own['ym'])
    assert row['current_price'] is None and row['benchmark']['price']=='450.00'
    overview=client.get('/marketplace-work/yandex/overview').json()
    assert overview['prices']['priced']==0 and overview['prices']['without_price']==1
