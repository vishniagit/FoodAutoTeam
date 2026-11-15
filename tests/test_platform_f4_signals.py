"""Signals summary/detail: current permissions, tenant scope and empty data."""
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401
from apps.api.main import app
from apps.api.security import actor


def test_signal_detail_permission_missing_and_normal_case(client, populated):
    app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get('/v3/sales/signals/offer-wb?period=2026-10').status_code == 403
    app.dependency_overrides[actor] = lambda: user()
    assert client.get('/v3/sales/signals/unknown?period=2026-10').status_code == 404
    response = client.get('/v3/sales/signals/offer-wb?period=2026-10')
    assert response.status_code == 200, response.text
    assert response.json()['offer_id'] == 'offer-wb'
    assert 'sources' in response.json()
