import asyncio
import json
from datetime import date
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from apps.api.models import Audit, SKU, now
from apps.api.mp_action_models import MPCategory, MPAttribute, MPAttributeValue, MPAction
from apps.api.marketplace_work_models import MarketplaceJob, MarketplacePage, MarketplaceOffer
from apps.api.ai_models import AIRouteConfig
from apps.api.services import ai_jobs, mp_action_worker
from apps.api.services.ai_codex import CodexProvider
from apps.api.connectors import codex_cli
from conftest import form

READS = ['/products', '/categories?provider=wb', '/categories/missing?provider=wb', '/queue']


@pytest.mark.parametrize('provider,maximum', [('wb', 60), ('ozon', 500), ('ym', 256)])
def test_native_catalog_text_limits(seeded, provider, maximum):
    from apps.api.services import mp_catalog
    with Session(seeded.app.state.engine) as db:
        key = 'title' if provider == 'wb' else 'name'
        outcome = mp_catalog.validate_card(provider, '900001', {key: 'x'*(maximum+1)}, db=db, tenant='test')
        assert any(key in e for e in outcome['errors'])


def test_queue_includes_existing_tasks_and_respects_task_role(seeded):
    from apps.api.models import Task
    with Session(seeded.app.state.engine) as db:
        for role in ('designer', 'marketplace_manager'):
            db.add(Task(id='task-'+role, tenant_id='test', source='v2.content', object_ref='orphan:'+role,
                title='Карточка '+role, role=role, status='todo', due_at=now()))
        db.commit()
    seeded.app.state.user['roles'] = ['designer']
    items = seeded.get('/v3/factory/queue').json()['items']
    assert [i['task_id'] for i in items] == ['task-designer']


def test_running_fixture_can_never_open_a_transport(seeded, monkeypatch):
    draft = seeded.post('/v3/factory/products/sku/validate', json=form()).json()['draft']
    action = seeded.post('/v3/actions', json=draft).json()['items'][0]
    with Session(seeded.app.state.engine) as db:
        row = db.get(MPAction, action['id']); row.status = 'running'; db.commit()
        monkeypatch.setattr(mp_action_worker, 'enabled', lambda *_: True)
        def forbidden(*a, **k): raise AssertionError('Fixture must never run live')
        assert mp_action_worker.step(db, 'wb', executor_factory=forbidden) == 'failed'


def test_verified_wb_creation_queues_photos_once_and_requires_new_human_confirmation(seeded):
    from apps.api.services.platform_factory import media_followup
    draft = seeded.post('/v3/factory/products/sku/validate', json=form()).json()['draft']
    action = seeded.post('/v3/actions', json=draft).json()['items'][0]
    with Session(seeded.app.state.engine) as db:
        row = db.get(MPAction, action['id'])
        # Native source is simulated; no transport is ever instantiated.
        row.payload = {**row.payload, 'factory': {**row.payload['factory'], 'source': 'marketplace'}}
        row.status = 'done'
        media_followup(db, row, {'exists': True, 'card': {'nmID': 123, 'photos': []}})
        child_id = row.response['media_action_id']
        child = db.get(MPAction, child_id)
        assert child.kind == 'card_media' and child.status == 'draft' and child.confirmed_by is None
        assert child.payload['external_sku'] == '123'
        assert child.payload['media'] == [draft['payload']['factory']['form']['photos'][0]['url']]
        assert child.payload['before'] == {'media': []}
        assert child.preview['validation_errors'] == []
        assert db.scalar(select(Audit).where(Audit.action == 'factory.media_queued'))
        media_followup(db, row, {'exists': True, 'card': {'nmID': 123, 'photos': []}})
        assert len(list(db.scalars(select(MPAction)))) == 2
        # No hidden commit: rolling back also removes the child and its audit.
        db.rollback()
        assert db.get(MPAction, child_id) is None


def test_fixture_or_revoked_author_never_creates_a_media_followup(seeded):
    from apps.api.services.platform_factory import media_followup
    draft = seeded.post('/v3/factory/products/sku/validate', json=form()).json()['draft']
    action = seeded.post('/v3/actions', json=draft).json()['items'][0]
    with Session(seeded.app.state.engine) as db:
        row = db.get(MPAction, action['id'])
        media_followup(db, row, {'exists': True, 'card': {'nmID': 123, 'photos': []}})
        assert 'media_action_id' not in row.response
        row.payload = {**row.payload, 'factory': {**row.payload['factory'], 'source': 'marketplace'}}
        seeded.app.state.user['roles'] = ['viewer']
        media_followup(db, row, {'exists': True, 'card': {'nmID': 123, 'photos': []}})
        assert 'media_action_id' not in row.response and row.response['media_followup_reason']
        assert len(list(db.scalars(select(MPAction)))) == 1


def test_worker_verification_creates_media_draft_in_same_transaction(seeded, monkeypatch):
    from datetime import timedelta
    draft = seeded.post('/v3/factory/products/sku/validate', json=form()).json()['draft']
    action = seeded.post('/v3/actions', json=draft).json()['items'][0]
    class Adapter:
        def read_current(self): return {'exists': True, 'card': {'nmID': 123, 'photos': []}}
        def needs_price_read(self): return False
        def verify(self, after): return True
    class Executor:
        def close(self): pass
    monkeypatch.setattr(mp_action_worker, 'enabled', lambda *_: True)
    monkeypatch.setattr(mp_action_worker, 'action_type', lambda *_: Adapter())
    with Session(seeded.app.state.engine) as db:
        row = db.get(MPAction, action['id'])
        row.payload = {**row.payload, 'factory': {**row.payload['factory'], 'source': 'marketplace'}}
        row.status = 'running'; row.response = {'phase': 'verify', 'deadline': (now()+timedelta(hours=1)).isoformat()}
        db.commit()
        outcome = mp_action_worker.step(db, 'wb', executor_factory=lambda *_: Executor())
        assert outcome == 'done', (row.error, row.response)
        db.expire_all()
        parent = db.get(MPAction, action['id'])
        assert db.get(MPAction, parent.response['media_action_id']).status == 'draft'


@pytest.mark.parametrize('path', READS)
@pytest.mark.parametrize('role,expected', [('designer', 200), ('head', 200), ('marketplace_manager', 200), ('viewer', 403), ('finance', 403)])
def test_read_access_empty_and_anonymous(client, path, role, expected):
    client.app.state.user['roles'] = [role]
    assert client.get('/v3/factory'+path).status_code == expected
    client.app.state.user = None
    assert client.get('/v3/factory'+path).status_code == 401


def test_missing_catalog_is_incomplete_and_tenant_scoped(seeded):
    response = seeded.get('/v3/factory/categories/missing?provider=wb').json()
    assert response['complete'] is False and response['reason']
    assert seeded.post('/v3/factory/products/sku/validate', json=form(category_id='missing')).json()['valid'] is False
    seeded.app.state.user['tenant_id'] = 'other'
    assert seeded.get('/v3/factory/products').json()['items'] == []
    assert seeded.get('/v3/factory/products/sku').status_code == 404
    assert seeded.get('/v3/factory/categories?provider=wb').json()['items'] == []
    assert seeded.get('/v3/factory/categories/900001?provider=wb').json()['complete'] is False



def test_category_load_queues_characteristics_and_lists_only_leaves(seeded, monkeypatch):
    monkeypatch.delenv('MP_CATALOG_SYNC_ENABLED', raising=False)
    with Session(seeded.app.state.engine) as db:
        db.add(MPCategory(tenant_id='test', provider='ozon', external_id='10', name='Напитки', data={'source': 'marketplace'}))
        db.add(MPCategory(tenant_id='test', provider='ozon', external_id='10:11', parent_id='10', name='Чай',
                          data={'source': 'marketplace', 'description_category_id': 10, 'type_id': 11}))
        db.commit()
    ids = [r['id'] for r in seeded.get('/v3/factory/categories?provider=ozon').json()['items']]
    assert '10:11' in ids and '10' not in ids  # Ozon takes cards only in a product type
    detail = seeded.get('/v3/factory/categories/10:11?provider=ozon').json()
    assert detail['complete'] is False and detail['loading'] is False and detail['can_load'] is False
    assert seeded.post('/v3/factory/categories/10:11/load?provider=ozon').status_code == 409
    monkeypatch.setenv('MP_CATALOG_SYNC_ENABLED', 'true')
    assert seeded.get('/v3/factory/categories/10:11?provider=ozon').json()['can_load'] is True
    # A test dictionary is never replaced by a request to the marketplace.
    assert seeded.get('/v3/factory/categories/900001?provider=wb').json()['can_load'] is False
    response = seeded.post('/v3/factory/categories/10:11/load?provider=ozon')
    assert response.status_code == 202
    body = response.json()
    assert body['loading'] is True and body['can_load'] is False and 'загружаются' in body['reason']
    assert seeded.post('/v3/factory/categories/10:11/load?provider=ozon').status_code == 202
    assert seeded.post('/v3/factory/categories/nope/load?provider=ozon').status_code == 404
    with Session(seeded.app.state.engine) as db:
        row = db.scalar(select(MPCategory).where(MPCategory.provider == 'ozon', MPCategory.external_id == '10:11'))
        assert row.data['refresh_requested'] and row.data['values_requested']
        assert db.scalar(select(Audit).where(Audit.action == 'mp_catalog.requested'))
        # A refused request shows its reason and is offered again an hour later.
        row.data = {**row.data, 'refresh_requested': False, 'values_requested': False,
                    'attributes_reason': 'Площадка не отдала справочник', 'failed_at': now().isoformat()}
        db.commit()
    detail = seeded.get('/v3/factory/categories/10:11?provider=ozon').json()
    assert detail['reason'] == 'Площадка не отдала справочник' and detail['can_load'] is False

@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
def test_create_validate_confirm_and_forced_fixture_dry_run(seeded, monkeypatch, provider):
    seeded.app.state.user.update(id='designer', roles=['designer'])
    checked = seeded.post('/v3/factory/products/sku/validate', json=form(provider))
    assert checked.status_code == 200, checked.text
    v = checked.json(); assert v['valid'], v['errors']
    assert v['complete'] and v['source'] == 'fixture' and v['draft']['kind'] == 'card_create'
    created = seeded.post('/v3/actions', json=v['draft']); assert created.status_code == 201, created.text
    action = created.json()['items'][0]; assert not action['preview']['validation_errors']
    assert seeded.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1}).status_code == 403
    seeded.app.state.user.update(id='manager', roles=['marketplace_manager'])
    assert seeded.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1}).status_code == 200
    monkeypatch.setattr(mp_action_worker, 'enabled', lambda *_: True)
    def forbidden(*a, **k): raise AssertionError('Fixture actions must never construct a network executor')
    with Session(seeded.app.state.engine) as db:
        assert mp_action_worker.step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
        assert db.get(MPAction, action['id']).response['external_requests'] == 0
        assert db.scalar(select(Audit).where(Audit.action == 'mp_action.dry_run_ok'))
    assert any(i['status'] == 'dry_run_ok' for i in seeded.get('/v3/factory/queue').json()['items'])


@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
@pytest.mark.parametrize('field,value', [('title', ''), ('description', ''), ('brand', ''), ('photos', []), ('title', 'x'*600)])
def test_required_content_fields(seeded, provider, field, value):
    v = seeded.post('/v3/factory/products/sku/validate', json=form(provider, **{field: value})).json()
    assert not v['valid'] and any(e['field'] == field for e in v['errors'])


@pytest.mark.parametrize('provider,value', [('ozon', '999'), ('ym', '999'), ('wb', 'NaN'), ('wb', 'abc')])
def test_dictionary_and_numeric_errors_are_at_field(seeded, provider, value):
    data = form(provider); data['attributes']['9002'] = value
    response = seeded.post('/v3/factory/products/sku/validate', json=data)
    assert response.status_code == 200
    assert any(e['field'] == 'attributes.9002' for e in response.json()['errors'])


@pytest.mark.parametrize('photo', [{'url': 'http://example.test/a.jpg'}, {'url': 'https://example.test/a.jpg', 'width': 10, 'height': 10}, {'url': 'https://example.test/a.jpg', 'bytes': 50000000}])
def test_photo_url_dimensions_and_weight(seeded, photo):
    v = seeded.post('/v3/factory/products/sku/validate', json=form(photos=[photo])).json()
    assert not v['valid'] and any(e['field'] == 'photos' for e in v['errors'])


def test_unknown_photo_metadata_is_warning_not_claim_of_compliance(seeded):
    v = seeded.post('/v3/factory/products/sku/validate', json=form(photos=[{'url': 'https://example.test/a.jpg'}])).json()
    assert v['valid'] and any('нет данных' in w for w in v['warnings'])


def test_catalog_rechecked_on_action_creation_and_confirmation(seeded):
    draft = seeded.post('/v3/factory/products/sku/validate', json=form()).json()['draft']
    draft['payload']['card']['variants'][0]['title'] = 'Подмена'
    action = seeded.post('/v3/actions', json=draft).json()['items'][0]
    assert action['preview']['validation_errors']
    assert seeded.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1}).status_code == 422
    draft = seeded.post('/v3/factory/products/sku/validate', json=form()).json()['draft']
    action = seeded.post('/v3/actions', json=draft).json()['items'][0]
    with Session(seeded.app.state.engine) as db:
        row = db.scalar(select(MPCategory).where(MPCategory.provider == 'wb')); row.attributes_loaded = False; db.commit()
    assert seeded.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1}).status_code == 422


def seed_snapshot(client, provider, raw):
    with Session(client.app.state.engine) as db:
        db.add(MarketplaceOffer(tenant_id='test', account_id=provider, external_sku='123', article='P10a-1', name='Гранола', sku_id='sku'))
        db.add(MarketplaceJob(id='job-'+provider, tenant_id='test', account_id=provider, stream_id='catalog-'+provider,
            kind='catalog', since=date.today(), until=date.today(), status='done', next_attempt_at=now()))
        db.add(MarketplacePage(tenant_id='test', job_id='job-'+provider, number=1, request_cursor={}, next_cursor={}, payload=raw, payload_hash='fixture'))
        db.commit()


def test_update_wb_preserves_untouched_native_fields_and_media_action(seeded):
    raw = {'nmID': 123, 'subjectID': 900001, 'title': 'Гранола с миндалём', 'description': 'Старое описание', 'brand': 'Slim Team', 'vendorCode': 'P10a-1',
        'dimensions': {'length': 10, 'width': 20, 'height': 30, 'weightBrutto': .15}, 'sizes': [{'techSize': '0', 'skus': ['1234567890123']}],
        'characteristics': [{'id': 9001, 'value': ['Миндаль', 'Хлопья']}, {'id': 9002, 'value': [100]}, {'id': 42, 'value': ['Оставить']}],
        'photos': [{'big': 'https://example.test/old.jpg'}]}
    seed_snapshot(seeded, 'wb', [raw])
    product = seeded.get('/v3/factory/products/sku').json(); before = product['listings'][0]['form']
    assert before['category_id'] == '900001'
    data = {**before, 'description': 'Новое описание', 'photos': [{'url': 'https://example.test/new.jpg'}]}
    v = seeded.post('/v3/factory/products/sku/validate', json=data).json()
    assert v['valid'], v['errors']
    assert v['draft']['payload']['card']['sizes'] == raw['sizes']
    assert v['draft']['payload']['card']['characteristics'] == raw['characteristics']
    assert v['media_draft']['kind'] == 'card_media'
    action = seeded.post('/v3/actions', json=v['media_draft']).json()['items'][0]
    assert action['preview']['validation_errors'] == []
    assert seeded.post('/v3/factory/products/sku/validate', json=form()).json()['valid'] is False


def test_unknown_snapshot_does_not_become_create_or_empty_update(seeded):
    with Session(seeded.app.state.engine) as db:
        db.add(MarketplaceOffer(tenant_id='test', account_id='wb', external_sku='123', article='P10a-1', name='Гранола', sku_id='sku')); db.commit()
    for data in [form(), form(mode='update', external_id='123')]:
        v = seeded.post('/v3/factory/products/sku/validate', json=data).json()
        assert not v['valid'] and any(e['field'] == 'mode' for e in v['errors'])


@pytest.mark.parametrize('code', ['content', 'category'])
def test_ai_disabled_empty_foreign_and_permissions(seeded, code):
    path = '/v3/factory/products/sku/'+code
    body = {'provider': 'wb', 'category_id': '900001', 'request_key': 'P10a-test-001'}
    assert seeded.post(path, json=body).status_code == 409
    seeded.app.state.user['roles'] = ['viewer']
    assert seeded.post(path, json=body).status_code == 403
    assert seeded.get('/v3/factory/jobs/unknown').status_code == 403


@pytest.mark.parametrize('code,invalid', [('content', False), ('content', True), ('category', False), ('category', True)])
def test_ai_mock_codex_validates_dictionary_and_personal_acl(seeded, monkeypatch, code, invalid):
    task = 'card_'+code
    with Session(seeded.app.state.engine) as db:
        db.add(AIRouteConfig(tenant_id='test', task_code=task, data_class='internal', provider='codex', model='codex', region='foreign', enabled=True, timeout_seconds=10, retries=0)); db.commit()
    reply = {'title': 'Гранола с миндалём', 'description': 'Хрустящий завтрак с миндалём', 'attributes': {'9002': '999' if invalid else '9003'}, 'missing': []} if code == 'content' else {'category_id': '999' if invalid else '900001', 'reason': 'Подходит продукту'}
    async def complete(*a, **k): return json.dumps(reply, ensure_ascii=False), {}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    body = {'provider': 'ozon', 'category_id': '900001', 'request_key': 'P10a-test-ai-001'}
    response = seeded.post('/v3/factory/products/sku/'+code, json=body)
    assert response.status_code == 202, response.text
    job = response.json()
    sessions = sessionmaker(bind=seeded.app.state.engine)
    with sessions() as db: assert ai_jobs.claim(db) == job['id']
    asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job['id']))
    outcome = seeded.get('/v3/factory/jobs/'+job['id']).json()
    assert outcome['status'] == ('failed' if invalid else 'done'), outcome
    if invalid: assert outcome['result'] is None
    seeded.app.state.user['id'] = 'someone-else'
    assert seeded.get('/v3/factory/jobs/'+job['id']).status_code == 404


def test_endpoints_registered_in_openapi():
    from apps.api.main import app
    schema = app.openapi()
    assert all('/v3/factory'+path in schema['paths'] for path in ['/products', '/categories', '/queue', '/products/{sku}', '/products/{sku}/validate', '/products/{sku}/content', '/products/{sku}/category', '/jobs/{job_id}'])
