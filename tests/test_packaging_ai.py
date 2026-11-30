import uuid

import httpx
import pytest
from fastapi import HTTPException

from apps.api.domains import packaging_ai as domain
from apps.api.services import packaging_ai as provider
from apps.api.domains.design import decode_png
from apps.api.main import app
from apps.api.security import actor
from test_api import client, login
from test_crm_design import creative, png


def request(source, **values):
    return {'request_id': str(uuid.uuid4()), 'sku_id': source['sku_id'], 'sku_version': 1,
        'source_asset_ids': [source['source_asset_id']], **values}


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('PACKAGING_AI_TENANT_ID', 'demo')


def test_normalization_validates_images_and_produces_studio_dimensions():
    assert decode_png(provider.normalize(png().split(',', 1)[1]))[1:] == (1200, 1500)
    with pytest.raises(ValueError):
        provider.normalize('a' * 11200001)


def test_provider_uses_reference_edit_endpoint_and_hides_credentials(monkeypatch):
    import asyncio
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('PACKAGING_AI_MODEL', 'gpt-image-1.5')
    original = httpx.AsyncClient
    captured = []
    def handle(req):
        captured.append(req)
        return httpx.Response(200, json={'data': [{'b64_json': png().split(',', 1)[1]}]})
    monkeypatch.setattr(provider.httpx, 'AsyncClient', lambda **kwargs: original(
        transport=httpx.MockTransport(handle), **kwargs))
    output = asyncio.run(provider.generate('Дизайн коробки', [b'reference-image'], 1))
    assert decode_png(output[0])[1:] == (1200, 1500)
    req = captured[0]
    assert str(req.url) == 'https://api.openai.com/v1/images/edits'
    assert req.headers['authorization'] == 'Bearer test-key'
    assert b'reference-image' in req.content and b'gpt-image-1.5' in req.content


def test_provider_generates_without_an_image_using_json(monkeypatch):
    import asyncio
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    original = httpx.AsyncClient
    captured = []
    def handle(req):
        captured.append(req)
        return httpx.Response(200, json={'data': [{'b64_json': png().split(',', 1)[1]}]})
    monkeypatch.setattr(provider.httpx, 'AsyncClient', lambda **kwargs: original(
        transport=httpx.MockTransport(handle), **kwargs))
    assert len(asyncio.run(provider.generate('Новый дизайн', [], 1))) == 1
    assert str(captured[0].url) == 'https://api.openai.com/v1/images/generations'
    import json
    assert json.loads(captured[0].content)['n'] == 1


def test_codex_request_is_tenant_scoped_and_respects_write_permission(client, monkeypatch, tmp_path):
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'codex'))
    login(client)
    source = creative(client)
    body = request(source)
    assert client.post('/v3/packaging/ai/codex/requests', json=body).status_code == 201
    login(client, 'buyer')
    assert client.post('/v3/packaging/ai/codex/requests', json=body).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other-user', 'roles': ['head'], 'tenant_id': 'other', 'demo': True}
    assert client.get(f'/v3/packaging/ai/codex/requests/{body['request_id']}').status_code == 404


def test_product_card_codex_completion_is_idempotent(client,monkeypatch,tmp_path):
    monkeypatch.setenv('PACKAGING_CODEX_DIR',str(tmp_path/'codex'))
    login(client);source=creative(client)
    body=request(source,deliverable='product_card')
    queued=client.post('/v3/packaging/ai/codex/requests',json=body)
    assert queued.status_code==201,queued.text
    assert queued.json()['deliverable']=='product_card'
    endpoint='/v3/packaging/ai/codex/requests/'+body['request_id']
    from apps.api.domains.packaging_ai import CodexResult, codex_complete
    from apps.api.main import app
    from sqlalchemy.orm import Session

    actor = {'id': 'demo:head', 'tenant_id': 'demo', 'roles': ['head'], 'demo': True}
    result = CodexResult(images=[png(1200, 1500)])
    with Session(app.state.engine) as db:
        assert len(codex_complete(uuid.UUID(body['request_id']), result, actor, db)['projects']) == 1
        assert codex_complete(uuid.UUID(body['request_id']), result, actor, db)['reused']
    assert client.get(endpoint).json()['status']=='completed'


def test_codex_request_starts_headless_run_and_retries_failure(client, monkeypatch, tmp_path):
    import os
    from apps.api.services import codex_runner
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'codex'))
    monkeypatch.setattr(codex_runner, 'enabled', lambda: True)
    started = []
    def start(tenant, request_id, user):
        started.append(request_id)
        codex_runner.write_run(tenant, request_id, {'state': 'running', 'pid': os.getpid(), 'started_at': 1})
    monkeypatch.setattr(codex_runner, 'start', start)
    login(client)
    source = creative(client)
    body = request(source)
    assert client.get('/v3/packaging/ai/status').json()['codex_autorun']
    queued = client.post('/v3/packaging/ai/codex/requests', json=body).json()
    assert started == [body['request_id']] and queued['run']['state'] == 'running'
    # A repeated click with the same settings reuses the running request.
    again = client.post('/v3/packaging/ai/codex/requests', json={**body, 'request_id': str(uuid.uuid4())}).json()
    assert again['request_id'] == body['request_id'] and len(started) == 1
    codex_runner.write_run('demo', body['request_id'], {'state': 'failed', 'pid': None, 'error': 'Нет изображений'})
    endpoint = '/v3/packaging/ai/codex/requests/' + body['request_id']
    assert client.get(endpoint).json()['run'] == {'state': 'failed', 'error': 'Нет изображений', 'started_at': None, 'finished_at': None}
    assert client.post(endpoint + '/run').json()['run']['state'] == 'running'
    assert len(started) == 2
    login(client, 'buyer')
    assert client.post(endpoint + '/run').status_code == 403


def test_codex_runner_collects_generated_images(monkeypatch, tmp_path):
    from apps.api.services import codex_runner
    home = tmp_path / 'home'
    home.mkdir()
    fake = tmp_path / 'codex'
    fake.write_text('#!/bin/sh\n'
        'cat > "$CODEX_HOME/prompt.txt"\n'
        'echo "$@" > "$CODEX_HOME/args.txt"\n'
        'mkdir -p "$CODEX_HOME/generated_images/t1"\n'
        'printf one > "$CODEX_HOME/generated_images/t1/a.png"\n'
        'echo \'{"type":"thread.started","thread_id":"t1"}\'\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PACKAGING_CODEX_BIN', str(fake))
    monkeypatch.setenv('CODEX_HOME', str(home))
    work = tmp_path / 'work'
    work.mkdir()
    assert codex_runner.generate({'prompt': 'Банка мёда', 'input': {'variants': 1}}, [b'ref'], work) == [b'one']
    assert 'Банка мёда' in (home / 'prompt.txt').read_text()
    assert '--image=' + str(work / 'reference-1.png') in (home / 'args.txt').read_text()
    with pytest.raises(RuntimeError, match='1 из 2'):
        codex_runner.generate({'prompt': 'x', 'input': {'variants': 2}}, [], work)


def test_codex_workspace_uses_configured_private_directory(monkeypatch, tmp_path):
    from apps.api.services import codex_runner
    folder = tmp_path / 'private-workers'
    monkeypatch.setenv('PACKAGING_CODEX_TMPDIR', str(folder))
    with codex_runner.temporary_workspace() as work:
        from pathlib import Path
        path = Path(work)
        assert path.parent == folder
        assert path.is_dir()
    assert not path.exists()
