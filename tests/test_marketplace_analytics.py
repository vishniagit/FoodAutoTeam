"""Read-only shared analytics: evidence, identities, and distinct report bases."""
import asyncio
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from apps.api.connectors import yandex_market as api, yandex_reports
from apps.api.connectors.http import ResponseError
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceSnapshot as Snapshot, MarketplaceStream as Stream
from apps.api.services import marketplace_work as work
from test_api import client, login
from test_marketplace_work import capture, due
from test_yandex_market import settings, setup, realization, DAY, CONNECTION, Client


def done(job_id, rows):
    due()
    lease = work.claim_job(app.state.engine)
    assert lease and lease['id'] == job_id
    async def response(*args, **kwargs): return rows, {**CONNECTION, 'done': True}, True
    with patch.object(work, 'fetch_page', response):
        assert asyncio.run(work.process_one(app.state.engine, lease))


def metrics(report): return {m['key']:m['value'] for m in report['metrics']}


def order(identity=1, status='PROCESSING', model='FBS', campaign=11):
    return {'orderId':identity,'campaignId':campaign,'creationDate':str(DAY),'programType':model,'status':status,
            'items':[{'id':identity*10,'offerId':'A','count':2},{'id':identity*10+1,'offerId':'B','count':3}]}


def test_identical_financial_reload_retains_pnl_proof_real_correction_changes_it(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    services = [{'_sheet':'placement','serviceDateTime':str(DAY),'totalAmount':80,'shopSku':'SKU-1'}]
    done(capture(client, account), [realization()])
    done(capture(client, account, kind='finance'), services)
    before = client.get('/v3/finance/advanced/budget/2026-10').json()
    with Session(app.state.engine) as db: identities = sorted((f.id,f.payload_hash,f.revision) for f in db.scalars(select(Fact).where(Fact.kind.in_(('sales','finance')))))
    done(capture(client, account), [realization()])
    done(capture(client, account, kind='finance'), services)
    after = client.get('/v3/finance/advanced/budget/2026-10').json()
    assert after['source_hash'] == before['source_hash']
    with Session(app.state.engine) as db: assert sorted((f.id,f.payload_hash,f.revision) for f in db.scalars(select(Fact).where(Fact.kind.in_(('sales','finance'))))) == identities
    done(capture(client, account, kind='finance'), [{**services[0],'totalAmount':85}])
    assert client.get('/v3/finance/advanced/budget/2026-10').json()['source_hash'] != before['source_hash']


def payment(identity='T1', **changes):
    return {'_sheet':'transaction_date','businessId':9,'transactionId':identity,'transactionDate':str(DAY),'transactionType':'PAYMENT',
            'transactionSum':50,'bankOrderDate':str(DAY),'bankOrderId':123,'bankSum':100,'paymentStatus':'reported',**changes}


def test_ad_offer_split_into_two_lines_is_summed_not_rejected(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    job = capture(client, account, kind='ads')
    done(job, [{'_report_type':'shows-boost','_sheet':'report_available'},
               {'_report_type':'shows-boost','_sheet':'business_shows_boost_consolidated_offers','offerId':'A','offerName':None,'shows':1,'clicks':None,'cost':0.06},
               {'_report_type':'shows-boost','_sheet':'business_shows_boost_consolidated_offers','offerId':'A','offerName':'Набор','shows':1635,'clicks':19,'cost':83.34}])
    with Session(app.state.engine) as db:
        assert db.get(Job, job).status == 'done'
        facts = list(db.scalars(select(Fact).where(Fact.kind == 'ads')))
    assert len(facts) == 1 and facts[0].raw['shows'] == 1636 and facts[0].raw['offerName'] == 'Набор'


def test_new_report_flow_verifies_scopes_and_no_data_is_a_marker(settings):
    client = Client([{'result':{'apiKey':{'authScopes':['ALL_METHODS_READ_ONLY']}}}])
    _, checkpoint, done = asyncio.run(api.fetch('payments',DAY,DAY,CONNECTION,client=client))
    assert checkpoint['scope_verified'] and not done
    client = Client([{'result':{'apiKey':{'authScopes':['PRICING_READ_ONLY']}}}])
    with pytest.raises(ResponseError,match='yandex_scope_missing'): asyncio.run(api.fetch('payments',DAY,DAY,CONNECTION,client=client))
    report_client = Client([{'result':{'reportId':'r1'}},{'result':{'status':'FAILED','subStatus':'NO_DATA'}}])
    _, checkpoint, done = asyncio.run(yandex_reports.fetch_report(report_client,'payments',DAY,DAY,CONNECTION))
    values, checkpoint, done = asyncio.run(yandex_reports.fetch_report(report_client,'payments',DAY,DAY,checkpoint))
    assert done and values[0]['_sheet'] == 'report_unavailable'


def test_report_requests_preserve_native_aggregation_and_report_allowlists(settings):
    client = Client([{'result':{'reportId':'r1'}},{'result':{'status':'DONE','file':'https://storage.yandexcloud.net/report'}}])
    async def download(_url):
        return {'key_indicators_full':[{'period':'2026-10-05 — 2026-10-11','shows':100,'toCartConversion':10,'author':'discarded'}]}
    _, checkpoint, done = asyncio.run(yandex_reports.fetch_report(client,'funnel',DAY,DAY,CONNECTION))
    assert client.calls[0][1] == {'businessId':9,'detalizationLevel':'WEEK'}
    assert client.calls[0][2] == {'format':'JSON'}
    with patch.object(yandex_reports,'download_report',download):
        values, checkpoint, done = asyncio.run(yandex_reports.fetch_report(client,'funnel',DAY,DAY,checkpoint))
    assert not done and checkpoint['report_index'] == 1
    assert values[1]['_aggregation']=='WEEK' and 'author' not in values[1] and 'cartCount' not in values[1]
    ad_client = Client([{'result':{'reportId':'a1'}}])
    asyncio.run(yandex_reports.fetch_report(ad_client,'ads',DAY,DAY,CONNECTION))
    assert ad_client.calls[0][1]['attributionType']=='CLICKS' and ad_client.calls[0][2]['sourceType']=='SELLER'


def test_missing_weekly_revenue_does_not_report_zero_stock_decisions():
    from apps.api.services.marketplace_analytics_rules import PARAMS, dashboard
    incomplete = dashboard('wb', [{'revenue_7d': None}], [], [], [], [], {}, PARAMS['wb'])
    assert incomplete['kpi']['revenue_7d'] is None
    assert incomplete['kpi']['urgent'] is None
    assert incomplete['kpi']['stop_buy'] is None
    complete = dashboard('wb', [{'revenue_7d': 0}], [], [], [], [], {}, PARAMS['wb'])
    assert complete['kpi']['urgent'] == 0
    assert complete['kpi']['stop_buy'] == 0
