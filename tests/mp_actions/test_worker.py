from datetime import timedelta
from copy import deepcopy
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.connectors.autopilot import MarketplaceExecutor
from apps.api.connectors.mp_actions import action_type
from apps.api.models import Audit, now
from apps.api.mp_action_models import MPAction, MPActionLane
from apps.api.services import mp_action_worker as worker
from .samples import PAIRS, body, read_response, write_response


def confirmed(client, provider='wb', kind='price'):
    r = client.post('/v3/actions', json=body(provider, kind))
    assert r.status_code == 201, r.text
    row = r.json()['items'][0]
    client.app.state.user['id'] = 'reviewer' if row['created_by'] != 'reviewer' else 'second-reviewer'
    r = client.post('/v3/actions/' + row['id'] + '/confirm', json={'version': row['version']})
    assert r.status_code == 200, r.text
    return row['id']


def enable(monkeypatch, kind):
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'true')
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', kind)


def get(engine, identity):
    with Session(engine) as db:
        return db.get(MPAction, identity)


def execute(engine, provider, handler, at):
    factory = lambda p, k, t: MarketplaceExecutor(p, k, t, transport=httpx.MockTransport(handler))
    return worker.tick(engine, executor_factory=factory, at=at)[provider]


@pytest.mark.parametrize('provider,kind', PAIRS)
def test_dry_run_uses_no_transport_even_for_reads(client, engine, provider, kind):
    identity = confirmed(client, provider, kind)
    result = worker.tick(engine, executor_factory=lambda *a: pytest.fail('dry run constructed executor'))
    row = get(engine, identity)
    assert result[provider] == row.status == 'dry_run_ok'
    assert row.request and row.response['external_requests'] == 0
    assert client.post('/v3/actions/' + identity + '/confirm', json={'version': row.version}).status_code == 409


@pytest.mark.parametrize('provider,kind', [p for p in PAIRS if p != ('ozon', 'promo_join')])
def test_stale_preview_fails_before_any_write(client, engine, monkeypatch, provider, kind):
    identity = confirmed(client, provider, kind)
    enable(monkeypatch, kind)
    adapter = action_type(provider, kind, body(provider, kind)['payload'])
    def stale(request):
        assert request.url.path != adapter.build_request().path
        return httpx.Response(200, json=read_response(provider, kind, adapter.desired()))
    assert execute(engine, provider, stale, now()) == 'failed'
    assert get(engine, identity).error == 'на площадке уже другое значение'


@pytest.mark.parametrize('provider,kind', [p for p in PAIRS if p != ('ozon', 'promo_join')])
def test_success_and_async_poll_never_resend(client, engine, monkeypatch, provider, kind):
    identity = confirmed(client, provider, kind)
    enable(monkeypatch, kind)
    adapter = action_type(provider, kind, body(provider, kind)['payload'])
    state, writes, polls = adapter.payload['before'], [], []
    def handle(request):
        nonlocal state
        path = request.url.path
        if path == adapter.build_request().path:
            writes.append(path)
            state = adapter.desired()
            return httpx.Response(200, json=write_response(provider, kind))
        if path == '/v1/product/import/info':
            polls.append(path)
            return httpx.Response(200, json={'result': {'items': [{'offer_id': 'test-offer', 'status': 'processing' if len(polls) == 1 else 'imported', 'errors': []}]}})
        if path == '/content/v2/cards/error/list':
            polls.append(path)
            return httpx.Response(200, json={'data': {'items': [], 'cursor': {'next': False}}})
        if path == '/api/v2/history/tasks':
            polls.append(path)
            return httpx.Response(200, json={'data': None if len(polls) == 1 else {'status': 3}})
        if path == '/v5/product/info/prices':
            return httpx.Response(200, json=read_response(provider, 'price', state))
        return httpx.Response(200, json=read_response(provider, kind, state))
    start = now()
    for i in range(8):
        execute(engine, provider, handle, start + timedelta(seconds=(worker.interval(provider, kind) + 1) * i))
        if get(engine, identity).status == 'done': break
    row = get(engine, identity)
    assert row.status == 'done', row.error
    assert len(writes) == 1
    assert row.response['verified'] is True
    assert row.response['readback']
    with Session(engine) as db:
        events = list(db.scalars(select(Audit).where(Audit.detail['id'].as_string() == identity)))
        assert events[-1].action == 'mp_action.done'


@pytest.mark.parametrize('provider,kind', [p for p in PAIRS if p != ('ozon', 'promo_join')])
@pytest.mark.parametrize('failure', ['rate_limit', 'timeout', 'validation'])
def test_write_failure_is_final_with_no_automatic_retry(client, engine, monkeypatch, provider, kind, failure):
    identity = confirmed(client, provider, kind)
    enable(monkeypatch, kind)
    adapter = action_type(provider, kind, body(provider, kind)['payload'])
    count = 0
    def handle(request):
        nonlocal count
        if request.url.path == adapter.build_request().path:
            count += 1
            if failure == 'timeout': raise httpx.ReadTimeout('synthetic-secret', request=request)
            return httpx.Response(429 if failure == 'rate_limit' else 400, headers={'Retry-After': '900'}, json={'message': 'Ошибка данных'})
        if request.url.path == '/v5/product/info/prices':
            return httpx.Response(200, json=read_response(provider, 'price', adapter.payload['before']))
        return httpx.Response(200, json=read_response(provider, kind, adapter.payload['before']))
    at = now()
    execute(engine, provider, handle, at)
    execute(engine, provider, handle, at + timedelta(hours=2))
    if provider == 'ozon' and kind == 'card_update':
        execute(engine, provider, handle, at + timedelta(hours=2, seconds=2))
    row = get(engine, identity)
    assert row.status == ('verify_failed' if failure == 'timeout' else 'failed')
    if failure == 'rate_limit': assert row.response['retry_after'] == 900
    for i in range(3): execute(engine, provider, handle, at + timedelta(hours=3 + i))
    assert count == 1


def test_crash_after_write_fence_never_resends(client, engine, monkeypatch):
    identity = confirmed(client)
    enable(monkeypatch, 'price')
    with Session(engine) as db:
        row = db.get(MPAction, identity)
        row.response = {'phase': 'submitting'}
        worker.transition(db, row, 'running', 'system:test')
        db.commit()
    assert worker.tick(engine, executor_factory=lambda *a: pytest.fail('resubmitted'))['wb'] == 'verify_failed'
    assert 'повтор запрещён' in get(engine, identity).error


def test_provider_pacing_and_running_lane_blocks_second_action(client, engine, monkeypatch):
    first, second = confirmed(client), confirmed(client)
    enable(monkeypatch, 'price')
    count = 0
    def handle(request):
        nonlocal count
        count += 1
        return httpx.Response(200, json=read_response('wb', 'price', {'price': '110', 'discount': 10}))
    at = now()
    assert execute(engine, 'wb', handle, at) == 'running'
    assert execute(engine, 'wb', handle, at) == 'waiting'
    assert count == 1 and get(engine, second).status == 'confirmed'
    assert get(engine, first).response['phase'] == 'submit'


def test_ozon_promo_unknown_schema_cannot_be_sent(client, engine, monkeypatch):
    identity = confirmed(client, 'ozon', 'promo_join')
    enable(monkeypatch, 'promo_join')
    assert worker.tick(engine, executor_factory=lambda *a: pytest.fail('unverified schema was sent'))['ozon'] == 'failed'
    assert 'официальной документации' in get(engine, identity).error


def test_read_polls_429_wait_and_resume_without_a_second_write(client, engine, monkeypatch):
    identity = confirmed(client, 'ozon', 'card_create')
    enable(monkeypatch, 'card_create')
    adapter = action_type('ozon', 'card_create', body('ozon', 'card_create')['payload'])
    writes, polls = [], []
    def handle(request):
        if request.url.path == '/v3/product/import':
            writes.append(1)
            return httpx.Response(200, json={'result': {'task_id': 77}})
        if request.url.path == '/v1/product/import/info':
            polls.append(1)
            return httpx.Response(429, headers={'Retry-After': '900'}) if len(polls) == 1 else httpx.Response(200, json={'result': {'items': [{'status': 'imported'}]}})
        if request.url.path == '/v5/product/info/prices':
            return httpx.Response(200, json=read_response('ozon', 'price', adapter.desired()))
        return httpx.Response(200, json=read_response('ozon', 'card_create', adapter.payload['before'] if not writes else adapter.desired()))
    at = now()
    execute(engine, 'ozon', handle, at)
    execute(engine, 'ozon', handle, at + timedelta(seconds=2))
    execute(engine, 'ozon', handle, at + timedelta(seconds=4))
    assert get(engine, identity).status == 'running'
    assert execute(engine, 'ozon', handle, at + timedelta(seconds=6)) == 'waiting'
    execute(engine, 'ozon', handle, at + timedelta(seconds=906))
    execute(engine, 'ozon', handle, at + timedelta(seconds=908))
    execute(engine, 'ozon', handle, at + timedelta(seconds=910))
    assert get(engine, identity).status == 'done' and len(writes) == 1


def test_shared_sync_cooldown_is_respected(client, engine, monkeypatch):
    from apps.api.marketplace_work_models import MarketplaceAccount
    identity = confirmed(client)
    enable(monkeypatch, 'price')
    at = now()
    with Session(engine) as db:
        account = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.provider == 'wb'))
        account.next_request_at = at + timedelta(minutes=10)
        db.commit()
    assert worker.tick(engine, at=at, executor_factory=lambda *a: pytest.fail('ignored sync cooldown'))['wb'] == 'waiting'
    assert get(engine, identity).status == 'running'


def test_verification_mismatch_is_not_done(client, engine, monkeypatch):
    identity = confirmed(client)
    enable(monkeypatch, 'price')
    with Session(engine) as db:
        row = db.get(MPAction, identity)
        row.response = {'phase': 'verify', 'deadline': (now() - timedelta(seconds=1)).isoformat()}
        worker.transition(db, row, 'running', 'system:test')
        db.commit()
    def stale(_): return httpx.Response(200, json=read_response('wb', 'price', {'price': '999', 'discount': 10}))
    assert execute(engine, 'wb', stale, now()) == 'verify_failed'


def test_basic_wb_quota_uses_current_documentation(monkeypatch):
    import base64
    token = base64.urlsafe_b64encode(b'{"acc":1}').decode().rstrip('=')
    monkeypatch.setenv('WB_API_TOKEN', 'synthetic.' + token + '.signature')
    assert worker.interval('wb', 'price') >= 901
    assert worker.interval('wb', 'card_media') >= 1801
    assert worker.interval('wb', 'catalog') >= 1801
    assert worker.interval('wb', 'review_reply') >= 721


def test_wb_promo_pages_resume_one_request_per_tick(client, engine, monkeypatch):
    import json
    identity = confirmed(client, 'wb', 'promo_join')
    enable(monkeypatch, 'promo_join')
    offsets = []
    def handle(request):
        offset = int(request.url.params['offset'])
        offsets.append(offset)
        return httpx.Response(200, json={'data': {'nomenclatures': [{'id': 900 + i} for i in range(1000)] if offset == 0 else []}})
    at = now()
    assert execute(engine, 'wb', handle, at) == 'running'
    assert get(engine, identity).response['read_cursor'] == {'offset': 1000}
    assert execute(engine, 'wb', handle, at + timedelta(seconds=4000)) == 'running'
    assert get(engine, identity).response['phase'] == 'submit'
    assert 'read_cursor' not in get(engine, identity).response
    assert offsets == [0, 1000]
