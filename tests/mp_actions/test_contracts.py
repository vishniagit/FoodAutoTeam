import json
import socket
import httpx
import pytest
from apps.api.connectors.autopilot import MarketplaceExecutor, ExecutionError, enabled
from apps.api.connectors.mp_actions import action_type, clean
from .samples import PAIRS, payload, read_response, write_response

# Independent endpoint expectations, including the September 2026 Ozon replacement.
PATHS = {
    'wb': {'card_create': '/content/v2/cards/upload', 'card_update': '/content/v2/cards/update', 'card_media': '/content/v3/media/save', 'price': '/api/v2/upload/task', 'promo_join': '/api/v1/calendar/promotions/upload', 'review_reply': '/api/v1/feedbacks/answer', 'question_answer': '/api/v1/questions'},
    'ozon': {'card_create': '/v3/product/import', 'card_update': '/v3/product/import', 'card_media': '/v1/product/pictures/import', 'price': '/v1/product/import/prices', 'promo_join': '/v1/actions/products/update', 'promo_leave': '/v2/actions/products/deactivate', 'review_reply': '/v1/review/comment/create', 'question_answer': '/v1/question/answer/create'},
    'ym': {'card_create': '/v2/businesses/20/offer-mappings/update', 'card_update': '/v2/businesses/20/offer-mappings/update', 'card_media': '/v2/businesses/20/offer-mappings/update', 'price': '/v2/businesses/20/offer-prices/updates', 'promo_join': '/v2/businesses/20/promos/offers/update', 'promo_leave': '/v2/businesses/20/promos/offers/delete', 'review_reply': '/v2/businesses/20/goods-feedback/comments/update', 'question_answer': '/v1/businesses/20/goods-questions/update'},
}


@pytest.mark.parametrize('provider,kind', PAIRS)
def test_validate_read_write_and_verify(provider, kind):
    p = payload(provider, kind)
    adapter = action_type(provider, kind, p)
    assert adapter.validate() == []
    spec = adapter.build_request()
    assert spec.path == PATHS[provider][kind]
    assert spec.method == ('PATCH' if (provider, kind) == ('wb', 'question_answer') else 'POST')
    assert spec.documentation.startswith('https://')
    calls = []
    state = p['before']
    def handle(request):
        nonlocal state
        calls.append(request)
        if request.url.path == spec.path:
            assert json.loads(request.content) == spec.body
            state = adapter.desired()
            return httpx.Response(200, json=write_response(provider, kind))
        if request.url.path == '/v5/product/info/prices':
            return httpx.Response(200, json=read_response(provider, 'price', state))
        return httpx.Response(200, json=read_response(provider, kind, state))
    executor = MarketplaceExecutor(provider, kind, 'demo', transport=httpx.MockTransport(handle))
    adapter.executor = executor
    try:
        assert not adapter.verify(adapter.read_current())
        adapter.submit()
        after = adapter.read_current()
        if adapter.needs_price_read():
            after.update(adapter.read_card_price())
        assert adapter.verify(after)
        assert len(calls) == (4 if adapter.needs_price_read() else 3)
    finally:
        executor.close()


@pytest.mark.parametrize('provider,kind', PAIRS)
@pytest.mark.parametrize('status,code', [(400, 'source_rejected'), (429, 'source_rate_limited')])
def test_platform_validation_and_429_are_single_attempt(provider, kind, status, code):
    calls = []
    def reject(request):
        calls.append(request)
        return httpx.Response(status, json={'message': 'synthetic validation error'}, headers={'Retry-After': '127'})
    executor = MarketplaceExecutor(provider, kind, 'demo', transport=httpx.MockTransport(reject))
    try:
        with pytest.raises(ExecutionError) as error:
            action_type(provider, kind, payload(provider, kind), executor).submit()
        assert error.value.code == code
        assert error.value.retry_after == (127 if status == 429 else None)
        assert len(calls) == 1
    finally:
        executor.close()


@pytest.mark.parametrize('provider,kind', PAIRS)
def test_local_invalid_payload_and_empty_before_cannot_be_confirmed(provider, kind):
    p = payload(provider, kind)
    p['before'] = {}
    assert action_type(provider, kind, p).validate()
    p = payload(provider, kind)
    if kind.startswith('card_'): p['media' if kind == 'card_media' else 'card'] = None
    elif kind == 'price': p['price'] = 'NaN'
    elif kind.startswith('promo_'): p['promo_id'] = ''
    else: p['text'] = ''
    assert action_type(provider, kind, p).validate()


def test_wb_leave_fails_closed_and_secrets_are_never_saved():
    adapter = action_type('wb', 'promo_leave', payload('wb', 'promo_leave'))
    assert 'не публикует' in adapter.validate()[0]
    with pytest.raises(ExecutionError): adapter.build_request()
    assert clean({'token': 'bad', 'nested': {'Authorization': 'bad'}, 'message': 'synthetic-wb'}) == {'nested': {}, 'message': '[скрыто]'}


@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
def test_activation_requires_both_flags_and_tenant(provider, monkeypatch):
    assert not enabled(provider, 'card_create', 'demo')
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'true')
    assert not enabled(provider, 'card_create', 'demo')
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', 'card_create')
    assert enabled(provider, 'card_create', 'demo')
    assert not enabled(provider, 'card_create', 'another-tenant')
    monkeypatch.delenv({'wb': 'WB_API_TOKEN', 'ozon': 'OZON_API_KEY', 'ym': 'YANDEX_API_TOKEN'}[provider])
    assert not enabled(provider, 'card_create', 'demo')


@pytest.mark.parametrize('host', ['api-seller.ozon.ru', 'content-api.wildberries.ru', 'api.partner.market.yandex.ru'])
def test_network_guard_catches_dns_and_direct_socket(host):
    with pytest.raises(AssertionError): socket.getaddrinfo(host, 443)
    with socket.socket() as sock:
        with pytest.raises(AssertionError): sock.connect((host, 443))


def test_read_only_and_host_fences():
    executor = MarketplaceExecutor('wb', 'price', 'demo', transport=httpx.MockTransport(lambda _: pytest.fail('must not reach transport')), read_only=True)
    try:
        with pytest.raises(ExecutionError): executor.request('POST', 'https://evil.example', '/foo', {}, write=True)
        with pytest.raises(ExecutionError): executor.request('POST', 'https://content-api.wildberries.ru', '/foo', {}, write=True)
    finally:
        executor.close()


@pytest.mark.parametrize('provider,kind,response', [
    ('wb', 'card_create', {'data': {'items': [{'vendorCodes': ['test-offer'], 'errors': {'test-offer': ['Недопустимое название']}}], 'cursor': {'next': False}}}),
    ('wb', 'card_update', {'data': {'items': [{'vendorCodes': ['test-offer'], 'errors': {'test-offer': ['Недопустимое название']}}], 'cursor': {'next': False}}}),
    ('ozon', 'card_create', {'result': {'items': [{'offer_id': 'test-offer', 'status': 'failed', 'errors': [{'code': 'INVALID_NAME', 'message': 'Недопустимое название'}]}]}}),
    ('ozon', 'card_update', {'result': {'items': [{'offer_id': 'test-offer', 'status': 'failed', 'errors': [{'code': 'INVALID_NAME', 'message': 'Недопустимое название'}]}]}}),
    ('wb', 'price', {'data': {'status': 4}}),
    ('wb', 'price', {'data': {'status': 5}}),
    ('wb', 'price', {'data': {'status': 6}}),
])
def test_async_rejections_preserve_source_diagnostics(provider, kind, response):
    executor = MarketplaceExecutor(provider, kind, 'demo', transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response)))
    try:
        with pytest.raises(ExecutionError) as error:
            action_type(provider, kind, payload(provider, kind), executor).poll(write_response(provider, kind))
        assert error.value.code == 'source_import_failed' and error.value.details
    finally:
        executor.close()


def test_wb_card_errors_use_documented_cursor_without_unbounded_reads():
    from apps.api.connectors.mp_actions import ReadPending
    requests = []
    def handle(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(200, json={'data': {'items': [], 'cursor': {'next': True, 'updatedAt': '2026-11-14T10:00:00Z', 'batchUUID': 'synthetic-batch'}}})
        return httpx.Response(200, json={'data': {'items': [], 'cursor': {'next': False}}})
    executor = MarketplaceExecutor('wb', 'card_create', 'demo', transport=httpx.MockTransport(handle))
    try:
        adapter = action_type('wb', 'card_create', payload('wb', 'card_create'), executor)
        with pytest.raises(ReadPending) as error:
            adapter.poll({})
        assert len(requests) == 1
        adapter.cursor = error.value.cursor
        assert adapter.poll({}) is True
        assert requests[-1]['cursor']['batchUUID'] == 'synthetic-batch'
    finally:
        executor.close()
