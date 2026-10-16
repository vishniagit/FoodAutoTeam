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


def test_packaging_ai_configuration_and_permissions(client, monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    login(client)
    source = creative(client)
    assert client.get('/design/packaging-ai/status').json()['configured'] is False
    assert client.post('/design/packaging-ai/generate', json=request(source)).status_code == 503
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('PACKAGING_AI_TENANT_ID', 'other')
    assert client.get('/design/packaging-ai/status').json()['configured'] is False
    login(client, 'buyer')
    assert client.get('/design/packaging-ai/status').status_code == 403
    assert client.post('/design/packaging-ai/generate', json=request(source)).status_code == 403


def test_generation_saves_variants_history_and_retry_reuses_result(client, enabled, monkeypatch):
    login(client, 'designer')
    # Designers cannot create catalog items; prepare the product using the head role.
    login(client)
    source = creative(client)
    login(client, 'designer')
    calls = []
    async def generate(prompt, references, variants):
        calls.append((prompt, references, variants))
        return [provider.normalize(png().split(',', 1)[1])] * variants
    monkeypatch.setattr(provider, 'generate', generate)
    body = request(source, variants=3, packaging='box', style='premium', instructions='Зелёный фон')
    response = client.post('/design/packaging-ai/generate', json=body)
    assert response.status_code == 201, response.text
    projects = response.json()['projects']
    assert len(projects) == 3
    assert len(calls[0][1]) == 1 and calls[0][2] == 3
    assert 'Зелёный фон' in calls[0][0] and 'коробка' in calls[0][0]
    for project in projects:
        detail = client.get('/design-read/projects/' + project['id']).json()
        assert detail['status'] == 'draft' and detail['parent_links_complete']
        assert source['source_asset_id'] in detail['brief']
        image = client.get(project['image_url'].removeprefix('/api'))
        from apps.api.domains.design import png_info
        assert png_info(image.content) == (1200, 1500)
        history = client.get('/design-revisions/projects/' + project['id'] + '/page')
        assert history.status_code == 200, history.text
        assert history.json()['items'][0]['action'] == 'created'
    retry = client.post('/design/packaging-ai/generate', json=body)
    assert retry.json()['reused'] and len(calls) == 1
    assert retry.json()['projects'] == projects


def test_generation_rejects_stale_and_foreign_sources_before_provider(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    other_sku = next(row for row in client.get('/catalog').json() if row['id'] != source['sku_id'])
    other = client.post('/design/assets', json={'sku_id': other_sku['id'],
        'name': 'Другой товар', 'rights': 'Собственное фото', 'png': png()}).json()
    async def unexpected(*args):
        pytest.fail('Provider must not run for invalid sources')
    monkeypatch.setattr(provider, 'generate', unexpected)
    assert client.post('/design/packaging-ai/generate', json=request(source, sku_version=99)).status_code == 409
    assert client.post('/design/packaging-ai/generate', json=request(source,
        source_asset_ids=[other['id']])).status_code == 422
    assert client.post('/design/packaging-ai/generate', json=request(source,
        source_asset_ids=[source['source_asset_id']] * 2)).status_code == 422
    assert client.post('/design/packaging-ai/generate', json=request(source, variants=4)).status_code == 422
    app.dependency_overrides[actor] = lambda: {'id': 'other-user', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    monkeypatch.setenv('PACKAGING_AI_TENANT_ID', 'other')
    assert client.post('/design/packaging-ai/generate', json=request(source)).status_code == 404


def test_failure_rolls_back_all_variants_and_releases_slot(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    before = len(client.get('/design/assets').json())
    async def invalid(*args):
        return [png(1200, 1500), 'not-a-png']
    monkeypatch.setattr(provider, 'generate', invalid)
    assert client.post('/design/packaging-ai/generate', json=request(source, variants=2)).status_code == 422
    assert len(client.get('/design/assets').json()) == before
    assert client.get('/design/projects').json() == []
    assert not domain.active
    async def unavailable(*args):
        raise HTTPException(502, 'Provider unavailable')
    monkeypatch.setattr(provider, 'generate', unavailable)
    assert client.post('/design/packaging-ai/generate', json=request(source)).status_code == 502
    assert not domain.active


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


def test_preview_is_available_without_provider_and_matches_the_saved_generation(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    body = request(source, mode='refine', audience='Любители завтраков', palette='Белый и зелёный',
        material='Крафт', preserve='Логотип и окно', instructions='Сделать название крупнее')
    monkeypatch.delenv('OPENAI_API_KEY')
    preview_body = {key: value for key, value in body.items() if key != 'request_id'}
    preview = client.post('/design/packaging-ai/brief', json=preview_body)
    assert preview.status_code == 200, preview.text
    prompt = preview.json()['prompt']
    assert 'Доработай первое изображение' in prompt
    for text in ('Любители завтраков', 'Белый и зелёный', 'Крафт', 'Логотип и окно'):
        assert text in prompt
    assert client.get('/design/projects').json() == []
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    async def generate(actual, references, variants):
        assert actual == prompt and len(references) == 1
        return [png(1200, 1500)]
    monkeypatch.setattr(provider, 'generate', generate)
    response = client.post('/design/packaging-ai/generate', json=body)
    assert response.status_code == 201, response.text
    project = response.json()['projects'][0]
    assert prompt in client.get('/design-read/projects/' + project['id']).json()['brief']
    assert client.post('/design/packaging-ai/generate', json={**body, 'palette': 'Красный'}).status_code == 409


def test_create_without_references_and_history_survives_reopening(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    async def generate(prompt, references, variants):
        assert references == []
        return [png(1200, 1500)] * variants
    monkeypatch.setattr(provider, 'generate', generate)
    body = request(source, source_asset_ids=[], variants=3)
    preview = client.post('/design/packaging-ai/brief', json={k: v for k, v in body.items() if k != 'request_id'})
    assert preview.status_code == 200 and preview.json()['reference_count'] == 0
    assert preview.json()['warnings']
    response = client.post('/design/packaging-ai/generate', json=body)
    assert response.status_code == 201, response.text
    assert response.json()['projects'][0]['result_asset_id']
    history = client.get('/design/packaging-ai/history', params={'sku_id': source['sku_id'], 'limit': 2}).json()
    assert len(history['items']) == 2 and history['has_more'] and history['next_offset'] == 2
    next_page = client.get('/design/packaging-ai/history', params={'sku_id': source['sku_id'], 'offset': 2, 'limit': 2}).json()
    assert len(next_page['items']) == 1 and not next_page['has_more']
    assert {p['id'] for p in history['items'] + next_page['items']} == {p['id'] for p in response.json()['projects']}
    app.dependency_overrides[actor] = lambda: {'id': 'other-user', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    assert client.get('/design/packaging-ai/history', params={'sku_id': source['sku_id']}).status_code == 404


def test_refinement_requires_a_source_and_explicit_changes(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    for overrides in ({'source_asset_ids': [], 'instructions': 'Изменить фон'},
                      {'instructions': '   '}):
        body = request(source, mode='refine', **overrides)
        assert client.post('/design/packaging-ai/generate', json=body).status_code == 422
        assert client.post('/design/packaging-ai/brief', json={k: v for k, v in body.items() if k != 'request_id'}).status_code == 422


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


def test_codex_request_import_and_history_without_api_key(client, monkeypatch, tmp_path):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'codex'))
    login(client)
    source = creative(client)
    body = request(source)
    status = client.get('/design/packaging-ai/status').json()
    assert status['codex_available'] and not status['configured']
    queued = client.post('/design/packaging-ai/codex/requests', json=body)
    assert queued.status_code == 201, queued.text
    assert queued.json()['status'] == 'waiting_for_codex'
    assert queued.json()['references'][0]['id'] == source['source_asset_id']
    assert client.post('/design/packaging-ai/codex/requests', json=body).json() == queued.json()
    assert client.post('/design/packaging-ai/codex/requests', json={**body, 'palette': 'Красный'}).status_code == 409
    endpoint = '/design/packaging-ai/codex/requests/' + body['request_id']
    assert client.post(endpoint + '/complete', json={'images': [png()]}).status_code == 422
    assert client.get('/design/projects').json() == []
    result = client.post(endpoint + '/complete', json={'images': [png(1200, 1500)]})
    assert result.status_code == 201, result.text
    project = result.json()['projects'][0]
    assert 'Codex' in client.get('/design-read/projects/' + project['id']).json()['brief']
    assert client.get(endpoint).json()['status'] == 'completed'
    assert client.post(endpoint + '/complete', json={'images': [png(1200, 1500)]}).json()['reused']
    assert len(client.get('/design/packaging-ai/history', params={'sku_id': source['sku_id']}).json()['items']) == 1
    monkeypatch.setenv('DEMO_MODE', 'false')
    assert client.get(endpoint).status_code == 401


def test_codex_request_is_tenant_scoped_and_respects_write_permission(client, monkeypatch, tmp_path):
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'codex'))
    login(client)
    source = creative(client)
    body = request(source)
    assert client.post('/design/packaging-ai/codex/requests', json=body).status_code == 201
    login(client, 'buyer')
    assert client.post('/design/packaging-ai/codex/requests', json=body).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other-user', 'roles': ['head'], 'tenant_id': 'other', 'demo': True}
    assert client.get('/design/packaging-ai/codex/requests/' + body['request_id']).status_code == 404


def test_flat_artwork_specification_and_draft_package_export(client, enabled, monkeypatch):
    import io
    import json
    import zipfile
    import hashlib
    login(client)
    source = creative(client)
    body = request(source, deliverable='artwork', width_mm=150, height_mm=240,
        front_text='Для хорошего утра')
    async def generate(prompt, references, variants):
        assert 'без перспективы' in prompt and '150 × 240 мм' in prompt
        assert 'Для хорошего утра' in prompt
        return [png(1200, 1500)]
    monkeypatch.setattr(provider, 'generate', generate)
    response = client.post('/design/packaging-ai/generate', json=body)
    assert response.status_code == 201, response.text
    project = response.json()['projects'][0]
    endpoint = '/design/packaging-ai/projects/' + project['id'] + '/package'
    export = client.get(endpoint)
    assert export.status_code == 200 and export.headers['content-type'] == 'application/zip'
    with zipfile.ZipFile(io.BytesIO(export.content)) as archive:
        assert set(archive.namelist()) == {'design.png', 'brief.txt', 'manifest.json', 'README.txt'}
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['layout'] == {'deliverable': 'artwork', 'width_mm': 150, 'height_mm': 240}
        assert manifest['print_ready'] is False
        assert manifest['image']['sha256'] == hashlib.sha256(archive.read('design.png')).hexdigest()
        assert 'Для хорошего утра' in archive.read('brief.txt').decode()
    assert client.post('/design/packaging-ai/brief', json={k: v for k, v in {**body, 'width_mm': 10}.items() if k != 'request_id'}).status_code == 422
    app.dependency_overrides[actor] = lambda: {'id': 'other-user', 'roles': ['head'], 'tenant_id': 'other', 'demo': True}
    assert client.get(endpoint).status_code == 404


def test_codex_pending_requests_restore_and_deduplicate_after_reload(client, monkeypatch, tmp_path):
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'codex'))
    login(client)
    source = creative(client)
    body = request(source)
    first = client.post('/design/packaging-ai/codex/requests', json=body).json()
    second = client.post('/design/packaging-ai/codex/requests', json={**body, 'request_id': str(uuid.uuid4())}).json()
    assert first['request_id'] == second['request_id']
    items = client.get('/design/packaging-ai/codex/requests', params={'sku_id': source['sku_id']}).json()['items']
    assert len(items) == 1 and items[0]['status'] == 'waiting_for_codex'
    from sqlalchemy.orm import Session
    from apps.api.models import SKU
    with Session(app.state.engine) as db:
        row = db.get(SKU, source['sku_id'])
        row.version += 1
        db.commit()
    state = client.get('/design/packaging-ai/codex/requests/' + first['request_id']).json()
    assert state['status'] == 'needs_update'
    assert client.post('/design/packaging-ai/codex/requests/' + first['request_id'] + '/complete', json={'images': [png(1200, 1500)]}).status_code == 409
    assert client.get('/design/projects').json() == []


def test_product_card_create_refine_history_and_export(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    calls = []
    async def generate(prompt, references, variants):
        calls.append((prompt, references))
        return [provider.normalize(png().split(',', 1)[1])] * variants
    monkeypatch.setattr(provider, 'generate', generate)
    body = request(source, deliverable='product_card', card_kind='features', front_text='Хрустящий завтрак')
    preview = client.post('/design/packaging-ai/brief', json={k:v for k,v in body.items() if k!='request_id'})
    assert preview.status_code == 200, preview.text
    assert 'инфографика' in preview.json()['prompt'] and 'Не разрабатывай новую упаковку' in preview.json()['prompt']
    created = client.post('/design/packaging-ai/generate', json=body)
    assert created.status_code == 201, created.text
    first = created.json()['projects'][0]
    assert first['deliverable']=='product_card' and first['card_kind']=='features'
    original = client.get(first['image_url'].removeprefix('/api')).content
    params={'sku_id':source['sku_id'], 'kind':'product_card'}
    assert len(client.get('/design/packaging-ai/history',params=params).json()['items'])==1
    assert not client.get('/design/packaging-ai/history',params={'sku_id':source['sku_id']}).json()['items']
    refined=client.post('/design/packaging-ai/generate',json=request(source,deliverable='product_card',card_kind='features',mode='refine',source_asset_ids=[first['result_asset_id']],instructions='Сделай фон светлее'))
    assert refined.status_code==201,refined.text
    assert refined.json()['projects'][0]['id']!=first['id']
    assert 'Сохрани сам товар' in calls[1][0] and 'Сделай фон светлее' in calls[1][0]
    assert client.get(first['image_url'].removeprefix('/api')).content==original
    assert len(client.get('/design/packaging-ai/history',params=params).json()['items'])==2
    assert client.post('/design/packaging-ai/generate',json=body).json()['reused']
    assert len(calls)==2
    exported=client.get('/design/packaging-ai/projects/'+first['id']+'/package')
    assert 'product-card.zip' in exported.headers['content-disposition']


def test_product_card_codex_completion_is_idempotent(client,monkeypatch,tmp_path):
    monkeypatch.setenv('PACKAGING_CODEX_DIR',str(tmp_path/'codex'))
    login(client);source=creative(client)
    body=request(source,deliverable='product_card')
    queued=client.post('/design/packaging-ai/codex/requests',json=body)
    assert queued.status_code==201,queued.text
    assert queued.json()['deliverable']=='product_card'
    endpoint='/design/packaging-ai/codex/requests/'+body['request_id']
    first=client.post(endpoint+'/complete',json={'images':[png(1200,1500)]})
    assert first.status_code==201,first.text
    assert client.post(endpoint+'/complete',json={'images':[png(1200,1500)]}).json()['reused']
    assert client.get(endpoint).json()['status']=='completed'


def test_custom_prompt_replaces_the_generated_one(client, enabled, monkeypatch):
    login(client)
    source = creative(client)
    body = {key: value for key, value in request(source, deliverable='product_card').items() if key != 'request_id'}
    generated = client.post('/design/packaging-ai/brief', json=body).json()['prompt']
    assert 'карточки товара' in generated
    edited = client.post('/design/packaging-ai/brief', json={**body, 'custom_prompt': '  Мой промт  '}).json()['prompt']
    assert edited == 'Мой промт\n'
    prompts = []
    async def generate(prompt, references, variants):
        prompts.append(prompt)
        return [provider.normalize(png().split(',', 1)[1])]
    monkeypatch.setattr(provider, 'generate', generate)
    assert client.post('/design/packaging-ai/generate', json={**request(source), 'custom_prompt': 'Мой промт'}).status_code == 201
    assert prompts == ['Мой промт\n']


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
    assert client.get('/design/packaging-ai/status').json()['codex_autorun']
    queued = client.post('/design/packaging-ai/codex/requests', json=body).json()
    assert started == [body['request_id']] and queued['run']['state'] == 'running'
    # A repeated click with the same settings reuses the running request.
    again = client.post('/design/packaging-ai/codex/requests', json={**body, 'request_id': str(uuid.uuid4())}).json()
    assert again['request_id'] == body['request_id'] and len(started) == 1
    codex_runner.write_run('demo', body['request_id'], {'state': 'failed', 'pid': None, 'error': 'Нет изображений'})
    endpoint = '/design/packaging-ai/codex/requests/' + body['request_id']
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
