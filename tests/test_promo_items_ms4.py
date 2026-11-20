"""MS4 uses only documented source shapes and local transactional captures."""
import asyncio
import base64
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.connectors.http import LocalLimiter, ResponseError, SafeHTTPClient
from apps.api.connectors.marketplace_work import fetch_page
from apps.api.domains.platform_v3.explain import router as explain
from apps.api.domains.platform_v3.price_rules import router
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from apps.api.marketplace_work_models import MarketplaceJob as Job, MarketplacePromoItem as Item, MarketplaceStream as Stream
from apps.api.models import Audit, now
from apps.api.services import marketplace_work as work, mp_action_worker, price_economics, promo_capture
from tests.ms4_fixture import SOURCE, add_promo, capture, seed, stream
from tests.test_platform_autopilot import USER, client, create_rule, engine, generate, no_transport, trial

PROMOS = '/v3/sales/promos'


def local_client(host, handler):
    async def ignore(_):
        pass

    return SafeHTTPClient(account_key='fixture', base_url=host, headers={}, limiter=LocalLimiter(0), metadata_hook=ignore,
                          transport=httpx.MockTransport(handler), attempts=1)


def test_wb_pages_and_422():
    calls = []

    def handler(request):
        calls.append(dict(request.url.params))
        assert request.method == 'GET' and request.url.path == '/api/v1/calendar/promotions/nomenclatures'
        if request.url.params['promotionID'] == '2':
            return httpx.Response(422, json=SOURCE['wb_unavailable'])
        items = SOURCE['wb_joined']['data']['nomenclatures']
        if request.url.params['offset'] == '0':
            items = [{**items[0], 'id': index + 1} for index in range(1000)]
        return httpx.Response(200, json={'data': {'nomenclatures': items}})

    async def run():
        api = local_client('https://dp-calendar-api.wildberries.ru', handler)
        at = now().date()
        try:
            rows, cursor, done = await fetch_page('wb', 'promo_items', at, at, {'promo_id': '1', 'in_action': True}, client=api)
            assert len(rows) == 1000 and cursor['offset'] == 1000 and not done
            rows, _, done = await fetch_page('wb', 'promo_items', at, at, cursor, client=api)
            assert done and promo_capture.normalized('wb', rows[0], True)['plan_price'] == Decimal('60.03')
            rows, cursor, done = await fetch_page('wb', 'promo_items', at, at, {'promo_id': '2', 'in_action': False}, client=api)
            assert rows == [] and done and cursor['unavailable']
        finally:
            await api.close()

    asyncio.run(run())
    assert calls == [
        {'promotionID': '1', 'inAction': 'true', 'limit': '1000', 'offset': '0'},
        {'promotionID': '1', 'inAction': 'true', 'limit': '1000', 'offset': '1000'},
        {'promotionID': '2', 'inAction': 'false', 'limit': '1000', 'offset': '0'},
    ]


def test_ozon_cursor_and_money():
    import json
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append((request.url.path, body))
        assert request.method == 'POST'
        name = 'ozon_candidates' if request.url.path.endswith('/candidates') else 'ozon_joined'
        if body['last_id'] == '2003':
            name = 'ozon_joined_tail'
        return httpx.Response(200, json=SOURCE[name])

    async def run():
        api = local_client('https://api-seller.ozon.ru', handler)
        day = now().date()
        try:
            rows, cursor, done = await fetch_page('ozon', 'promo_items', day, day, {'promo_id': '621', 'in_action': True}, client=api)
            assert not done and cursor['last_id'] == '2003'
            first = promo_capture.normalized('ozon', rows[0], True)
            assert first['price'] == Decimal('103.50') and first['plan_price'] == Decimal('60.23')
            assert first['raw']['marketplace_seller_price']['amount'] == '91.32'
            assert first['raw']['min_stock'] == 2 and first['raw']['add_mode'] == 'SELLER'
            rows, _, done = await fetch_page('ozon', 'promo_items', day, day, cursor, client=api)
            assert done and rows[0]['id'] == 2010
            rows, _, done = await fetch_page('ozon', 'promo_items', day, day, {'promo_id': '621', 'in_action': False}, client=api)
            assert done and rows[0]['id'] == 2001
        finally:
            await api.close()

    asyncio.run(run())
    assert calls == [
        ('/v2/actions/products', {'action_id': 621, 'limit': 100, 'last_id': ''}),
        ('/v2/actions/products', {'action_id': 621, 'limit': 100, 'last_id': '2003'}),
        ('/v2/actions/candidates', {'action_id': 621, 'limit': 100, 'last_id': ''}),
    ]


def test_shared_wb_calendar_quota_and_rotation(engine, monkeypatch):
    from apps.api.connectors import marketplace_work as connector

    clock = now()
    calls = []
    token = base64.urlsafe_b64encode(b'{"acc":1}').decode().rstrip('=')
    monkeypatch.setenv('WB_API_TOKEN', 'mock.' + token + '.mock')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'one')
    monkeypatch.setattr(work, 'now', lambda: clock)
    monkeypatch.setattr(promo_capture, 'now', lambda: clock)
    assert connector.basic_wb_token()
    with Session(engine) as db, db.begin():
        account = db.get(Account, 'account')
        calendar_rows = [
            add_promo(db, account, 'regular', 620, 'Текущая', days=-1).raw,
            add_promo(db, account, 'auto', 622, 'Автоакция', days=-3, kind='auto').raw,
            add_promo(db, account, 'future', 624, 'Через 14 дней', days=13).raw,
            add_promo(db, account, 'far', 625, 'Через 15 дней', days=15).raw,
        ]
        calendar = stream(db, account, 'promos')
        calendar_job, _ = work.enqueue(db, calendar, clock.date(), clock.date())
        calendar_id = calendar_job.id

    async def fake_fetch(provider, kind, since, until, cursor):
        calls.append((clock, kind, {**cursor}))
        if kind == 'promos':
            if not cursor:
                return [], {'stage': 'details', 'ids': [620, 622, 624, 625], 'offset': 0}, False
            return calendar_rows, {**cursor, 'offset': 100}, True
        return [], {**cursor, 'unavailable': True}, True

    monkeypatch.setattr(work, 'fetch_page', fake_fetch)
    first = work.claim_job(engine, account_id='account')
    assert first['id'] == calendar_id
    assert asyncio.run(work.process_one(engine, first))
    clock += timedelta(seconds=3600)
    assert work.claim_job(engine, account_id='account') is None
    with Session(engine) as db:
        assert not mp_action_worker.reserve_request(db, 'wb', 'promo_join', 'one', clock)
        item_stream = db.scalar(select(Stream).where(Stream.account_id == 'account', Stream.kind == 'promo_items'))
        assert item_stream.enabled and item_stream.interval_minutes == 61
        assert not db.scalar(select(Stream.id).join(Account, Account.id == Stream.account_id).where(
            Account.provider == 'ozon', Stream.kind == 'promo_items'))
    clock += timedelta(seconds=1)
    lease = work.claim_job(engine, account_id='account')
    assert lease['kind'] == 'promos' and lease['checkpoint']['stage'] == 'details'
    assert asyncio.run(work.process_one(engine, lease))
    clock += timedelta(seconds=3600)
    assert work.claim_job(engine, account_id='account') is None
    clock += timedelta(seconds=1)
    lease = work.claim_job(engine, account_id='account')
    assert lease['kind'] == 'promo_items' and lease['checkpoint']['promo_id'] == '620'
    assert lease['checkpoint']['in_action'] is True
    assert asyncio.run(work.process_one(engine, lease))
    clock += timedelta(seconds=3600)
    assert work.claim_job(engine, account_id='account') is None
    with Session(engine) as db:
        job = db.get(Job, lease['id'])
        item_stream = db.get(Stream, job.stream_id)
        assert job.status == 'done' and job.result['unavailable'] and item_stream.error is None
        assert item_stream.last_success_at is None
        next_side, _ = promo_capture.prepare(db, item_stream, db.get(Account, 'account'), clock)
        assert next_side['promo_id'] == '624' and next_side['in_action'] is True
    assert [kind for _, kind, _ in calls] == ['promos', 'promos', 'promo_items']
    assert all(following[0] - previous[0] == timedelta(seconds=3601) for previous, following in zip(calls, calls[1:]))


def test_ozon_pacing_atomic_pages_and_six_hour_refresh(engine, monkeypatch):
    clock = now()
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'one')
    monkeypatch.setenv('OZON_CLIENT_ID', 'fixture-client')
    monkeypatch.setenv('OZON_API_KEY', 'fixture-key')
    monkeypatch.setattr(work, 'now', lambda: clock)
    monkeypatch.setattr(promo_capture, 'now', lambda: clock)
    with Session(engine) as db, db.begin():
        account = next(account for account in work.ensure_accounts(db, 'one') if account.provider == 'ozon')
        account_id = account.id
        add_promo(db, account, 'ozon-calendar', 621, 'Промокод', kind='promocode')

    async def page(provider, kind, since, until, cursor):
        assert (provider, kind) == ('ozon', 'promo_items')
        if not cursor['in_action']:
            return SOURCE['ozon_candidates']['products'], cursor, True
        if not cursor.get('last_id'):
            return SOURCE['ozon_joined']['products'], {**cursor, 'last_id': '2003'}, False
        return SOURCE['ozon_joined_tail']['products'], {**cursor, 'last_id': '2010'}, True

    monkeypatch.setattr(work, 'fetch_page', page)
    first = work.claim_job(engine, account_id=account_id)
    assert first['checkpoint']['in_action'] is True
    assert asyncio.run(work.process_one(engine, first))
    with Session(engine) as db:
        assert not list(db.scalars(select(Item)))
    clock += timedelta(milliseconds=200)
    assert work.claim_job(engine, account_id=account_id) is None
    clock += timedelta(milliseconds=800)
    second = work.claim_job(engine, account_id=account_id)
    assert second['id'] == first['id'] and second['checkpoint']['last_id'] == '2003'
    assert asyncio.run(work.process_one(engine, second))
    clock += timedelta(seconds=1)
    candidates = work.claim_job(engine, account_id=account_id)
    assert candidates['checkpoint']['in_action'] is False
    assert asyncio.run(work.process_one(engine, candidates))
    clock += timedelta(seconds=1)
    assert work.claim_job(engine, account_id=account_id) is None
    with Session(engine) as db:
        assert set(db.scalars(select(Item.external_sku))) == {'2001', '2003', '2010'}
        sync = db.scalar(select(Stream).where(Stream.account_id == account_id, Stream.kind == 'promo_items'))
        assert sync.interval_minutes == 360 and work.instant(sync.next_run_at) == clock + timedelta(hours=6, seconds=-2)


@pytest.fixture
def seeded(client, engine):
    client.app.include_router(router, prefix='/v3')
    client.app.include_router(explain, prefix='/v3')
    with Session(engine) as db, db.begin():
        seed(db)


def test_replace_side_and_preserve_existing_on_invalid_capture(engine, seeded):
    with Session(engine) as db, db.begin():
        account, fact = db.get(Account, 'account'), db.get(Fact, 'ms4-wb')
        moved = {**SOURCE['wb_candidates']['data']['nomenclatures'][0], 'id': 44, 'planPrice': 88.77}
        capture(db, account, fact, False, [[moved], [moved]])
        rows = list(db.scalars(select(Item).where(Item.promo_id == '620')))
        assert [(row.external_sku, row.in_action, row.plan_price) for row in rows] == [('44', False, Decimal('88.77'))]
        capture(db, account, fact, False, [[]], captured_at=now() - timedelta(minutes=1))
        assert db.scalar(select(Item.plan_price).where(Item.promo_id == '620')) == Decimal('88.77')
        with pytest.raises(ResponseError), db.begin_nested():
            capture(db, account, fact, False, [[{**moved, 'planPrice': 'bad'}]])
        assert db.scalar(select(Item.plan_price).where(Item.promo_id == '620')) == Decimal('88.77')
        capture(db, account, fact, False, [[]])
        assert db.scalar(select(Item).where(Item.promo_id == '620')) is None
        assert db.scalar(select(Audit.id).where(Audit.action == 'marketplace.promo_items_captured').limit(1))


def test_overview_explanation_and_finance_permissions(client, engine, seeded):
    rule = create_rule(client, kind='promo', settings={'max_step_pct': '5', 'min_margin_pct': '30'})
    wb = client.get(PROMOS, params={'identity': 'ms4-wb'}).json()['items'][0]
    assert wb['joined_at'] and wb['candidates_at'] and wb['items_count'] == 2
    rows = {row['source_sku']: row for row in wb['items']}
    assert rows['42']['action_price'] == '100.07' and rows['42']['plan_discount'] == '20.00'
    assert rows['44']['joined'] and rows['44']['attention']['level'] == 'serious'
    assert rows['42']['attention'] is None
    assert client.get(PROMOS, params={'identity': 'ms4-wb', 'offset': 1, 'limit': 1}).json()['items'][0]['items'] == [rows['44']]
    ozon = client.get(PROMOS, params={'identity': 'ms4-ozon'}).json()['items'][0]
    assert [(row['source_sku'], row['sku_id'], row['external_sku']) for row in ozon['items']] == [
        ('2001', 'sku', '401'), ('2003', 'ms2-second', '403'), ('2010', None, '2010'),
    ]
    assert ozon['items'][1]['max_action_price'] == '85.20'
    for identity, reason in [('ms4-auto', 'автоакций'), ('ms4-no-snapshot', 'нет цен акции'), ('ms4-unavailable', 'завершилась')]:
        empty = client.get(PROMOS, params={'identity': identity}).json()['items'][0]
        assert not empty['items'] and reason in empty['reason']
    with Session(engine) as db:
        snapshot = price_economics.source(db, USER, 'sku', 'wb')
        _, inputs = price_economics.economics_inputs(snapshot['sku'], snapshot['economics_policy'], now().date())
        profit, _ = price_economics.margin_at_price(inputs, Decimal('100.07'))
        assert Decimal(rows['42']['profit']) == profit.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    day = now().date().isoformat()
    body = {'source': 'promo_margin', 'metric': 'profit', 'period': {'since': day, 'until': day},
            'filters': {'identity': 'ms4-wb', 'source_sku': '42'}}
    response = client.post('/v3/explain', json=body)
    assert response.status_code == 200, response.text
    why = response.json()
    assert why['value'] == '35.06' and why['freshness'][0]['updated_at']
    assert [term['label'] for term in why['formula']][:5] == ['Цена в акции', 'Себестоимость', 'Комиссия', 'Логистика', 'Реклама']
    margin = client.post('/v3/explain', json={**body, 'metric': 'margin_pct'}).json()
    assert [term['operator'] for term in margin['formula']] == ['+', '÷', '×']
    assert Decimal(margin['value']) == Decimal(rows['42']['margin_pct'])
    client.app.state.user = {'id': 'manager', 'roles': ['marketplace_manager'], 'tenant_id': 'one'}
    hidden = client.get(PROMOS, params={'identity': 'ms4-wb'}).json()
    assert not hidden['financial']
    for row in hidden['items'][0]['items']:
        assert all(row[key] is None for key in ('action_price', 'seller_price', 'buyer_price', 'profit', 'margin_pct', 'attention', 'max_action_price'))
    assert client.post('/v3/explain', json=body).json()['hidden']
    assert all('action_price' not in (item['before'] or {}) and 'margin_pct' not in (item['after'] or {}) for item in trial(client, rule)['items'])
    client.app.state.user = {**USER, 'tenant_id': 'other'}
    assert client.get(PROMOS).json()['items'] == []
    assert client.get(PROMOS, params={'identity': 'ms4-wb'}).status_code == 404
    assert client.post('/v3/explain', json=body).status_code == 404


@pytest.mark.parametrize(('provider', 'action_price'), [('wb', '100.07'), ('ozon', '100.19')])
def test_rule_drafts_use_snapshot(client, seeded, provider, action_price):
    rule = create_rule(client, kind='promo', provider=provider, settings={'max_step_pct': '5', 'min_margin_pct': '30'})
    preview = trial(client, rule)
    assert preview['external_requests'] == 0
    response = generate(client, rule, preview)
    assert response.status_code == 201, response.text
    drafts = {row['kind']: row for row in response.json()['items']}
    assert drafts['promo_join']['status'] == drafts['promo_leave']['status'] == 'draft'
    assert drafts['promo_join']['payload']['action_price'] == action_price
    if provider == 'ozon':
        assert drafts['promo_join']['payload']['product_id'] == '2001'
    else:
        assert 'action_price' not in drafts['promo_join']['request']['body']['data']


def test_refresh_with_unchanged_promotion_terms_does_not_duplicate_drafts(client, engine, seeded):
    rule = create_rule(client, kind='promo', settings={'max_step_pct': '5', 'min_margin_pct': '30'})
    assert len(generate(client, rule, trial(client, rule)).json()['items']) == 2
    with Session(engine) as db, db.begin():
        account, fact = db.get(Account, 'account'), db.get(Fact, 'ms4-wb')
        fact.id = 'ms4-wb-refreshed'
        capture(db, account, fact, False, [SOURCE['wb_candidates']['data']['nomenclatures']])
    assert generate(client, rule, trial(client, rule)).json()['items'] == []
