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


def get(client, kind, **filters):
    result = client.get('/marketplace-work/analytics', params={'kind':kind,'provider':'ym','since':str(DAY),'until':str(DAY),**filters})
    assert result.status_code == 200, result.text
    return result.json()


def metrics(report): return {m['key']:m['value'] for m in report['metrics']}


def order(identity=1, status='PROCESSING', model='FBS', campaign=11):
    return {'orderId':identity,'campaignId':campaign,'creationDate':str(DAY),'programType':model,'status':status,
            'items':[{'id':identity*10,'offerId':'A','count':2},{'id':identity*10+1,'offerId':'B','count':3}]}


def test_unloaded_is_unknown_successful_empty_is_zero_and_reads_do_not_enqueue(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    empty = get(client, 'orders')
    assert metrics(empty)['orders'] is None and empty['series'][0]['values']['units'] is None
    with Session(app.state.engine) as db: before = db.scalar(select(func.count()).select_from(Job))
    assert get(client, 'orders') == empty
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Job)) == before
    done(capture(client, account, kind='orders'), [])
    loaded = get(client, 'orders', until=str(DAY+timedelta(days=1)))
    assert loaded['series'][0]['values']['units'] == '0'
    assert loaded['series'][1]['values']['units'] is None
    assert metrics(get(client, 'orders'))['orders'] == 0


def test_orders_count_distinct_orders_separate_cancellations_and_filter_shops(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='orders'), [order(),order(2,'CANCELLED'),order(3,model='FBY',campaign=12)])
    result = metrics(get(client, 'orders'))
    assert result == {'orders':2,'units':10,'cancelled_orders':1,'cancelled_units':5}
    selected = metrics(get(client, 'orders', campaign='12', model='FBY'))
    assert selected['orders'] == 1 and selected['units'] == 5 and selected['cancelled_orders'] == 0
    assert client.get('/marketplace-work/analytics',params={'kind':'prices','model':'FBS'}).status_code == 422


def test_partial_realization_has_confirmed_scope_and_unknown_scope(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account), [realization(_campaign_id=11,_model='FBS'), {'_sheet':'report_unavailable','_campaign_id':12,'_model':'FBY','_report_month':'2026-10'}])
    assert not get(client, 'sales')['complete']
    assert get(client, 'sales', campaign='11')['complete']
    absent = get(client, 'sales', campaign='12')
    assert not absent['complete'] and absent['series'][0]['values']['sales_amount'] is None
    with Session(app.state.engine) as db:
        job = db.scalar(select(Job).where(Job.account_id==account['id'],Job.kind=='sales'))
        job.result = {k:v for k,v in job.result.items() if k != 'available_scopes'}; db.commit()
    assert get(client, 'sales', campaign='11')['complete']  # pre-upgrade source pages


def test_stock_unknown_reserve_conflicts_and_successful_snapshot_history(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='stocks'), [
        {'offerId':'A','_model':'FBS','_warehouse_id':'1','stocks':[{'type':'FIT','count':8},{'type':'FREEZE','count':3}]},
        {'offerId':'B','_model':'FBY','_warehouse_id':'2','stocks':[{'type':'FIT','count':1},{'type':'FREEZE','count':4}]},
        {'offerId':'C','_model':'FBY','_warehouse_id':'2','stocks':[]},
    ])
    stock = get(client, 'stocks')
    assert metrics(stock) == {'available':5,'reserve':7,'unknown':2,'conflicts':1}
    assert next(r for r in stock['rows'] if r['offer_id']=='B')['available'] is None
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Snapshot)) == 1
        from apps.api.services.marketplace_analytics import save_snapshot
        save_snapshot(db, db.scalar(select(Job).where(Job.kind=='stocks',Job.status=='done'))); db.commit()
        assert db.scalar(select(func.count()).select_from(Snapshot)) == 1
    done(capture(client, account, kind='stocks'), [])
    assert metrics(get(client, 'stocks'))['available'] == 0
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Snapshot)) == 2


def test_failed_snapshot_keeps_current_stock_and_does_not_create_history(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    good = {'offerId':'A','_model':'FBS','_warehouse_id':'1','stocks':[{'type':'AVAILABLE','count':5}]}
    done(capture(client, account, kind='stocks'), [good])
    capture(client, account, kind='stocks'); due(); lease = work.claim_job(app.state.engine)
    async def response(*args, **kwargs): return [{**good,'stocks':[{'type':'AVAILABLE','count':True}]}], CONNECTION, True
    with patch.object(work,'fetch_page',response): assert not asyncio.run(work.process_one(app.state.engine,lease))
    assert metrics(get(client,'stocks'))['available'] == 5
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Snapshot)) == 1


def test_price_removal_is_missing_and_history_is_never_reconstructed(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='prices'), [{'offerId':'A','price':{'value':420,'currencyId':'RUR'}}, {'offerId':'B','price':{'updatedAt':str(DAY)}}])
    current = get(client,'prices')
    assert metrics(current)['priced'] == 1 and metrics(current)['without_price'] == 1
    assert next(r for r in current['rows'] if r['offer_id']=='B')['amount'] is None
    # DAY is earlier than the actual capture; no invented historical point.
    assert not current['series'] and current['history_started_at']
    done(capture(client, account, kind='prices'), [{'offerId':'A','price':{'updatedAt':str(DAY)}}, {'offerId':'B','price':{'updatedAt':str(DAY)}}])
    assert metrics(get(client,'prices'))['priced'] == 0


def test_identical_financial_reload_retains_pnl_proof_real_correction_changes_it(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    services = [{'_sheet':'placement','serviceDateTime':str(DAY),'totalAmount':80,'shopSku':'SKU-1'}]
    done(capture(client, account), [realization()])
    done(capture(client, account, kind='finance'), services)
    before = client.get('/pnl/2026-10').json()
    with Session(app.state.engine) as db: identities = sorted((f.id,f.payload_hash,f.revision) for f in db.scalars(select(Fact).where(Fact.kind.in_(('sales','finance')))))
    done(capture(client, account), [realization()])
    done(capture(client, account, kind='finance'), services)
    after = client.get('/pnl/2026-10').json()
    assert after['source_hash'] == before['source_hash']
    with Session(app.state.engine) as db: assert sorted((f.id,f.payload_hash,f.revision) for f in db.scalars(select(Fact).where(Fact.kind.in_(('sales','finance'))))) == identities
    done(capture(client, account, kind='finance'), [{**services[0],'totalAmount':85}])
    assert client.get('/pnl/2026-10').json()['source_hash'] != before['source_hash']


def test_no_data_can_enable_bounded_daily_checks_without_backfilling(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='finance'), [{'_sheet':'report_unavailable','dateFrom':str(DAY),'dateTo':str(DAY)}])
    assert metrics(get(client,'finance'))['cost'] is None
    stream = next(s for s in account['streams'] if s['kind']=='finance')
    assert client.put('/marketplace-work/streams/'+stream['id'],json={'version':stream['version'],'enabled':True,'interval_minutes':1440}).status_code == 200
    with Session(app.state.engine) as db:
        work.schedule(db);db.commit()
        pending = db.scalar(select(Job).where(Job.stream_id==stream['id'],Job.status=='queued'))
        assert pending.since == work.legacy.today()-timedelta(days=29) and pending.until == work.legacy.today()
        db.get(Stream,stream['id']).enabled=False;db.commit()


def payment(identity='T1', **changes):
    return {'_sheet':'transaction_date','businessId':9,'transactionId':identity,'transactionDate':str(DAY),'transactionType':'PAYMENT',
            'transactionSum':50,'bankOrderDate':str(DAY),'bankOrderId':123,'bankSum':100,'paymentStatus':'reported',**changes}


def test_payment_registry_deduplicates_overlapping_windows_and_bank_order_totals(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='payments'), [payment(),payment('T2')])
    done(capture(client, account, kind='payments',since=DAY-timedelta(days=1)), [payment()])
    report = get(client,'payments')
    assert metrics(report)['operations'] == 2 and metrics(report)['orders'] == 1
    assert Decimal(metrics(report)['reported_transfers']) == 100
    assert Decimal(report['series'][0]['values']['amount']) == 100
    assert all(r['bank_status']=='Не подтверждено по журналу банка' for r in report['rows'])
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Fact).where(Fact.kind=='payments')) == 2
    finance = client.get('/v2/finance/overview',params={'provider':'ym','since':str(DAY),'until':str(DAY)}).json()
    assert finance['total']['profit'] is None and not finance['total']['payout_known']


def test_funnel_keeps_week_and_month_separate_and_does_not_invent_absolute_counts(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='funnel'), [
        {'_sheet':'key_indicators_full','_aggregation':'WEEK','period':'2026-10-05 — 2026-10-11','shows':100,'toCartConversion':12.5,'toOrderConversion':30,'ordersDelivered':3,'gmv':300},
        {'_sheet':'key_indicators_full','_aggregation':'MONTH','period':'2026-10','shows':900,'ordersDelivered':10,'gmv':1000},
    ])
    week = get(client,'funnel',since='2026-10-01',until='2026-10-24')
    assert len(week['rows']) == 1 and Decimal(metrics(week)['shows']) == 100
    assert week['series'][0]['date'] == '2026-10-05 — 2026-10-11'
    assert 'cartCount' not in week['rows'][0] and 'openCount' not in week['rows'][0]
    month = get(client,'funnel',since='2026-10-01',until='2026-10-24',aggregation='MONTH')
    assert not month['rows']  # the month is not fully inside the requested range


def test_funnel_skips_cumulative_total_and_reads_russian_month_names(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='funnel'), [
        {'_sheet':'report_available','_aggregation':'WEEK'},
        {'_sheet':'key_indicators_full','_aggregation':'WEEK','period':'Итого с 24.08.2026','shows':529467,'ordersDelivered':673,'gmv':1136555},
        {'_sheet':'key_indicators_full','_aggregation':'WEEK','period':'05.10.2026 \u2014 11.10.2026','shows':100,'ordersDelivered':3,'gmv':300},
        {'_sheet':'key_indicators_full','_aggregation':'MONTH','period':'Итого с 01.09.2026','shows':529490,'ordersDelivered':673,'gmv':1136555},
        {'_sheet':'key_indicators_full','_aggregation':'MONTH','period':'Октябрь 2026','shows':900,'ordersDelivered':10,'gmv':1000},
    ])
    week = get(client,'funnel',since='2026-10-01',until='2026-10-31')
    assert len(week['rows']) == 1 and Decimal(metrics(week)['shows']) == 100
    month = get(client,'funnel',since='2026-10-01',until='2026-10-31',aggregation='MONTH')
    assert len(month['rows']) == 1 and Decimal(metrics(month)['shows']) == 900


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


def test_ad_sheet_representations_and_overlapping_windows_are_not_added_twice(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    rows = [{'_report_type':'shows-boost','_sheet':'business_shows_boost_consolidated_campaigns','date':str(DAY),'saleCampaignId':1,'realCost':25},
            {'_report_type':'shows-boost','_sheet':'business_shows_boost_consolidated_offers','offerId':'A','cost':25},
            {'_report_type':'boost-consolidated','_sheet':'business_boost_consolidated','shopSku':'A','billedAmount':10}]
    done(capture(client, account, kind='ads'), rows)
    done(capture(client, account, kind='ads',since=DAY-timedelta(days=1)), rows)
    assert {k:Decimal(v) for k,v in metrics(get(client,'ads')).items()} == {'shows-boost':25,'boost-consolidated':10}


def test_new_sources_do_not_break_legacy_questions_and_promos(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='questions'), [{'businessId':9,'questionIdentifiers':{'id':1,'offerId':'A'},'createdAt':str(DAY),'text':'Question','_answered':False}])
    done(capture(client, account, kind='promos'), [{'_sheet':'promo','id':'P1','name':'Promotion','period':{'dateTimeFrom':str(DAY),'dateTimeTo':'2026-12-01'},'participating':True}])
    assert client.get('/v2/sales/reviews/questions').status_code == 200
    assert client.get('/v2/sales/promos').status_code == 200
    assert metrics(get(client,'questions'))['waiting'] == 1
    assert metrics(get(client,'promos'))['promos'] == 1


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


def test_confirmed_empty_payments_are_zero_and_unloaded_remain_unknown(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    assert metrics(get(client,'payments'))['reported_transfers'] is None
    done(capture(client, account, kind='payments'), [{'_sheet':'report_available'}])
    assert Decimal(metrics(get(client,'payments'))['reported_transfers']) == 0
    assert get(client,'payments')['series'][0]['values']['amount'] == '0'


def test_bank_confirmation_uses_existing_journal_and_source_corrections_require_recheck(client, monkeypatch, settings):
    from uuid import uuid4
    from apps.api.opex_models import OpexEntry as Entry
    account = setup(client, monkeypatch)['ym']
    done(capture(client, account, kind='payments'), [payment(),payment('T2')])
    with Session(app.state.engine) as db:
        entry = Entry(tenant_id='demo',day=DAY,period=DAY.replace(day=1),amount=Decimal(100),category='Поступления',category_code='income',
            kind='marketplace_income',direction='in',account='manual',counterparty='Яндекс Маркет',created_by='fixture',review=False,planned=False)
        db.add(entry);db.commit();entry_id = entry.id
    candidates = client.get('/v2/finance/cash-ledger/payouts').json()['proposals']
    match = next(p for p in candidates if p['receipt']['id']==entry_id)
    body = {'operation_id':entry_id,'operation_version':match['receipt']['version'],'expected_id':match['expected']['id'],
            'expected_version':match['expected']['version'],'request_key':str(uuid4())}
    response = client.post('/v2/finance/cash-ledger/payouts/yandex/confirm',json=body)
    assert response.status_code == 200, response.text
    assert client.post('/v2/finance/cash-ledger/payouts/yandex/confirm',json=body).json()['unchanged']
    assert Decimal(metrics(get(client,'payments'))['bank_confirmed']) == 100
    assert all(r['bank_status']=='Подтверждено по журналу банка' for r in get(client,'payments')['rows'])
    # A corrected bank order cannot retain the old proof of receipt.
    done(capture(client, account, kind='payments'), [payment(bankSum=105),payment('T2',bankSum=105)])
    assert Decimal(metrics(get(client,'payments'))['bank_confirmed']) == 0


def test_analytics_permissions_provider_validation_and_tenant_boundary(client, monkeypatch, settings):
    assert client.get('/marketplace-work/analytics',params={'kind':'finance'}).status_code == 401
    setup(client,monkeypatch)
    assert client.get('/marketplace-work/analytics',params={'kind':'orders','provider':'other'}).status_code == 422
    login(client,'viewer')
    assert client.get('/marketplace-work/analytics',params={'kind':'finance'}).status_code == 403
    assert client.get('/marketplace-work/analytics',params={'kind':'payments'}).status_code == 403


def test_order_lines_removed_with_zero_count_do_not_fail_the_job(client, monkeypatch, settings):
    """Prod 18.11.2026: DELIVERY orders carried items with count 0, and the whole orders job failed."""
    account = setup(client, monkeypatch)['ym']
    removed = order(4, 'DELIVERY')
    removed['items'].append({'id': 99, 'offerId': 'C', 'count': 0})
    done(capture(client, account, kind='orders'), [order(), removed])
    assert metrics(get(client, 'orders'))['units'] == 10
