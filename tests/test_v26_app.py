from test_api import client, login
from test_sku_matrix import xlsx, row, MAPPING


def test_mounted_xlsx_preview_is_readonly_and_apply_replays_without_duplicate(client):
    login(client)
    before = client.get('/catalog').json()
    encoded = xlsx([row(code='V26-SYNTHETIC')])
    inspected = client.post('/sku-matrix/inspect', json={'xlsx_base64': encoded})
    assert inspected.status_code == 200 and inspected.json()['sheets'] == ['Матрица']
    body = {'xlsx_base64': encoded, 'sheet_name': 'Матрица', 'mapping': MAPPING, 'links': []}
    preview = client.post('/sku-matrix/preview', json=body)
    assert preview.status_code == 200
    assert preview.headers['cache-control'] == 'no-store'
    assert client.get('/catalog').json() == before
    report = preview.json()
    apply = {**body, 'source_sha256': report['source_sha256'], 'catalog_hash': report['catalog_hash'],
             'selections': [{'row': 2, 'mode': 'create', 'reason': 'Synthetic main application test'}],
             'idempotency_key': 'v26-main-xlsx'}
    first = client.post('/sku-matrix/apply', json=apply)
    assert first.status_code == 200 and first.json()['created'] == 1
    replay = client.post('/sku-matrix/apply', json=apply)
    assert replay.status_code == 200 and replay.json()['unchanged'] is True
    assert len(client.get('/catalog').json()) == len(before)+1
    login(client, 'viewer')
    assert client.post('/sku-matrix/inspect', json={'xlsx_base64': encoded}).status_code == 403


def test_mounted_digest_defaults_remain_disabled_and_schedule_is_versioned(client):
    login(client)
    defaults = client.get('/team-digests/policies')
    assert defaults.status_code == 200 and defaults.headers['cache-control'] == 'no-store'
    policy = next(item for item in defaults.json()['items'] if item['role'] == 'head')
    assert policy['version'] == 0 and policy['enabled'] is False
    assert client.get('/team-digests/deliveries').json()['items'] == []
    body = {key:value for key,value in policy.items() if key not in {'id','role','role_name'}}
    configured = client.put('/team-digests/policies/head', json=body)
    assert configured.status_code == 200 and configured.json()['version'] == 1
    assert client.put('/team-digests/policies/head', json=body).status_code == 409
    run = client.post('/team-digests/run/head', json={'version': 1})
    assert run.status_code == 200 and run.json()['disabled'] is True and run.json()['created'] == 0
    login(client, 'viewer')
    assert {item['role'] for item in client.get('/team-digests/policies').json()['items']} == {'viewer'}
    assert client.post('/team-digests/run/head', json={'version': 1}).status_code == 403
