"""F6a UI projection regressions. Isolated SQLite and forbidden network."""
import pytest
from apps.api.main import app
from apps.api.security import actor, PERMISSIONS
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401


def test_attention_reason_is_exact_and_cursor_binds_it(client, populated, monkeypatch):
    from apps.api.services import attention_v2
    monkeypatch.setattr(attention_v2, 'flags', lambda *_: {
        'sku': [{'key': 'cost'}], 'empty': [{'key': 'data'}],
    })
    broad = client.get('/v3/products?attention=true').json()
    assert broad['total'] == 2
    first = client.get('/v3/products?attention=true&limit=1').json()
    assert first['next_cursor']
    assert client.get('/v3/products', params={'attention': True, 'attention_reason': 'cost', 'cursor': first['next_cursor'], 'limit': 1}).status_code == 422
    cost = client.get('/v3/products?attention_reason=cost').json()
    assert [row['id'] for row in cost['items']] == ['sku']
    data = client.get('/v3/products?attention_reason=data').json()
    assert [row['id'] for row in data['items']] == ['empty']
    assert client.get('/v3/products?attention_reason=unknown').json()['total'] == 0


def test_attention_empty_validation_and_rights(client, monkeypatch):
    assert client.get('/v3/products?attention_reason=cost').json()['items'] == []
    assert client.get('/v3/products', params={'attention_reason': 'x' * 65}).status_code == 422
    app.dependency_overrides[actor] = lambda: user('viewer')
    monkeypatch.setitem(PERMISSIONS, 'viewer', PERMISSIONS['viewer'] - {'catalog.read'})
    assert client.get('/v3/products?attention_reason=cost').status_code == 403


def test_pricing_right_reveals_prices_but_keeps_financial_measures_private(client, populated):
    path = '/v3/sales/prices?period=2026-10&provider=wb'
    head = client.get(path).json()['items']
    assert head and head[0]['price']['value'] is not None
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    response = client.get(path)
    assert response.status_code == 200, response.text
    manager = response.json()['items']
    assert [row['price'] for row in manager] == [row['price'] for row in head]
    assert [row['buyer_price'] for row in manager] == [row['buyer_price'] for row in head]
    assert [row['index'] for row in manager] == [row['index'] for row in head]
    assert manager[0]['action_context'] == head[0]['action_context']
    assert not any(key in response.text for key in ('unit_cost', 'margin', 'profit'))
    overview = client.get('/v3/sales/overview?period=2026-10').json()
    assert overview['current']['revenue']['value'] is None


@pytest.mark.parametrize('role,status', [('marketplace_manager', 200), ('designer', 403)])
def test_pricing_endpoint_keeps_role_boundary(client, role, status):
    app.dependency_overrides[actor] = lambda: user(role)
    response = client.get('/v3/sales/prices?period=2026-10')
    assert response.status_code == status
    if status == 200:
        assert response.json()['items'] == []
