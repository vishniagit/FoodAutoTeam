"""Money, pagination, access and failure boundaries for live sales reports."""
import asyncio
from datetime import date
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.connectors.http import ResponseError
from apps.api.connectors.marketplace_sales import sales_pages
from apps.api.domains.marketplace_reports import router
from apps.api.security import actor, db_session
from apps.api.services import marketplace_reports as reports

DAY = date(2026, 10, 10)


def wb(identity='S1', amount='100.25', **changes):
    return {'saleID': identity, 'nmId': 123, 'barcode': '1', 'supplierArticle': 'item', 'subject': 'Product',
            'date': str(DAY)+'T10:00:00', 'lastChangeDate': str(DAY)+'T11:00:00', 'priceWithDisc': amount, **changes}


def ozon(identity='1', amount='150.25', quantity=2, **changes):
    return {'accrual_id': identity, 'date': str(DAY)+'T10:00:00Z', 'posting': {'products': [
        {'sku': '42', 'quantity': quantity, 'commission': {'seller_price': {'amount': amount, 'currency': 'RUB'},
         # sale_amount and total_amount must not be counted as seller revenue.
         'sale_amount': {'amount': '999.99', 'currency': 'RUB'}}}]}, 'total_amount': {'amount': '50.00','currency':'RUB'}, **changes}


def test_wb_returns_updates_boundary_duplicates_and_date_filter():
    raw = [wb(), wb(amount='200.25', lastChangeDate=str(DAY)+'T12:00:00'),
           wb('R2','40.25'), wb('S3', date='2026-10-09T23:59:00')]
    result = reports.build_report('wb', raw, DAY, DAY)
    assert result['totals']['sales_quantity'] == 1
    assert result['totals']['returns_quantity'] == 1
    assert result['totals']['net_amount'] == '160.00'
    assert result['operation_count'] == 2
    assert result['daily'][0]['net_amount'] == result['products'][0]['net_amount']


def test_ozon_price_is_per_unit_returns_and_non_sale_fees():
    delivery_only = ozon('3', posting={'products':[{'sku':'42','quantity':1,'delivery':{'amount':'-20'}}]})
    raw = [ozon(), ozon(), ozon('2','-50.25',1), delivery_only]
    result = reports.build_report('ozon',raw,DAY,DAY)
    assert result['totals']['sales_amount'] == '300.50'
    assert result['totals']['returns_amount'] == '50.25'
    assert result['totals']['net_amount'] == '250.25'
    assert result['totals']['net_quantity'] == 1
    assert result['operation_count'] == 2


def test_multiple_identical_sku_products_in_one_operation_are_not_lost():
    record=ozon()
    record['posting']['products'] *= 2
    result=reports.build_report('ozon',[record,record],DAY,DAY)
    assert result['totals']['sales_quantity']==4
    assert result['totals']['sales_amount']=='601.00'


@pytest.mark.parametrize('amount',['NaN','Infinity','oops',None])
def test_invalid_money_fails_closed(amount):
    with pytest.raises(ResponseError):
        reports.build_report('wb',[wb(amount=amount)],DAY,DAY)


def test_missing_quantity_and_foreign_currency_fail_closed():
    for record in [ozon(quantity=None),ozon(quantity=True),ozon(posting={'products':[{'sku':'42','quantity':2,'commission':{'seller_price':{'amount':'10','currency':'USD'}}}]})]:
        with pytest.raises(ResponseError): reports.build_report('ozon',[record],DAY,DAY)


def test_unrecognized_wb_operation_not_silently_counted_as_sale():
    with pytest.raises(ResponseError):reports.build_report('wb',[wb('UNKNOWN')],DAY,DAY)


class Pages:
    def __init__(self,pages):self.pages=iter(pages);self.requests=[]
    async def request(self,method,payload):self.requests.append(payload);return next(self.pages)


async def progress(_message):pass


def test_wb_pagination_keeps_inclusive_boundary_and_checks_next_page():
    client=Pages([[wb()], [wb(),wb('S2',lastChangeDate=str(DAY)+'T12:00:00')], [wb('S2',lastChangeDate=str(DAY)+'T12:00:00')]])
    async def read():
        rows=[]
        async for page in sales_pages('wb',DAY,DAY,progress,client=client):rows.extend(page)
        return rows
    rows=asyncio.run(read())
    assert len(client.requests)==3
    assert reports.build_report('wb',rows,DAY,DAY)['totals']['sales_quantity']==2


def test_ozon_repeated_cursor_is_rejected_not_cached_as_complete():
    client=Pages([{'accruals':[ozon()],'last_id':'cursor'},{'accruals':[ozon('2')],'last_id':'cursor'}])
    async def read():
        async for _page in sales_pages('ozon',DAY,DAY,progress,client=client):pass
    with pytest.raises(ResponseError):asyncio.run(read())


def test_report_cache_isolated_by_tenant_account_and_period(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB',str(tmp_path/'reports.sqlite3'))
    monkeypatch.setenv('WB_API_TOKEN','first-account')
    result=reports.build_report('wb',[wb()],DAY,DAY)
    reports.save_report('tenant-one','wb',DAY,DAY,result)
    assert reports.read_reports('tenant-one',DAY,DAY)['sources'][0]['report'] is not None
    assert reports.read_reports('tenant-two',DAY,DAY)['sources'][0]['report'] is None
    assert reports.read_reports('tenant-one',date(2026,10,9),DAY)['sources'][0]['report'] is None
    monkeypatch.setenv('WB_API_TOKEN','second-account')
    assert reports.read_reports('tenant-one',DAY,DAY)['sources'][0]['report'] is None


def test_failed_sync_preserves_previous_snapshot_and_redacts_errors(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB',str(tmp_path/'reports.sqlite3'))
    reports.save_report('demo','wb',DAY,DAY,reports.build_report('wb',[wb()],DAY,DAY))
    job={'tenant':'demo','since':str(DAY),'until':str(DAY),'providers':['wb'],'results':{}}
    async def broken(*_args,**_kwargs):
        raise RuntimeError('SECRET request headers body')
        yield
    with patch.object(reports,'sales_pages',broken):asyncio.run(reports.run_job(job))
    assert job['status']=='failed'
    assert 'SECRET' not in str(job)
    assert reports.read_reports('demo',DAY,DAY)['sources'][0]['report']['totals']['sales_amount']=='100.25'


class AuditDB:
    def add(self,_row):pass
    def commit(self):pass


@pytest.fixture
def http_client(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB',str(tmp_path/'reports.sqlite3'))
    monkeypatch.setenv('MARKETPLACE_TENANT_ID','demo')
    app=FastAPI();app.include_router(router)
    current={'id':'demo:head','tenant_id':'demo','roles':['head']}
    app.dependency_overrides[actor]=lambda:current
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    def sessions():
        with Session(engine) as db: yield db
    app.dependency_overrides[db_session]=sessions
    with TestClient(app) as client:yield client,current


def test_api_permissions_tenant_boundary_and_job_ownership(http_client):
    client,current=http_client
    query=f'?since={DAY}&until={DAY}'
    assert client.get('/marketplace-reports'+query).status_code==200
    current['roles']=['viewer']
    assert client.get('/marketplace-reports'+query).status_code==403
    current['roles']=['analyst']
    assert client.post('/marketplace-reports/sync',json={'since':str(DAY),'until':str(DAY)}).status_code==403
    current['roles']=['head'];current['tenant_id']='other'
    assert client.get('/marketplace-reports'+query).status_code==403
    current['tenant_id']='demo'
    with patch.dict(reports.JOBS,{'foreign':{'tenant':'other'}},clear=True):
        assert client.get('/marketplace-reports/jobs/foreign').status_code==404


def test_csv_money_bom_and_formula_injection(http_client):
    client,_=http_client
    result=reports.build_report('wb',[wb(supplierArticle='=HYPERLINK("evil")')],DAY,DAY)
    reports.save_report('demo','wb',DAY,DAY,result)
    response=client.get(f'/marketplace-reports/csv?provider=wb&since={DAY}&until={DAY}')
    assert response.status_code==200
    assert response.content.startswith(b'\xef\xbb\xbf')
    assert "'=HYPERLINK" in response.text
    assert '100.25' in response.text
    assert 'attachment' in response.headers['content-disposition']


def test_period_rejects_reversed_future_and_large_range(http_client):
    client,_=http_client
    for since,until in [('2026-10-10','2026-10-09'),('2026-08-01','2026-10-10'),('2999-01-01','2999-01-02')]:
        assert client.get(f'/marketplace-reports?since={since}&until={until}').status_code==422


def test_long_rate_limit_is_preserved_and_not_retried():
    import httpx
    from apps.api.connectors.http import LocalLimiter, Method, RateLimitError, SafeHTTPClient
    requests=[]
    def upstream(request):
        requests.append(request)
        return httpx.Response(429,headers={'X-Ratelimit-Retry':'6661'},json={})
    async def check():
        client=SafeHTTPClient(account_key='test',base_url='https://example.test',headers={},limiter=LocalLimiter(0),metadata_hook=progress,transport=httpx.MockTransport(upstream),attempts=1)
        try:
            with pytest.raises(RateLimitError) as error:
                await client.request(Method('sales','GET','/sales','sales'))
            assert error.value.retry_after==6661
        finally:await client.close()
    asyncio.run(check())
    assert len(requests)==1


def test_saved_source_cooldown_blocks_network_after_restart(tmp_path,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB',str(tmp_path/'reports.sqlite3'))
    reports.set_cooldown('demo','wb',6661)
    assert reports.read_reports('demo',DAY,DAY)['sources'][0]['next_retry_at'] is not None
    job={'tenant':'demo','since':str(DAY),'until':str(DAY),'providers':['wb'],'results':{}}
    async def forbidden(*_args,**_kwargs):
        pytest.fail('No request should be sent during server cooldown')
        yield
    with patch.object(reports,'sales_pages',forbidden):asyncio.run(reports.run_job(job))
    assert job['status']=='failed'
    assert 'Площадка ограничила запросы.' in job['results']['wb']['error']
    assert 'через 1 мин.' not in job['results']['wb']['error']


def test_rounding_happens_after_unit_price_times_quantity():
    result=reports.build_report('ozon',[ozon(amount='1.005',quantity=2)],DAY,DAY)
    assert result['totals']['sales_amount']=='2.01'


def test_card_names_are_account_and_tenant_scoped(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB', str(tmp_path / 'names.sqlite3'))
    monkeypatch.setenv('OZON_CLIENT_ID', 'account-one')
    monkeypatch.setenv('OZON_API_KEY', 'secret-one')
    report = reports.build_report('ozon', [ozon()], DAY, DAY)
    reports.save_report('tenant-one', 'ozon', DAY, DAY, report)
    reports.save_product_names('tenant-one', 'ozon', {'42': {'name': 'Настоящее название', 'article': 'offer-42'}})
    named = reports.read_reports('tenant-one', DAY, DAY)['sources'][1]['report']
    assert named['products'][0]['name'] == 'Настоящее название'
    assert named['products'][0]['article'] == 'offer-42'
    assert named['totals'] == report['totals']
    reports.save_report('tenant-two', 'ozon', DAY, DAY, report)
    assert reports.read_reports('tenant-two', DAY, DAY)['sources'][1]['report']['products'][0]['name'] == ''
    monkeypatch.setenv('OZON_API_KEY', 'secret-two')
    assert reports.read_reports('tenant-one', DAY, DAY)['sources'][1]['report'] is None


def test_ozon_card_names_map_requested_sku_and_sources_only():
    from apps.api.connectors.marketplace_sales import product_names
    class Client:
        async def request(self, method, payload):
            assert method.path == '/v3/product/info/list'
            assert payload == {'sku': ['42', '43']}
            return {'items': [{'sku': 42, 'name': 'Товар', 'offer_id': 'article',
                               'sources': [{'sku': 43}, {'sku': 999}]},
                              {'sku': 44, 'name': 'Чужой товар'}]}
    result = asyncio.run(product_names('ozon', ['42', '43'], client=Client()))
    assert set(result) == {'42', '43'}
    assert result['43'] == {'name': 'Товар', 'article': 'article'}


def test_wb_card_lookup_paginates_and_uses_title_not_category():
    from apps.api.connectors.marketplace_sales import product_names
    class Client:
        def __init__(self):
            self.calls = 0
        async def request(self, method, payload):
            self.calls += 1
            assert method.path == '/content/v2/get/cards/list'
            if self.calls == 1:
                return {'cards': [{'nmID': 1, 'title': 'Иной товар'}],
                        'cursor': {'total': 100, 'updatedAt': '2026-10-10', 'nmID': 1}}
            assert payload['settings']['cursor']['nmID'] == 1
            return {'cards': [{'nmID': 42, 'title': 'Полное название товара',
                              'vendorCode': 'article', 'subjectName': 'Категория'}],
                    'cursor': {'total': 1}}
    result = asyncio.run(product_names('wb', ['42'], client=Client()))
    assert result == {'42': {'name': 'Полное название товара', 'article': 'article'}}


def test_card_timeout_does_not_discard_verified_financial_report(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB', str(tmp_path / 'reports.sqlite3'))
    async def pages(*_args, **_kwargs):
        yield [ozon()]
    async def unavailable(*_args, **_kwargs):
        raise TimeoutError
    job = {'tenant': 'demo', 'since': str(DAY), 'until': str(DAY),
           'providers': ['ozon'], 'results': {}}
    with patch.object(reports, 'sales_pages', pages), patch.object(reports, 'product_names', unavailable):
        asyncio.run(reports.run_job(job))
    assert job['status'] == 'done'
    report = reports.read_reports('demo', DAY, DAY)['sources'][1]['report']
    assert report['totals']['sales_amount'] == '300.50'
    assert 'Названия части товаров недоступны' in report['notes']


def test_latest_report_uses_current_account_and_tenant_only(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB', str(tmp_path / 'reports.sqlite3'))
    monkeypatch.setenv('WB_API_TOKEN', 'current-account')
    monkeypatch.setattr(reports, 'today', lambda: DAY)
    reports.save_report('demo', 'wb', DAY, DAY, reports.build_report('wb', [wb()], DAY, DAY))
    assert reports.latest_report_period('demo') == {'since': str(DAY), 'until': str(DAY)}
    assert reports.latest_report_period('other-tenant') is None
    monkeypatch.setenv('WB_API_TOKEN', 'different-account')
    assert reports.latest_report_period('demo') is None


def test_latest_report_prefers_period_shared_by_both_sources(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB', str(tmp_path / 'reports.sqlite3'))
    monkeypatch.setattr(reports, 'today', lambda: DAY)
    for provider in ('wb', 'ozon'):
        reports.save_report('demo', provider, DAY, DAY, {'products': []})
    reports.save_report('demo', 'ozon', date(2026, 10, 4), DAY, {'products': []})
    assert reports.latest_report_period('demo') == {'since': str(DAY), 'until': str(DAY)}


def test_latest_endpoint_requires_report_permission(http_client):
    client, current = http_client
    assert client.get('/marketplace-reports/latest').json() is None
    reports.save_report('demo', 'wb', DAY, DAY, reports.build_report('wb', [wb()], DAY, DAY))
    response = client.get('/marketplace-reports/latest')
    assert response.status_code == 200
    assert response.json()['since'] == str(DAY)
    current['roles'] = ['viewer']
    assert client.get('/marketplace-reports/latest').status_code == 403
