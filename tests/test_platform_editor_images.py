"""G12: isolated SQLite, no real runner or external calls."""
import base64
import os
import socket
import subprocess
import time
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from test_platform_editor import setup, png  # noqa: F401 - shared SQLite fixture
from apps.api.models import Base, Audit, SKU
from apps.api.ai_models import AIMonthLedger, AIBudget
from apps.api.workspace_models import Employee, DesignProject
from apps.api.services import codex_runner, codex_design
from apps.api.domains import packaging_ai


@pytest.fixture
def studio(setup, monkeypatch):
    client, engine, user = setup
    Base.metadata.create_all(engine, tables=[AIMonthLedger.__table__])
    monkeypatch.setenv('PLATFORM_MODE', 'true')
    monkeypatch.setenv('PACKAGING_CODEX_TENANT_ID', 'one')
    monkeypatch.setenv('DATABASE_URL', str(engine.url))
    monkeypatch.setattr(codex_runner, 'enabled', lambda: True)
    def forbidden(*args, **kwargs): raise AssertionError('G12 tests must not invoke external I/O')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    starts = []
    def start(tenant, identity, actor):
        starts.append(identity)
        codex_runner.write_run(tenant, identity, {'state': 'queued', 'pid': os.getpid(), 'user': dict(actor), 'started_at': time.time()})
    monkeypatch.setattr(codex_runner, 'start', start)
    def generate(value, refs, work):
        assert value.get('platform_editor') is True
        assert value['input']['deliverable'] == 'product_card'
        return [base64.b64decode(png(1200, 1500).split(',')[1])]
    monkeypatch.setattr(codex_runner, 'generate', generate)
    return client, engine, user, starts


def body(**changes):
    return {'sku_id': 'sku-one', 'mode': 'create', 'prompt': 'Товар на белом фоне', 'card_kind': 'hero',
            'keep_logo': False, 'idempotency_key': str(uuid4()), **changes}


def post(client, payload=None):
    response = client.post('/v3/editor/images', json=payload or body())
    assert response.status_code == 202, response.text
    return response.json()


@pytest.mark.parametrize('role,read,write', [('head', 200, 202), ('designer', 200, 202),
    ('product_manager', 200, 202), ('marketplace_manager', 200, 403), ('viewer', 403, 403), ('finance', 403, 403)])
def test_permissions_every_route(studio, role, read, write):
    c, _, user, _ = studio
    job = post(c)
    user['roles'] = [role]
    assert c.get('/v3/editor/images/status').status_code == read
    assert c.get('/v3/editor/images/history?sku_id=sku-one').status_code == read
    assert c.get('/v3/editor/images/' + job['id']).status_code == read
    assert c.post('/v3/editor/images', json=body()).status_code == write
    assert c.post('/v3/editor/images/' + job['id'] + '/save').status_code == (409 if write == 202 else 403)
    if read == 200:
        assert c.get('/v3/editor/images/status').json()['can_write'] == (write == 202)


def test_empty_foreign_product_and_source(studio):
    c, _, user, starts = studio
    empty = c.get('/v3/editor/images/history?sku_id=sku-one')
    assert empty.status_code == 200 and empty.json()['items'] == [] and empty.json()['reason']
    assert empty.headers['cache-control'] == 'no-store'
    assert c.get('/v3/editor/images/history?sku_id=sku-two').status_code == 404
    assert c.post('/v3/editor/images', json=body(sku_id='sku-two')).status_code == 404
    assert c.post('/v3/editor/images', json=body(mode='edit', source_asset_id='missing')).status_code == 404
    user['tenant_id'] = 'two'
    source = c.post('/v3/editor/assets', json={'sku_id': 'sku-two', 'name': 'Фото', 'rights': 'Наше фото', 'image': png(128, 128)}).json()
    user['tenant_id'] = 'one'
    assert c.post('/v3/editor/images', json=body(mode='edit', source_asset_id=source['id'])).status_code == 404
    assert not starts
    job = post(c)
    user['tenant_id'] = 'two'
    assert c.get('/v3/editor/images/' + job['id']).status_code == 404
    assert c.post('/v3/editor/images/' + job['id'] + '/save').status_code == 404


def test_idempotency_conflict_runner_off_and_budget(studio, monkeypatch):
    c, engine, _, starts = studio
    payload = body()
    job = post(c, payload)
    assert post(c, payload)['id'] == job['id'] and len(starts) == 1
    assert c.post('/v3/editor/images', json={**payload, 'prompt': 'Другое задание'}).status_code == 409
    monkeypatch.setattr(codex_runner, 'enabled', lambda: False)
    assert post(c, payload)['id'] == job['id']  # Lost response can be recovered even with the runner offline.
    response = c.post('/v3/editor/images', json=body())
    assert response.status_code == 503 and 'выключен' in response.json()['detail']
    assert c.get('/v3/editor/images/status').json()['runner_ready'] is False
    monkeypatch.setattr(codex_runner, 'enabled', lambda: True)
    with Session(engine) as db:
        db.scalar(select(AIBudget).where(AIBudget.scope == 'tenant')).monthly_limit_units = 0
        db.commit()
    response = c.post('/v3/editor/images', json=body())
    assert response.status_code == 409 and 'бюджет' in response.json()['detail']
    assert len(starts) == 1


def test_complete_save_history_media_and_audit(studio):
    c, engine, user, starts = studio
    payload = body()
    job = post(c, payload)
    assert job['status'] == 'queued' and job['image_url'] is None
    assert c.get('/v3/editor/images/history?sku_id=sku-one').json()['items'][0]['id'] == job['id']
    codex_runner.main(user['tenant_id'], job['id'])
    finished = c.get('/v3/editor/images/' + job['id']).json()
    assert finished['status'] == 'done' and finished['asset_id']
    assert c.get(finished['image_url'].removeprefix('/api')).headers['content-type'] == 'image/png'
    assert c.get('/v3/editor/media/sku-one').json() == []
    for _ in range(2):
        saved = c.post('/v3/editor/images/' + job['id'] + '/save')
        assert saved.status_code == 200, saved.text
        assert saved.json()['id'] == finished['asset_id']
    assert c.get('/v3/editor/media/sku-one').json()[0]['id'] == finished['asset_id']
    assert c.get('/v3/editor/images/history?sku_id=sku-one').json()['items'][0]['id'] == job['id']
    assert post(c, payload)['id'] == job['id'] and len(starts) == 1
    # History remains usable after old request manifests are archived.
    (codex_design.directory('one') / (job['id'] + '.json')).unlink()
    assert c.get('/v3/editor/images/' + job['id']).json()['status'] == 'done'
    assert c.post('/v3/editor/images/' + job['id'] + '/save').status_code == 200
    user['roles'] = ['marketplace_manager']
    assert c.get('/v3/editor/images/history?sku_id=sku-one').json()['items'][0]['image_url']
    assert c.get(finished['image_url'].removeprefix('/api')).status_code == 200
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'editor.image_saved')) == 1
        assert db.scalar(select(func.count()).select_from(DesignProject)) == 1


def test_edit_logo_validation_and_failed_runner(studio, monkeypatch):
    c, engine, user, _ = studio
    assert c.post('/v3/editor/images', json=body(mode='edit')).status_code == 422
    assert c.post('/v3/editor/images', json=body(prompt='   ')).status_code == 422
    source = c.post('/v3/editor/assets', json={'sku_id': 'sku-one', 'name': 'Фото', 'rights': 'Наше фото', 'image': png(128, 128)}).json()
    assert c.post('/v3/editor/images', json=body(keep_logo=True, source_asset_id=source['id'])).status_code == 422
    with Session(engine) as db:
        db.get(SKU, 'sku-one').brand = 'SLIM TEAM'
        db.commit()
    job = post(c, body(mode='edit', keep_logo=True, source_asset_id=source['id']))
    manifest = codex_design.read('one', job['id'])
    assert manifest['input']['mode'] == 'refine' and manifest['input']['source_asset_ids'] == [source['id']]
    assert 'логотип SLIM TEAM' in manifest['prompt'] and 'Отредактируй первое изображение' in manifest['prompt']
    def failed(*args): raise RuntimeError('Лимит генератора исчерпан. Повторите позже.')
    monkeypatch.setattr(codex_runner, 'generate', failed)
    with pytest.raises(RuntimeError): codex_runner.main(user['tenant_id'], job['id'])
    error = c.get('/v3/editor/images/' + job['id']).json()
    assert error['status'] == 'failed' and 'Лимит' in error['error']


def test_worker_rechecks_current_rights_and_tenant(studio):
    c, engine, user, _ = studio
    job = post(c)
    with Session(engine) as db:
        db.scalar(select(Employee)).active = False
        db.commit()
    codex_runner.main(user['tenant_id'], job['id'])
    assert c.get('/v3/editor/images/' + job['id']).json()['status'] == 'failed'
    with pytest.raises(HTTPException) as denied:
        packaging_ai.codex_request_allowed({**user, 'roles': ['marketplace_manager']}, {'platform_editor': True})
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        packaging_ai.codex_request_allowed({**user, 'tenant_id': 'two'}, {'platform_editor': True})
    assert denied.value.status_code == 403


def test_openapi_contract(studio):
    c, _, _, _ = studio
    paths = c.get('/openapi.json').json()['paths']
    for path, method in [('status', 'get'), ('history', 'get'), ('{job_id}', 'get'), ('{job_id}/save', 'post')]:
        assert paths['/v3/editor/images/' + path][method]['responses']['200']
    assert paths['/v3/editor/images']['post']['responses']['202']


def test_e26_tenant_wide_history_queue_and_saved(studio):
    """E26: without sku_id the history is the gallery across products, with product, time, prompt and save state."""
    c, engine, user, _ = studio
    with Session(engine) as db:
        db.add(SKU(id='sku-extra', tenant_id='one', code='EXTRA', name='Ещё продукт', category='Еда', brand='', price=0, cost=0, stock=0))
        db.commit()
    empty = c.get('/v3/editor/images/history')
    assert empty.status_code == 200 and empty.json()['items'] == [] and empty.json()['reason']
    first = post(c, body(prompt='Товар крупно на светлом фоне', card_kind='features'))
    second = post(c, body(sku_id='sku-extra'))
    queue = c.get('/v3/editor/images/history').json()['items']
    assert [job['id'] for job in queue] == [first['id'], second['id']]  # Oldest first: queue positions.
    assert queue[0]['status'] == 'queued' and queue[0]['created_at'] and queue[0]['sku_name'] == 'Тестовый продукт'
    assert queue[0]['card_kind'] == 'features' and queue[0]['prompt'] == 'Товар крупно на светлом фоне'
    codex_runner.main(user['tenant_id'], first['id'])
    items = c.get('/v3/editor/images/history?limit=12').json()['items']
    assert items[0]['id'] == second['id'] and items[0]['status'] == 'queued'
    done = items[1]
    assert done['id'] == first['id'] and done['status'] == 'done' and done['sku_code'] == 'one'
    assert done['saved'] is False and done['card_kind'] == 'features' and done['created_at']
    assert c.post('/v3/editor/images/' + first['id'] + '/save').status_code == 200
    assert c.get('/v3/editor/images/history').json()['items'][1]['saved'] is True
    assert c.get('/v3/editor/images/' + first['id']).json()['saved'] is True
    scoped = c.get('/v3/editor/images/history?sku_id=sku-extra').json()['items']
    assert [job['id'] for job in scoped] == [second['id']]
    assert c.get('/v3/editor/images/history?limit=25').status_code == 422
    user['tenant_id'] = 'two'
    assert c.get('/v3/editor/images/history').json()['items'] == []
