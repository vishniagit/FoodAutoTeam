import json
import httpx
import pytest
from apps.api.connectors.autopilot import MarketplaceExecutor, ExecutionError


@pytest.fixture(autouse=True)
def synthetic_keys(monkeypatch):
    monkeypatch.setenv('WB_API_TOKEN', 'synthetic-secret')
    monkeypatch.setenv('OZON_CLIENT_ID', 'synthetic-id')
    monkeypatch.setenv('OZON_API_KEY', 'synthetic-secret')


def test_promotion_is_a_separate_authority_and_prevents_repricing():
    calls = []
    def handle(request):
        calls.append(request.method)
        return httpx.Response(200, json={'items': [{'offer_id': 'p', 'price': {'price': '100', 'marketing_seller_price': '90'}}]})
    client = MarketplaceExecutor('ozon', 'price', 'test', transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ExecutionError, match='promotion_controls_price'):
            client.preflight({'offer_id': 'p', 'before': '100', 'price': '110'})
    finally:
        client.close()
    assert calls == ['POST']  # Ozon's read endpoint is POST; no import was made.


def test_marketplace_rate_limit_is_preserved_without_a_transport_retry():
    calls = []
    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(429, headers={'Retry-After': '7201'})
    client = MarketplaceExecutor('wb', 'price', 'test', transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ExecutionError) as error:
            client.preflight({'external_sku': '42', 'before': '100', 'price': '110', 'discount': '0'})
        assert error.value.retry_after == 7201
    finally:
        client.close()
    assert len(calls) == 1


def test_write_server_error_is_uncertain_and_never_retried():
    calls = []
    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(503, text='private upstream details')
    client = MarketplaceExecutor('wb', 'price', 'test', transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ExecutionError) as error:
            client.submit({'external_sku': '42', 'price': '110', 'discount': '0'}, {})
        assert error.value.uncertain and 'private' not in str(error.value)
    finally:
        client.close()
    assert len(calls) == 1


def test_http_success_with_item_errors_does_not_complete_the_change():
    client = MarketplaceExecutor('ozon', 'price', 'test', transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={'result': [{'offer_id': 'p', 'updated': False, 'errors': [{'message': 'private'}]}]})))
    try:
        with pytest.raises(ExecutionError, match='source_rejected'):
            client.submit({'offer_id': 'p', 'price': '110'}, {})
    finally:
        client.close()


def test_content_update_preserves_characteristics_dimensions_and_sizes():
    body = []
    def handle(request):
        body.append(json.loads(request.content))
        return httpx.Response(200, json={'error': False})
    card = {'nmID': 42, 'vendorCode': 'SKU', 'brand': 'Brand', 'title': 'Old', 'description': 'Old description',
            'characteristics': [{'id': 1, 'value': ['value']}], 'dimensions': {'width': 20},
            'sizes': [{'chrtID': 5, 'skus': ['123']}], 'photos': [{'big': 'https://images.example/p.png'}]}
    client = MarketplaceExecutor('wb', 'content', 'test', transport=httpx.MockTransport(handle))
    try:
        client.submit({'title': 'Approved title', 'description': 'Approved description'}, {'card': card})
    finally:
        client.close()
    assert body[0][0]['characteristics'] == card['characteristics']
    assert body[0][0]['sizes'] == card['sizes'] and body[0][0]['dimensions'] == card['dimensions']
    assert body[0][0]['title'] == 'Approved title'
    assert card['title'] == 'Old'


def test_redirect_cannot_forward_credentials_to_another_host():
    hosts = []
    def handle(request):
        hosts.append(request.url.host)
        return httpx.Response(302, headers={'Location': 'https://untrusted.example/'})
    client = MarketplaceExecutor('wb', 'price', 'test', transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ExecutionError, match='source_rejected'):
            client.price({'external_sku': '42'})
    finally:
        client.close()
    assert hosts == ['discounts-prices-api.wildberries.ru']


def test_reconciliation_executor_cannot_submit_when_server_writes_are_disabled(monkeypatch):
    monkeypatch.delenv('AUTOPILOT_LIVE_WRITES', raising=False)
    client = MarketplaceExecutor('wb', 'price', 'test', read_only=True)
    try:
        with pytest.raises(ExecutionError, match='executor_read_only'):
            client.submit({}, {})
    finally:
        client.close()
