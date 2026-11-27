"""MS3 contracts, projections and dry write path on synthetic data."""
import asyncio
import base64
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from apps.api.ads_search_models import MarketplaceAdCluster as Cluster, MarketplaceSearchQuery as Search
from apps.api.connectors import ads_search as connector, marketplace_work as transport
from apps.api.connectors.http import AuthError, ResponseError
from apps.api.domains.platform_v3 import router
from apps.api.domains.marketplace_work import router as marketplace_router
from apps.api.main import app as registered_app
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplacePage as Page, MarketplaceStream as Stream
from apps.api.models import Audit, Base, now
from apps.api.mp_action_models import MPAction
from apps.api.security import actor
from apps.api.services import ads_search_capture as capture, marketplace_work as work, mp_action_worker

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/ads_search/responses.json').read_text())
DAY = date(2026, 11, 19)
PERIOD = '2026-11-13:2026-11-19'
PHRASE = FIXTURE['search']['data']['items'][0]['text']
OLD = DAY - timedelta(days=6)


def source_client(responses):
    client = AsyncMock()
    async def request(method, payload):
        return responses[method.code]
    client.request.side_effect = request
    return client


@pytest.mark.parametrize('kind,scope,response_codes,expected', [
    ('ads_zones', [81], ['wb.ads_zones'], 4),
    ('ads_clusters', [[81, 123], [81, 124]], ['wb.ads_clusters'], 2),
    ('ads_cluster_list', [[81, 123], [81, 124]], ['wb.ads_cluster_list', 'wb.ads_cluster_minus'], 4),
    ('ads_cluster_bids', [[81, 123]], ['wb.ads_cluster_bids'], 2),
    ('ozon_ads_campaigns', [], ['ozon.ads_campaigns'], 1),
    ('ozon_ads_daily', [910], ['ozon.ads_daily'], 1),
    ('ozon_ads_products', [910], ['ozon.ads_products'], 1),
    ('search_queries', [123, 124], ['wb.search_queries', 'wb.search_query_orders'], 5),
])
def test_registered_requests(kind, scope, response_codes, expected):
    data = {'wb.ads_zones': 'zones', 'wb.ads_clusters': 'clusters', 'wb.ads_cluster_list': 'cluster_list',
            'wb.ads_cluster_minus': 'minus', 'wb.ads_cluster_bids': 'bids', 'ozon.ads_campaigns': 'cam',
            'ozon.ads_daily': 'daily', 'ozon.ads_products': 'products', 'wb.search_queries': 'search',
            'wb.search_query_orders': 'search_days'}
    client = source_client({key: FIXTURE[data[key]] for key in response_codes})
    provider = 'ozon' if kind.startswith('ozon_') else 'wb'
    items, cursor, done = asyncio.run(transport.fetch_page(provider, kind, OLD, DAY, {'ids': scope, 'focus': 123}, client=client))
    assert done and len(items) == expected
    calls = [call.args for call in client.request.await_args_list]
    assert [method.code for method, _ in calls] == response_codes
    assert all(not method.write for method, _ in calls)
    if kind == 'ads_zones':
        assert calls[0][1] == {'advertIds': '81', 'beginDate': str(OLD), 'endDate': str(DAY)}
    if kind == 'ads_cluster_list':
        assert calls[0][1]['items'][0] == {'advertId': 81, 'nmId': 123}
        assert calls[1][1]['items'][0] == {'advert_id': 81, 'nm_id': 123}
    if kind == 'search_queries':
        assert calls[0][1]['limit'] == 30 and calls[0][1]['nmIds'] == scope
        assert calls[1][1]['searchTexts'] == [PHRASE] and cursor['order_sku'] == 123


def test_ozon_daily_parameter_compatibility():
    client = AsyncMock()
    client.request.side_effect = [ResponseError('source_rejected_request', 400), FIXTURE['daily']]
    rows, _, _ = asyncio.run(connector.fetch('ozon', 'ozon_ads_daily', DAY, DAY, {'ids': [910]}, client))
    params = [entry.args[1] for entry in client.request.await_args_list]
    assert params[0]['campaignIds'] == params[1]['campaigns'] == [910]
    assert rows == FIXTURE['daily']['rows']


def test_ozon_performance_uses_existing_credentials(monkeypatch):
    monkeypatch.setenv('OZON_PERFORMANCE_CLIENT_ID', 'fixture-client')
    monkeypatch.setenv('OZON_PERFORMANCE_CLIENT_SECRET', 'fixture-secret')
    mocked = connector.SafeHTTPClient
    def client_factory(**kwargs):
        def exchange(request):
            assert request.url.path == '/api/client/token'
            assert json.loads(request.content) == {'client_id': 'fixture-client', 'client_secret': 'fixture-secret',
                                                   'grant_type': 'client_credentials'}
            return httpx.Response(200, json={'access_token': 'fixture-token', 'expires_in': 1800, 'token_type': 'Bearer'})
        return mocked(**kwargs, transport=httpx.MockTransport(exchange))
    monkeypatch.setattr(connector, 'SafeHTTPClient', client_factory)

    async def authorize():
        client = await connector.performance_client()
        try:
            assert client.client.headers['Authorization'] == 'Bearer fixture-token'
        finally:
            await client.close()
    asyncio.run(authorize())


def test_base_token_rates_and_no_restricted_methods(monkeypatch):
    jwt = base64.urlsafe_b64encode(b'{"acc":1}').decode().rstrip('=')
    monkeypatch.setenv('WB_API_TOKEN', f'header.{jwt}.signature')
    assert transport.basic_wb_token()
    for kind, expected in {'ads_zones': 3601, 'ads_clusters': 1801, 'ads_cluster_list': 721,
                           'ads_cluster_bids': 721, 'search_queries': 3601}.items():
        assert transport.request_interval('wb', kind) == expected
    assert {key for key in connector.CONTRACTS if key[0] == 'wb'} == {
        ('wb', kind) for kind in ('ads_zones', 'ads_clusters', 'ads_cluster_list', 'ads_cluster_bids', 'search_queries')}


def seed_sync(db, account, kind, rows, checkpoint, *, since=OLD, until=DAY):
    stream = db.scalar(select(Stream).where(Stream.tenant_id == account.tenant_id, Stream.account_id == account.id, Stream.kind == kind))
    job = Job(tenant_id=account.tenant_id, account_id=account.id, stream_id=stream.id, kind=kind, since=since, until=until,
              status='running', next_attempt_at=now(), checkpoint=checkpoint)
    db.add(job)
    db.flush()
    db.add(Page(tenant_id=account.tenant_id, job_id=job.id, number=1, request_cursor={}, next_cursor=checkpoint,
                payload=rows, payload_hash=work.digest(rows)))
    db.flush()
    work.finish_capture(db, job, account)
    return job


def seed(db, enabled=False, tenant='demo'):
    wb, ozon = work.ensure_accounts(db, tenant)
    for account, sku, name in [(wb, '123', 'Фруктовый мармелад без сахара'), (wb, '124', 'Печенье'),
                               (wb, '125', 'Чай без рекламы'), (ozon, '951', 'Мармелад Ozon')]:
        db.add(Offer(tenant_id=tenant, account_id=account.id, external_sku=sku, name=name))
    job = seed_sync(db, wb, 'catalog', [], {})
    db.add(Page(tenant_id=tenant, job_id=job.id, number=2, request_cursor={}, next_cursor={},
                payload=[{'nmID': 123, 'vendorCode': 'MAR-123', 'subjectName': 'Мармелад',
                          'title': 'Фруктовый мармелад без сахара', 'description': 'В коробке с лимонами.'},
                         {'nmID': 124, 'subjectName': 'Печенье', 'title': 'Печенье'},
                         {'nmID': 125, 'subjectName': 'Чай', 'title': 'Чай без рекламы'}],
                payload_hash='card'))
    ads = [{'advertId': 81, 'days': [{'date': str(DAY), 'apps': [{'appType': 1, 'nms': [
        {'nmId': 123, 'views': 380, 'clicks': 35, 'orders': 2, 'sum': '411.82', 'sum_price': '900.00'},
        {'nmId': 124, 'views': 150, 'clicks': 6, 'orders': 1, 'sum': '88.19', 'sum_price': '99.99'},
    ]}]}]}]
    seed_sync(db, wb, 'ads', ads, {'ids': [81]})
    seed_sync(db, wb, 'ads_zones', FIXTURE['zones']['rows'], {'ids': [81]})
    pairs = {'ids': [[81, 123], [81, 124]]}
    seed_sync(db, wb, 'ads_clusters', FIXTURE['clusters']['items'], pairs)
    seed_sync(db, wb, 'ads_cluster_list',
              [{'section': 'clusters', **row} for row in FIXTURE['cluster_list']['items']]
              + [{'section': 'minus', **row} for row in FIXTURE['minus']['items']], pairs)
    seed_sync(db, wb, 'ads_cluster_bids', FIXTURE['bids']['bids'], pairs)
    seed_sync(db, ozon, 'ozon_ads_campaigns', FIXTURE['cam']['list'], {'page': 2})
    seed_sync(db, ozon, 'ozon_ads_daily', FIXTURE['daily']['rows'], {'ids': [910]})
    seed_sync(db, ozon, 'ozon_ads_products', FIXTURE['products']['rows'], {'ids': [910]})
    if enabled:
        rows = connector.search_page_rows(FIXTURE['search']['data']['items'], None)
        rows += connector.search_page_rows(FIXTURE['search_days']['data']['items'], 123, search_days=True)
        job = seed_sync(db, wb, 'search_queries', rows, {'ids': [123, 124], 'focus': 123,
                                                        'order_sku': 123, 'order_texts': [PHRASE]})
        db.get(Stream, job.stream_id).enabled = True
    return wb.id, ozon.id


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'demo')
    monkeypatch.setenv('WB_ACCOUNT_ID', 'fixture-wb')
    monkeypatch.setenv('WB_API_TOKEN', 'fixture-token')
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'false')
    monkeypatch.delenv('OZON_PERFORMANCE_CLIENT_ID', raising=False)
    monkeypatch.delenv('OZON_PERFORMANCE_CLIENT_SECRET', raising=False)
    database = create_engine('sqlite:///' + str(tmp_path / 'ms3.sqlite'))
    Base.metadata.create_all(database)
    try:
        yield database
    finally:
        database.dispose()


@pytest.fixture
def client(engine):
    local = FastAPI()
    local.state.engine = engine
    local.state.user = {'id': 'head', 'roles': ['head'], 'tenant_id': 'demo'}
    local.dependency_overrides[actor] = lambda: local.state.user
    local.include_router(router)
    local.include_router(marketplace_router)
    with TestClient(local) as http:
        yield http


def test_capture_replaces_window_and_uses_decimal(engine):
    with Session(engine) as db, db.begin():
        wb, ozon = seed(db, enabled=True)
        bid_amounts = set(db.scalars(select(Fact.amount).where(Fact.kind == 'ads_cluster_bids')))
        assert bid_amounts == {Decimal('127.31'), Decimal('99.75')}
        assert db.scalar(select(Fact).where(Fact.kind == 'ozon_ads_campaigns')).raw['dailyBudget'] == '1923.05'
        assert db.scalar(select(Fact).where(Fact.kind == 'ozon_ads_campaigns')).raw['budget'] == '10000.23'
        assert db.scalar(select(Fact.amount).where(Fact.kind == 'ozon_ads_products')) == Decimal('80.12')
        assert db.scalar(select(func.sum(Fact.amount)).where(Fact.kind == 'ads_zones')) == Decimal('500.01')
        wb_account = db.get(Account, wb)
        changed = FIXTURE['clusters']['items'][0]
        replacement = [{**changed, 'dailyStats': changed['dailyStats'][:1]}]
        for _ in range(2):
            seed_sync(db, wb_account, 'ads_clusters', replacement, {'ids': [[81, 123]]})
        assert db.scalar(select(func.count()).select_from(Cluster)) == 1
        assert db.scalar(select(Cluster.spend)) == Decimal('300.00')
        # Production 20.11: WB omits dailyStats for a pair without statistics; the window still captures.
        seed_sync(db, wb_account, 'ads_clusters', replacement + [{'advertId': 81, 'nmId': 124}], {'ids': [[81, 123], [81, 124]]})
        assert db.scalar(select(func.count()).select_from(Cluster)) == 1
        assert db.scalar(select(func.count()).select_from(Search)) == 5
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'marketplace.ads_search_captured')) == 11


def test_search_priority_and_rotation(engine):
    with Session(engine) as db, db.begin():
        wb, _ = seed(db, enabled=False)
        for sku in range(126, 186):
            db.add(Offer(tenant_id='demo', account_id=wb, external_sku=str(sku), name=str(sku)))
        stream = db.scalar(select(Stream).where(Stream.account_id == wb, Stream.kind == 'search_queries'))
        job = Job(tenant_id='demo', stream_id=stream.id, account_id=wb, kind=stream.kind, until=DAY, since=OLD)
        work.save_fact(db, Job(id='sales-fixture', tenant_id='demo', account_id=wb, kind='sales'),
                       'high-revenue', '185', DAY, 'sale', Decimal('1000.30'), 10, {})
        db.flush()
        first = capture.search_scope(db, job)
        assert len(first['ids']) == 50 and first['ids'][0] == 185
        capture_job = seed_sync(db, db.get(Account, wb), 'search_queries', [],
                                {**first, 'order_sku': None, 'order_texts': []})
        second = capture.search_scope(db, job)
        assert len(second['ids']) == 50 and second['ids'][0] == first['ids'][-1] + 1
        assert second['focus'] != first['focus'] and capture_job.result['last_order_sku'] == '185'


def test_jam_refusal_blocks_both_methods_for_a_day(engine, monkeypatch):
    with Session(engine) as db, db.begin():
        wb, _ = seed(db, enabled=False)
        stream = db.scalar(select(Stream).where(Stream.account_id == wb, Stream.kind == 'search_queries'))
        stream.enabled = True
        job, _ = work.enqueue(db, stream, OLD, DAY)
        stream_id, job_id = stream.id, job.id
    mocked = AsyncMock()
    mocked.request.side_effect = AuthError('authentication_or_scope_failed', 403)
    monkeypatch.setattr(transport, 'client_for', lambda *params: mocked)
    now_before = now()
    lease = work.claim_job(engine)
    assert lease['id'] == job_id
    assert not asyncio.run(work.process_one(engine, lease))
    with Session(engine) as db, db.begin():
        stream = db.get(Stream, stream_id)
        assert stream.error == connector.SEARCH_UNAVAILABLE
        assert work.instant(stream.next_request_at) >= now_before + timedelta(hours=24)
        assert stream.next_run_at == stream.next_request_at
        assert db.get(Job, job_id).status == 'failed'
        work.enqueue(db, stream, OLD, DAY)
    assert work.claim_job(engine) is None
    assert mocked.request.await_count == 1


def test_routes_reconcile_redact_and_scope_tenant(client, engine):
    detail = '/v3/sales/ads/detail'
    seo = '/v3/sales/search-queries'
    assert client.get(detail, params={'period': PERIOD}).json()['campaigns'] == []
    assert client.get(seo).status_code == 404
    with Session(engine) as db, db.begin():
        wb, ozon = seed(db, enabled=True)
        foreign = Account(id='foreign', tenant_id='foreign', provider='wb', label='Чужой', account_key='primary', secret_ref='fixture')
        db.add(foreign)
        bid_fact_id = db.scalar(select(Fact.id).where(Fact.kind == 'ads_cluster_bids').limit(1))
    params = {'period': PERIOD, 'provider': 'wb', 'account_id': wb, 'campaign_id': '81', 'sku': '123'}
    data = client.get(detail, params=params).json()
    assert data['campaigns'][0]['reconciliation'] == {
        'campaign': '500.01', 'clusters': '325.23', 'zones': '500.01', 'outside_clusters': '174.78',
        'cluster_delta': '174.78', 'zone_delta': '0.00'}
    assert data['clusters'][0]['attention']['rule'] == 'ad_cluster_waste'
    assert data['clusters'][0]['attention']['actual'] == '300.00'
    cluster_cost = {row['phrase']: row['order_cost'] for row in data['clusters']}
    assert cluster_cost[PHRASE] is None and cluster_cost['мармелад лимонный'] == '12.62'
    assert len(data['products']) == 2
    assert client.get(detail, params={**params, 'sku': '124'}).json()['clusters'] == []
    ozon_data = client.get(detail, params={'period': PERIOD, 'provider': 'ozon', 'account_id': ozon, 'campaign_id': '910'}).json()
    assert ozon_data['products'][0]['spend'] == '80.12' and ozon_data['products'][0]['drr'] == '12.52'
    assert ozon_data['ozon_connected'] is False
    search = client.get(seo, params={'account_id': wb, 'sku': '123', 'subject': 'Мармелад', 'term': PHRASE}).json()
    assert [day['orders'] for day in search['days']] == [1, 0, 3]
    assert search['rows'][0]['orders']['percentile'] == '72'
    assert 'апельсином' in search['rows'][0]['missing_words']
    assert 'лимоном' not in search['rows'][0]['missing_words']
    assert client.get(seo, params={'account_id': 'foreign'}).status_code == 404
    assert client.get(detail, params={**params, 'account_id': 'foreign'}).status_code == 404
    explain = {'source': 'ads_clusters', 'metric': 'campaign_spend', 'period': {'since': str(OLD), 'until': str(DAY)},
               'filters': {'account_id': wb, 'campaign_id': '81'}}
    result = client.post('/v3/explain', json=explain).json()
    assert result['breakdown']['items'][1]['value'] == '174.78'
    assert result['breakdown']['reconciled'] is True
    search_explain = {**explain, 'source': 'search_queries', 'metric': 'frequency',
                      'filters': {'account_id': wb, 'sku': '123', 'phrase': PHRASE}}
    assert client.post('/v3/explain', json=search_explain).json()['value'] == '210'
    assert client.get(f'/marketplace-work/facts/{bid_fact_id}').status_code == 200
    client.app.state.user['roles'] = ['marketplace_manager']
    manager = client.get(detail, params=params).json()
    assert manager['clusters'][0]['spend'] is None
    assert all(row['attention'] is None and row['bid'] is None for row in manager['clusters'])
    assert manager['campaigns'][0]['reconciliation'] is None and manager['campaigns'][0]['zones'][0]['spend_share'] is None
    assert manager['products'][0]['minus'] is None
    assert client.post('/v3/explain', json=explain).json()['hidden']
    assert client.get(f'/marketplace-work/facts/{bid_fact_id}').status_code == 403
    assert client.get(seo).status_code == 200
    client.app.state.user['roles'] = ['buyer']
    assert client.get(detail).status_code == client.get(seo).status_code == 403


def test_seo_uses_advertising_with_search_queries_disabled(client, engine):
    seo = '/v3/sales/search-clusters'
    assert client.get(seo, params={'period': PERIOD}).json()['rows'] == []
    with Session(engine) as db, db.begin():
        wb, _ = seed(db, enabled=True)
        search = db.scalar(select(Stream).where(Stream.account_id == wb, Stream.kind == 'search_queries'))
        search.enabled, search.error = False, connector.JAM_REQUIRED
    params = {'period': PERIOD, 'account_id': wb, 'sku': '123', 'subject': 'Мармелад'}
    report = client.get(seo, params=params).json()
    assert report['reason'] is None and report['total'] == 4
    rows = {row['phrase']: row for row in report['rows']}
    assert rows[PHRASE]['views'] == 280 and rows[PHRASE]['carts'] == 2
    assert rows[PHRASE]['ctr'] == '7.14' and rows[PHRASE]['cpm'] == '1071.43'
    assert rows['мармелад лимонный']['status'] == 'active' and rows['мармелад лимонный']['views'] is None
    assert rows['мармелад оптом']['status'] == 'excluded' and rows['мармелад весовой']['status'] == 'archived'
    checks = {row['phrase']: row['missing_words'] for row in report['card_checks']}
    assert 'апельсином' in checks[PHRASE] and 'лимоном' not in checks[PHRASE] and 'мармелад оптом' not in checks
    assert [(row['views_share'], row['orders_share']) for row in report['zones']] == [('95.00', '50.00'), ('5.00', '50.00')]
    days = client.get(seo, params={**params, 'campaign_id': '81', 'term': 'мармелад лимонный'}).json()['days']
    assert [(row['avg_position'], row['orders']) for row in days] == [('7.25', 1), ('5.40', 0), ('3.80', 1)]
    empty = client.get(seo, params={**params, 'sku': '125', 'subject': 'Чай'}).json()
    assert empty['reason'] == 'По этому товару нет рекламных показов — кластеры появятся после запуска кампании'
    assert client.get(seo, params={**params, 'account_id': 'foreign'}).status_code == 404
    assert client.get(seo, params={**params, 'term': PHRASE}).status_code == 422
    assert client.get('/v3/sales/search-queries').status_code == 404
    explain = {'source': 'ads_clusters', 'metric': 'views', 'period': {'since': str(OLD), 'until': str(DAY)},
               'filters': {'account_id': wb, 'campaign_id': '81', 'sku': '123', 'phrase': PHRASE, 'from': 'seo'}}
    assert client.post('/v3/explain', json=explain).json()['value'] == '280'
    assert client.post('/v3/explain', json={**explain, 'source': 'search_queries', 'metric': 'frequency'}).status_code == 404
    overview = client.get('/v3/settings/integrations').json()
    sources = client.get('/marketplace-work/sources').json()
    search = next(row for row in overview['streams'] if row['kind'] == 'search_queries')
    assert search['state'] == 'off' and '«Джем»' in search['reason']
    assert all(row['kind'] != 'search_queries' for row in sources['jobs'])
    assert all(row['kind'] != 'search_queries' for account in sources['accounts'] for row in account['streams'])
    client.app.state.user['roles'] = ['marketplace_manager']
    manager = client.get(seo, params=params).json()
    assert not manager['financial'] and manager['rows'][1]['spend'] is None and manager['rows'][1]['cpm'] is None
    client.app.state.user['roles'] = ['buyer']
    assert client.get(seo).status_code == 403


def test_ozon_ads_summary_compares_matching_periods(client, engine):
    with Session(engine) as db, db.begin():
        _, ozon = seed(db)
        start, end = OLD - timedelta(days=7), DAY - timedelta(days=7)
        previous = {**FIXTURE['daily']['rows'][0], 'date': str(end), 'expense': '40.06', 'orders': '1'}
        seed_sync(db, db.get(Account, ozon), 'ozon_ads_daily', [previous], {'ids': [910]}, since=start, until=end)
    query = {'period': PERIOD, 'provider': 'ozon', 'compare': 'previous_period'}
    report = client.get('/v3/sales/ads/detail', params=query).json()
    assert report['summary']['spend'] == '80.12' and report['summary']['orders'] == 2
    assert report['previous_summary']['spend'] == '40.06' and report['previous_summary']['orders'] == 1
    client.app.state.user['roles'] = ['marketplace_manager']
    report = client.get('/v3/sales/ads/detail', params=query).json()
    assert report['summary']['spend'] is None and report['previous_summary']['spend'] is None


def test_minus_draft_full_list_and_dry_run(client, engine, monkeypatch):
    with Session(engine) as db, db.begin():
        wb, _ = seed(db, enabled=False)
    payload = {'kind': 'ads_minus', 'provider': 'wb', 'subject': 'Любой',
               'payload': {'account_id': wb, 'campaign_id': '81', 'external_sku': '123', 'phrases': ['лишнее', 'лишнее']}}
    draft = client.post('/v3/actions', json=payload)
    assert draft.status_code == 201, draft.text
    row = draft.json()['items'][0]
    assert row['preview']['before'] == {'norm_queries': ['мармелад оптом']}
    assert row['preview']['after'] == {'norm_queries': ['лишнее', 'мармелад оптом']}
    assert row['preview']['live_execution'] is False
    assert row['request']['path'] == '/adv/v0/normquery/set-minus'
    assert row['request']['body'] == {'advert_id': 81, 'nm_id': 123, 'norm_queries': ['лишнее', 'мармелад оптом']}
    removed = client.post('/v3/actions', json={**payload, 'payload': {**payload['payload'], 'phrases': [],
                                                                     'remove_phrases': ['мармелад оптом']}})
    assert removed.status_code == 201 and removed.json()['items'][0]['request']['body']['norm_queries'] == []
    client.app.state.user['id'] = 'admin'
    client.app.state.user['roles'] = ['admin']
    assert client.post(f"/v3/actions/{row['id']}/confirm", json={'version': row['version']}).status_code == 200
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', 'ads_minus')
    def fail_if_called(*args, **kwargs):
        pytest.fail('Dry run attempted to create an executor')
    with Session(engine) as db:
        mp_action_worker.step(db, 'wb', executor_factory=fail_if_called)
        assert db.get(MPAction, row['id']).status == 'dry_run_ok'
    client.app.state.user['roles'] = ['marketplace_manager']
    assert client.post('/v3/actions', json=payload).status_code == 403
