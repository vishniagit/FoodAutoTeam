import base64
import hashlib
import io
import os
import asyncio
from uuid import uuid4

import pytest
import httpx
from fastapi import HTTPException
from PIL import Image
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from apps.api.local_account_models import LocalAccount
from apps.api.models import SKU
from apps.api.services import brand_card, codex_runner, codex_design
from apps.api.services.local_auth import hash_password, identity
from apps.api.workspace_models import DesignAsset
from apps.api.workspace_v2_models import WorkspaceProductDetail
from apps.api.domains.packaging_ai import GenerationInput, fingerprint
from test_api import client, login
from test_crm_design import creative, png

PHOTO = 'https://basket-01.wbbasket.ru/vol1/part1/1/images/big/1.webp'


def personal(client, roles=None, tenant='demo'):
    with Session(client.app.state.engine) as db:
        row = LocalAccount(tenant_id=tenant, login='synthetic-owner', roles=roles or ['admin'],
                           password_hash=hash_password('Synthetic-password-123'))
        db.add(row); db.commit(); user = identity(row)
    result = client.post('/auth/local/login', json={'login': 'synthetic-owner', 'password': 'Synthetic-password-123'})
    assert result.status_code == 200, result.text
    return user


def source_card(client):
    source = creative(client)
    with Session(client.app.state.engine) as db:
        sku = db.get(SKU, source['sku_id']); sku.brand = 'SLIM TEAM'
        db.add(WorkspaceProductDetail(tenant_id='demo', sku_id=sku.id, photo_url=PHOTO))
        db.commit()
    return source


def test_personal_administrator_queues_and_completes_without_demo_session(client, monkeypatch, tmp_path):
    user = personal(client)
    source = creative(client)
    monkeypatch.setenv('DEMO_MODE', 'false')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'requests'))
    monkeypatch.setattr(codex_runner, 'enabled', lambda: True)
    starts = []
    def start(tenant, request_id, user):
        starts.append(user)
        codex_runner.write_run(tenant, request_id, {'state': 'running', 'pid': os.getpid()})
    monkeypatch.setattr(codex_runner, 'start', start)
    status = client.get('/v3/packaging/ai/status').json()
    assert status['codex_available'] and status['codex_autorun'] and not status['configured']
    body = {'request_id': str(uuid4()), 'sku_id': source['sku_id'], 'sku_version': 1,
            'source_asset_ids': [source['source_asset_id']], 'deliverable': 'product_card', 'instructions': 'Светлый фон'}
    queued = client.post('/v3/packaging/ai/codex/requests', json=body)
    assert queued.status_code == 201, queued.text
    assert len(starts) == 1 and starts[0]['id'].startswith('local:') and not starts[0]['demo']
    from uuid import UUID
    from apps.api.domains.packaging_ai import CodexResult, codex_complete

    with Session(client.app.state.engine) as db:
        result = codex_complete(UUID(body['request_id']), CodexResult(images=[png(1200, 1500)]), user, db)
        assert len(result['projects']) == 1
    assert client.get('/v3/packaging/ai/codex/requests/' + body['request_id']).json()['status'] == 'completed'
    with Session(client.app.state.engine) as db:
        db.get(LocalAccount, starts[0]['id'][6:]).roles = ['viewer']; db.commit()
    assert client.get('/v3/packaging/ai/status').status_code == 403


@pytest.mark.parametrize('roles,tenant', [(['head'], 'demo'), (['admin'], 'other')])
def test_personal_bridge_does_not_expand_to_other_roles_or_tenants(client, roles, tenant):
    personal(client, roles, tenant)
    result = client.get('/v3/packaging/ai/status')
    assert result.status_code == 200 and not result.json()['codex_available']
    result = client.post('/v3/packaging/ai/codex/requests', json={
        'request_id': str(uuid4()), 'sku_id': 'synthetic', 'sku_version': 1})
    assert result.status_code == 403


def test_logo_prompt_requires_reference_and_survives_custom_prompt(client):
    login(client); source = source_card(client)
    body = {'sku_id': source['sku_id'], 'sku_version': 1, 'deliverable': 'product_card',
            'instructions': 'Белый фон', 'custom_prompt': 'Мой промпт', 'keep_brand_logo': True}
    assert client.post('/v3/packaging/ai/brief', json=body).status_code == 422
    result = client.post('/v3/packaging/ai/brief', json={**body, 'source_asset_ids': [source['source_asset_id']]})
    assert result.status_code == 200, result.text
    assert result.json()['prompt'].startswith('Мой промпт\n')
    assert 'логотип SLIM TEAM с первого' in result.json()['prompt']
    with Session(client.app.state.engine) as db:
        db.get(SKU, source['sku_id']).brand = 'Other'; db.commit()
    assert client.post('/v3/packaging/ai/brief', json={**body, 'source_asset_ids': [source['source_asset_id']]}).status_code == 422


def test_old_request_fingerprints_remain_valid():
    body = GenerationInput(request_id=uuid4(), sku_id='synthetic', sku_version=1)
    before = body.model_dump(exclude={'request_id', 'keep_brand_logo'})
    before.pop('card_kind')
    import json
    old_hash = hashlib.sha256(json.dumps(before, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert fingerprint(body) == old_hash
    assert fingerprint(body.model_copy(update={'keep_brand_logo': True})) != old_hash


@pytest.mark.parametrize('url', ['http://basket-01.wbbasket.ru/a', 'https://localhost/a', 'https://127.0.0.1/a',
    'https://wbbasket.ru.evil.example/a', 'https://wbbasket.ru@evil.example/a', 'https://basket-01.wbbasket.ru:8443/a',
    'https://basket-01.wbbasket.ru:bad/a', 'https://basket-01.wbbasket.ru/a#fragment', 'https://basket-01.wbbasket.ru/a\n'])
def test_base_card_rejects_untrusted_download_addresses(url):
    assert brand_card.safe_photo(url) is None


@pytest.mark.parametrize('format', ['PNG', 'JPEG', 'WEBP'])
def test_catalog_image_formats_are_normalized_for_reference(format):
    output = io.BytesIO(); Image.new('RGB', (80, 120), 'white').save(output, format=format)
    result = brand_card.png_card(output.getvalue())
    from apps.api.domains.design import decode_png
    _, width, height = decode_png(result)
    assert (width, height) == (80, 120)


@pytest.mark.parametrize('status,content_type,data,expected', [(302, 'image/png', b'', 502),
    (200, 'text/html', b'<html>', 422), (200, 'image/png', b'x' * 20, 422)])
def test_catalog_download_blocks_redirects_wrong_type_and_oversized_data(monkeypatch, status, content_type, data, expected):
    original = httpx.AsyncClient; calls = []
    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(status, headers={'Content-Type': content_type, 'Location': 'http://127.0.0.1/private'}, content=data)
    monkeypatch.setattr(brand_card, 'MAX_BYTES', 10)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    with pytest.raises(HTTPException) as error: asyncio.run(brand_card.download(PHOTO))
    assert error.value.status_code == expected and calls == [PHOTO]


def test_deactivated_personal_account_cannot_run_queued_generation(client, monkeypatch, tmp_path):
    user = personal(client); source = creative(client)
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'requests'))
    body = GenerationInput(request_id=uuid4(), sku_id=source['sku_id'], sku_version=1)
    codex_design.create('demo', body.request_id, {'request_id': str(body.request_id), 'input': body.model_dump(mode='json'),
        'fingerprint': fingerprint(body), 'prompt': 'Synthetic request', 'references': []})
    codex_runner.write_run('demo', body.request_id, {'state': 'queued', 'pid': os.getpid(), 'user': user})
    with Session(client.app.state.engine) as db:
        db.get(LocalAccount, user['id'][6:]).active = False; db.commit()
    def generate(*args): pytest.fail('A deactivated account must never start generation')
    monkeypatch.setattr(codex_runner, 'generate', generate)
    codex_runner.main('demo', str(body.request_id))
    assert codex_runner.state('demo', body.request_id)['state'] == 'failed'
