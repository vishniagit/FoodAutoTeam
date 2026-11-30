"""Yandex contracts, tenant boundaries, durable captures and honest accounting."""
import asyncio
import io
import json
from datetime import date
from decimal import Decimal
from zipfile import ZipFile

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.connectors import yandex_market as api
from apps.api.connectors.http import RateLimitError, ResponseError
from apps.api.connectors.marketplace_sales import configured
from apps.api.connectors.marketplace_work import fetch_page
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from apps.api.services.yandex_market import sales_records
from test_api import client, login
from test_marketplace_work import setup, capture, finish

DAY = date(2026, 10, 10)
CAMPAIGNS = [{'id': 11, 'business': {'id': 9}, 'domain': 'Shop FBS', 'placementType': 'FBS', 'apiAvailability': 'AVAILABLE'},
             {'id': 12, 'business': {'id': 9}, 'domain': 'Shop FBY', 'placementType': 'FBY', 'apiAvailability': 'AVAILABLE'}]
CONNECTION = {'business_id': 9, 'campaigns': [{'id': 11, 'model': 'FBS', 'name': 'Shop FBS'}, {'id': 12, 'model': 'FBY', 'name': 'Shop FBY'}], 'cursor': ''}


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv('YANDEX_API_TOKEN', 'synthetic-yandex-secret')
    monkeypatch.setenv('YANDEX_BUSINESS_ID', '9')
    monkeypatch.delenv('YANDEX_CAMPAIGN_IDS', raising=False)


class Client:
    def __init__(self, responses): self.responses, self.calls = list(responses), []
    async def request(self, method, payload=None, *, params=None):
        self.calls.append((method, payload, params))
        return self.responses.pop(0)


def test_credentials_and_transport_are_specific_to_market(settings):
    assert configured('ym') and not configured('not-a-provider')
    seen = []
    async def handler(request):
        seen.append(request)
        return httpx.Response(200, json={'status': 'OK', 'result': {'offers': []}})
    async def run():
        client = api.client_for(transport=httpx.MockTransport(handler))
        try:
            await client.request(api.method('prices', '/v2/businesses/9/offer-prices'), {}, params={'limit': 50, 'pageToken': 'safe-cursor'})
        finally: await client.close()
    asyncio.run(run())
    request = seen[0]
    assert request.url.host == 'api.partner.market.yandex.ru'
    assert request.headers['Api-Key'] == 'synthetic-yandex-secret'
    assert 'authorization' not in request.headers and request.url.params['pageToken'] == 'safe-cursor'
    assert json.loads(request.content) == {}


def test_yandex_420_is_a_persistent_rate_limit(settings):
    async def run():
        client = api.client_for(transport=httpx.MockTransport(lambda request: httpx.Response(420, headers={'Retry-After': '120'})))
        try:
            with pytest.raises(RateLimitError) as error: await client.request(api.CAMPAIGNS)
            assert error.value.retry_after == 120
        finally: await client.close()
    asyncio.run(run())


def test_connection_pages_pin_business_and_campaigns(settings, monkeypatch):
    client = Client([{'campaigns': CAMPAIGNS[:1], 'paging': {'nextPageToken': 'next'}}, {'campaigns': CAMPAIGNS[1:]}])
    values, checkpoint, done = asyncio.run(api.fetch('catalog', DAY, DAY, {}, client=client))
    assert values == [] and not done and checkpoint['connection_cursor'] == 'next'
    _, checkpoint, done = asyncio.run(api.fetch('catalog', DAY, DAY, checkpoint, client=client))
    assert checkpoint == CONNECTION and not done
    monkeypatch.setenv('YANDEX_CAMPAIGN_IDS', '99')
    with pytest.raises(ResponseError, match='yandex_campaign_access'): api.campaigns_from(CAMPAIGNS)
    monkeypatch.setenv('YANDEX_CAMPAIGN_IDS', '11,12')
    monkeypatch.setenv('YANDEX_BUSINESS_ID', 'other')
    assert not configured('ym')


def test_order_capture_uses_dates_and_drops_customer_identity(settings):
    raw = {'orderId': 100, 'campaignId': 11, 'programType': 'FBS', 'creationDate': '2026-10-10T23:30:00Z',
           'status': 'PROCESSING', 'buyer': {'name': 'Must not persist'}, 'delivery': {'address': 'Must not persist'},
           'items': [{'id': 1, 'offerId': 'SKU-1', 'offerName': 'Granola', 'count': 2}]}
    client = Client([{'orders': [raw]}])
    values, _, done = asyncio.run(api.fetch('orders', DAY, DAY, CONNECTION, client=client))
    assert done and 'buyer' not in values[0] and 'delivery' not in values[0]
    assert client.calls[0][1]['dates'] == {'creationDateFrom': '2026-10-10', 'creationDateTo': '2026-10-10'}
    assert client.calls[0][1]['campaignIds'] == [11, 12] and client.calls[0][1]['fake'] is False


def test_stock_walk_covers_partner_warehouses_and_fby_without_merging_statuses(settings):
    client = Client([{'result': {'warehouses': [{'id': 31}, {'id': 32}]}},
        {'result': {'offers': [{'offerId': 'SKU-1', 'stocks': [{'type': 'FIT', 'count': 7}, {'type': 'FREEZE', 'count': 2}]}]}},
        {'result': {'offers': []}},
        {'result': {'warehouses': [{'warehouseId': 41, 'offers': [{'offerId': 'SKU-1', 'stocks': [{'type': 'FIT', 'count': 5}]}]}]}}])
    checkpoint, all_rows = CONNECTION, []
    for _ in range(4):
        values, checkpoint, done = asyncio.run(api.fetch('stocks', DAY, DAY, checkpoint, client=client)); all_rows += values
    assert done and [row['_model'] for row in all_rows] == ['FBS', 'FBY']
    assert [row['_warehouse_id'] for row in all_rows] == ['31', '41']
    assert client.calls[1][1] == {'partnerWarehouseId': 31}
    assert client.calls[2][1] == {'partnerWarehouseId': 32}
    assert '/campaigns/12/' in client.calls[-1][0].path


def test_malformed_and_repeated_pages_never_confirm_a_complete_snapshot(settings):
    for data in ({'offers': 'bad'}, {'offers': [], 'paging': {'nextPageToken': 'same'}}):
        with pytest.raises(ResponseError):
            asyncio.run(api.fetch('prices', DAY, DAY, {**CONNECTION, 'cursor': 'same'}, client=Client([data])))


def archive(tables):
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as zipped:
        for name, values in tables.items(): zipped.writestr(name+'.json', json.dumps({'rows': values}))
    return stream.getvalue()


def test_signed_report_download_has_no_credentials_and_rejects_other_hosts(settings):
    async def run():
        async def handler(request):
            assert 'Api-Key' not in request.headers and 'authorization' not in request.headers
            return httpx.Response(200, content=archive({'delivered': [], 'returned': []}))
        output = await api.download_report('https://market-mbi-prod.s3-private.mds.yandex.net/report?signature=fixture', transport=httpx.MockTransport(handler))
        assert output == {'delivered': [], 'returned': []}
        for url in ('https://evil.example/report', 'http://storage.yandexcloud.net/report', 'https://u:p@storage.yandexcloud.net/report', 'https://storage.yandexcloud.net:8443/report'):
            with pytest.raises(ResponseError): await api.download_report(url)
    asyncio.run(run())
    for payload in (b'bad zip', archive({'rows': {'not': 'rows'}})):
        with pytest.raises(ResponseError): api.unpack_report(payload)


def test_report_polling_keeps_generated_id_and_no_data_is_not_zero_sales(settings, monkeypatch):
    from apps.api.connectors import yandex_reports
    checkpoint = {**CONNECTION, 'campaigns': CONNECTION['campaigns'][1:]}
    client = Client([{'result': {'reportId': 'saved-id'}}, {'result': {'status': 'PROCESSING'}},
                     {'result': {'status': 'DONE', 'subStatus': 'NO_DATA'}}])
    _, checkpoint, done = asyncio.run(yandex_reports.fetch_report(client, 'sales', DAY, DAY, checkpoint))
    assert not done and checkpoint['report_id'] == 'saved-id'
    assert client.calls[0][1] == {'campaignId': 12, 'year': 2026, 'month': 10}
    _, checkpoint, _ = asyncio.run(yandex_reports.fetch_report(client, 'sales', DAY, DAY, checkpoint))
    values, _, done = asyncio.run(yandex_reports.fetch_report(client, 'sales', DAY, DAY, checkpoint))
    assert done and values[0]['_sheet'] == 'report_unavailable'
    assert list(sales_records(values, DAY, DAY)) == []
    assert len([call for call in client.calls if call[0].path.endswith('/generate')]) == 1


def realization(**overrides):
    return {'_sheet': 'delivered', '_campaign_id': 12, '_model': 'FBY', '_report_month': '2026-10',
            'orderId': 101, 'yourSku': 'SKU-1', 'offerName': 'Granola', 'deliveryDate': str(DAY),
            'deliveredCount': 2, 'deliveredPriceSumWithVatAndDiscounts': 800, **overrides}


def test_realization_deduplicates_overlaps_and_uses_return_acceptance_date():
    delivered = realization()
    returned = realization(_sheet='returned', returnWarehouseOrScAcceptDate=str(DAY), returnedCount=1, returnPriceSumWithVatAndDiscounts=400)
    records = list(sales_records([delivered, delivered, returned], DAY, DAY))
    assert len(records) == 2 and [row[1]['kind'] for row in records] == ['sale', 'return']
    assert list(sales_records([realization(deliveryDate='2026-10-09')], DAY, DAY)) == []
    with pytest.raises(ResponseError): list(sales_records([realization(deliveredPriceSumWithVatAndDiscounts='NaN')], DAY, DAY))
    with pytest.raises(ResponseError): list(sales_records([realization(deliveredCount=True)], DAY, DAY))


def test_realization_adds_discounts_market_pays_back():
    # A real Aug row: 3 units, buyer paid 1897, Market discount 549 and Plus points 18.67 a unit, shelf price 3600.
    row = realization(deliveredCount=3, deliveredPriceSumWithVatAndDiscounts=1897, deliveredPriceSumWithVatAndNoDiscounts=3600,
                      shopMarketplaceDiscount=549, yandexPlusDiscount=18.67, spasiboDiscount=0)
    assert list(sales_records([row], DAY, DAY))[0][1]['amount'] == Decimal('3600.01')
    returned = realization(_sheet='returned', returnWarehouseOrScAcceptDate=str(DAY), returnedCount=1,
                           returnPriceSumWithVatAndDiscounts=400, shopMarketplaceDiscount=300)
    assert list(sales_records([returned], DAY, DAY))[0][1]['amount'] == Decimal('700.00')
    assert list(sales_records([realization()], DAY, DAY))[0][1]['amount'] == Decimal('800')
    with pytest.raises(ResponseError): list(sales_records([realization(shopMarketplaceDiscount='NaN')], DAY, DAY))
    with pytest.raises(ResponseError): list(sales_records([realization(yandexPlusDiscount=-5)], DAY, DAY))


def test_services_preserve_corrections_and_do_not_fabricate_settlements(client, monkeypatch, settings):
    account = setup(client, monkeypatch)['ym']
    finish(capture(client, account), [realization()])
    finish(capture(client, account, kind='finance'), [
        {'_sheet': 'placement', 'serviceDateTime': str(DAY)+' 10:30:00', 'totalAmount': 80, 'shopSku': 'SKU-1'},
        {'_sheet': 'delivery', 'serviceDateTime': str(DAY), 'servicePrice': 20, 'shopSku': 'SKU-1'},
        {'_sheet': 'delivery', 'serviceDateTime': str(DAY), 'servicePrice': -5, 'shopSku': 'SKU-1'},
    ])
    data = client.get('/v2/finance/overview', params={'since': str(DAY), 'until': str(DAY)}).json()
    own = next(row for row in data['providers'] if row['provider'] == 'ym')
    assert own['revenue'] == '800.00' and Decimal(own['fees']) == -95
    assert not own['payout_known'] and not data['total']['payout_known'] and data['total']['profit'] is None
    assert {row['key']: Decimal(row['amount']) for row in own['lines']} == {'commission': Decimal(-80), 'logistics': Decimal(-15)}
    from apps.api.services import payouts_v2
    with Session(app.state.engine) as db:
        payouts = payouts_v2.overview(db, {'tenant_id': 'demo'})
        assert not any(row['provider'] == 'ym' for row in payouts['items'])


def test_unknown_stock_quantity_rolls_back_replacement(client, monkeypatch, settings):
    from unittest.mock import patch
    from test_marketplace_work import due
    from apps.api.services import marketplace_work
    account = setup(client, monkeypatch)['ym']
    valid = {'offerId': 'SKU-1', '_warehouse_id': '31', '_model': 'FBS', 'stocks': [{'type': 'AVAILABLE', 'count': 7}]}
    finish(capture(client, account, kind='stocks'), [valid])
    capture(client, account, kind='stocks'); due()
    lease = marketplace_work.claim_job(app.state.engine)
    async def invalid(*args, **kwargs): return [{**valid, 'stocks': [{'type': 'FIT', 'count': True}]}], {'done': True}, True
    with patch.object(marketplace_work, 'fetch_page', invalid):
        assert not asyncio.run(marketplace_work.process_one(app.state.engine, lease))
    with Session(app.state.engine) as db:
        facts = list(db.scalars(select(Fact).where(Fact.account_id == account['id'], Fact.kind == 'stocks')))
        assert len(facts) == 1 and facts[0].quantity == 7


def test_multiple_fbs_shops_do_not_duplicate_business_stocks(settings):
    client=Client([{'result':{'warehouses':[{'id':31}]}},
                   {'result':{'offers':[{'offerId':'A','stocks':[{'type':'AVAILABLE','count':7}]}]}}])
    checkpoint={**CONNECTION,'campaigns':[{'id':11,'model':'FBS','name':'A'},{'id':13,'model':'FBS','name':'B'}]}
    _,checkpoint,done=asyncio.run(api.fetch('stocks',DAY,DAY,checkpoint,client=client))
    values,_,done=asyncio.run(api.fetch('stocks',DAY,DAY,checkpoint,client=client))
    assert done and len(values)==1 and len(client.calls)==2


def test_missing_report_of_a_campaign_without_orders_in_a_closed_month_is_not_a_gap(client, monkeypatch, settings):
    from datetime import timedelta
    from apps.api.services import marketplace_work
    from apps.api.marketplace_work_models import MarketplaceJob
    account = setup(client, monkeypatch)['ym']
    september, end = date(2026, 9, 1), date(2026, 9, 30)
    with Session(app.state.engine) as db:
        stream = db.scalar(select(Stream).where(Stream.account_id == account['id'], Stream.kind == 'orders'))
        orders = MarketplaceJob(tenant_id='demo', account_id=account['id'], stream_id=stream.id, kind='orders', since=september-timedelta(days=31), until=end, status='done', next_attempt_at=marketplace_work.now())
        db.add(orders); db.flush()
        # The FBS campaign 11 had an order; the FBY campaign 12 had none yet.
        db.add(Fact(tenant_id='demo', account_id=account['id'], kind='orders', source_id='o1', external_sku='SKU-1', day=date(2026, 9, 3),
                    category='order', amount=Decimal('1'), quantity=1, raw={'campaignId': 11}, payload_hash='h', revision=1, job_id=orders.id))
        db.commit()
    job_id = capture(client, account, since=september, until=end)
    finish(job_id, [realization(_campaign_id=11, _model='FBS', _report_month='2026-09', deliveryDate='2026-09-10'),
                    {'_sheet': 'report_unavailable', '_campaign_id': 12, '_model': 'FBY', '_report_month': '2026-09'}])
    with Session(app.state.engine) as db:
        job = db.get(MarketplaceJob, job_id)
        assert job.result['missing_reports'] == [] and job.result['inactive_reports'][0]['_campaign_id'] == 12
        assert marketplace_work.coverage([job], september, end)
    # The FBS campaign had orders: its missing report stays a gap.
    second = capture(client, account, since=september, until=end-timedelta(days=1))
    finish(second, [{'_sheet': 'report_unavailable', '_campaign_id': 11, '_model': 'FBS', '_report_month': '2026-09'}])
    with Session(app.state.engine) as db:
        assert db.get(MarketplaceJob, second).result['coverage_scope'] == 'partial'
