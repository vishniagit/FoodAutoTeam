"""Mounted platform routes require an authenticated session."""
from test_api import client


def test_new_routes_require_session(client):
    for route in ('/v3/team/maps', '/v3/sales/decisions', '/v3/new-products/radar'):
        assert client.get(route).status_code == 401
    assert client.post('/v3/packaging/preview', json={}).status_code == 401
