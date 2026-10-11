"""Mounted application contracts, including middleware and real PDF output."""
from test_api import client, login

XML = '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="p"><task id="step" name="Review"/></process></definitions>'


def test_new_routes_require_session(client):
    for route in ('/process-maps', '/dashboard-history', '/dashboard-history/compare'):
        assert client.get(route).status_code == 401
    assert client.post('/packaging-preview', json={}).status_code == 401


def test_process_map_import_replay_and_draft_with_main_app(client):
    login(client)
    request = {'title': 'Synthetic test map', 'source_note': 'Test fixture only', 'xml': XML, 'idempotency_key': 'v25-main-import'}
    response = client.post('/process-maps', json=request)
    assert response.status_code == 201
    assert response.headers['cache-control'] == 'no-store'
    result = response.json()
    assert result['version']['status'] == 'draft'
    assert result['version']['executable'] is False
    replay = client.post('/process-maps', json=request)
    assert replay.status_code == 201 and replay.json()['map']['id'] == result['map']['id']
    assert len(client.get('/process-maps').json()['items']) == 1
    login(client, 'viewer')
    assert client.get('/process-maps').status_code == 200
    assert client.post('/process-maps', json=request).status_code == 403


def test_history_scope_and_real_pdf_through_main_app(client):
    login(client)
    current = client.get('/dashboard-history/compare').json()
    assert current['history_missing_reason'] == 'no_history'
    payload = {'idempotency_key': 'v25-main-history', 'expected_source_hash': current['current']['source_hash']}
    first = client.post('/dashboard-history', json=payload)
    assert first.status_code == 200 and first.json()['replayed'] is False
    replay = client.post('/dashboard-history', json=payload)
    assert replay.status_code == 200 and replay.json()['replayed'] is True
    assert replay.json()['snapshot']['id'] == first.json()['snapshot']['id']
    assert client.get('/dashboard-history/compare').json()['history_missing_reason'] == 'history_too_recent'
    sku = client.get('/catalog').json()[0]
    food = client.get('/food-specs/' + sku['id']).json()
    request = {'sku_id': sku['id'], 'sku_version': sku['version'], 'food_version': food['version']}
    preview = client.post('/packaging-preview', json=request)
    assert preview.status_code == 200 and preview.json()['factory_approved'] is False
    pdf = client.post('/packaging-preview/pdf', json=request)
    assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF-')
    assert pdf.headers['x-packaging-status'] == 'internal-draft'
    assert pdf.headers['cache-control'] == 'no-store'
    login(client, 'viewer')
    assert client.get('/dashboard-history').json()['items'] == []
    assert client.post('/packaging-preview/pdf', json=request).status_code == 403
