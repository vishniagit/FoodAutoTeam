"""P18 HTTP acceptance: isolated SQLite, outbound sockets always forbidden."""
import base64
from datetime import date, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.models import Audit, SKU, now
from apps.api.security import actor, PERMISSIONS
from apps.api.workspace_models import Employee, Supplier, PurchaseOrder, ImportBatch, OutboxEvent
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceStream, MarketplaceJob
from apps.api.knowledge_models import KnowledgeVersion
from apps.api.queue_models import QueueDelivery
from apps.api.services import telegram_report_bot as bot, telegram_report_settings as config
from test_platform_api_core import client, engine, offline, user  # noqa: F401
from test_onec_stock import REPORT


@pytest.fixture(autouse=True)
def safe_environment(monkeypatch, tmp_path):
    for key in ('AUTOPILOT_LIVE_WRITES', 'AUTOPILOT_LIVE_KINDS', 'MP_CATALOG_SYNC_ENABLED', 'TELEGRAM_BOT_TOKEN', 'TELEGRAM_REPORT_CHAT_IDS'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('TELEGRAM_REPORT_SECRET_ENV_FILE', str(tmp_path/'missing'))
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED', 'false')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'pa1')


def role(client, value='head', tenant='pa1'):
    client.app.dependency_overrides[actor] = lambda: user(value, tenant)


def denied(client):
    def missing():
        raise HTTPException(401, 'Вход необходим')
    client.app.dependency_overrides[actor] = missing


def employee(engine):
    with Session(engine) as db:
        db.add(Employee(tenant_id='pa1', subject='person', name='Тестовый сотрудник', roles=['head', 'admin'], active=True))
        db.commit()


READS = [
    ('/settings/streams', 'integrations.read'), ('/settings/local-streams', 'integrations.read'),
    ('/settings/local-streams/templates', 'integrations.read'), ('/settings/reprocess-requests', 'integrations.read'),
    ('/settings/local-stream-accounts', 'integrations.read'),
    ('/settings/queues', 'audit.read'), ('/settings/request-metrics', 'audit.read'),
    ('/settings/telegram', 'team.write'), ('/settings/telegram/presets', 'team.write'),
    ('/settings/telegram/history', 'team.write'), ('/settings/telegram/bot', 'team.write'),
    ('/team/knowledge/roles', 'team.write'), ('/team/knowledge/manage', 'team.write'),
    ('/settings/ai/admin', 'admin'), ('/settings/ai/tasks', 'notifications.read'),
    ('/settings/ai/global', 'notifications.read'),
    ('/settings/ai/prompts', 'admin'), ('/settings/ai/prompts/tasks', 'admin'),
    ('/quick-create/expense-options', 'finance.read'),
]


@pytest.mark.parametrize('path,permission', READS)
def test_reads_empty_role_matrix_and_auth(client, engine, path, permission):
    employee(engine)
    for value in ('head', 'admin', 'marketplace_manager', 'designer', 'viewer'):
        role(client, value)
        response = client.get('/v3'+path)
        allowed = value == 'admin' if permission == 'admin' else permission in PERMISSIONS[value]
        assert response.status_code == (200 if allowed else 403), (value, path, response.text)
        if allowed:
            assert response.headers['cache-control'] == 'no-store'
    denied(client)
    assert client.get('/v3'+path).status_code == 401


def article(**extra):
    return {'code': 'p18_article', 'title': 'Правило приёмки', 'owner': 'Тестовая команда', 'source_ref': 'Решение команды',
            'effective_from': date.today().isoformat(), 'review_on': (date.today()+timedelta(days=30)).isoformat(),
            'access_roles': ['head'], 'sections': [{'key': 'main', 'title': 'Проверка', 'text': 'Проверить документы партии'}], **extra}


def test_knowledge_versions_acl_search_archiving_and_atomic_audit(client, engine):
    response = client.post('/v3/team/knowledge', json=article())
    assert response.status_code == 201, response.text
    first = response.json()
    identity, old = first['document']['id'], first['content']['id']
    body = article(access_roles=['head', 'designer'], title='Новая версия правила')
    body.pop('code')
    edited = client.post(f'/v3/team/knowledge/{identity}/versions', json={**body, 'version': 1})
    assert edited.status_code == 201, edited.text
    assert client.post(f'/v3/team/knowledge/{identity}/versions', json={**body, 'version': 1}).status_code == 409
    role(client, 'designer')
    assert client.get(f'/v3/team/knowledge/{identity}').json()['data']['content']['revision'] == 2
    history = client.get(f'/v3/team/knowledge/{identity}/versions').json()
    assert len(history) == 1 and history[0]['revision'] == 2
    assert client.get(f'/v3/team/knowledge/{identity}/versions/{old}').status_code == 404
    assert client.post('/v3/team/knowledge', json=article()).status_code == 403
    assert client.get('/v3/search?q=Новая').json()['items'][0]['kind'] == 'knowledge'
    role(client, 'head', 'other')
    assert client.get(f'/v3/team/knowledge/{identity}/versions').status_code == 404
    assert client.get(f'/v3/team/knowledge/manage/{identity}').status_code == 404
    role(client)
    assert client.get(f'/v3/team/knowledge/manage/{identity}').json()['content']['revision'] == 2
    assert client.patch(f'/v3/team/knowledge/{identity}/archive', json={'version': 2, 'archived': True}).status_code == 200
    assert not client.get('/v3/team/knowledge').json()['data']['items']
    with Session(engine) as db:
        assert len(list(db.scalars(select(KnowledgeVersion)))) == 2
        assert set(db.scalars(select(Audit.action))) == {'knowledge.created', 'knowledge.version_appended', 'knowledge.archive_changed'}


def test_marketplace_configuration_capture_is_queue_only_and_redacts_secrets(client, engine, monkeypatch):
    from apps.api.domains import marketplace_work as api
    monkeypatch.setattr(api, 'configured', lambda _: True)
    monkeypatch.setattr(api.work, 'stream_configured', lambda *_: True)  # MS3: per-stream check (Ozon Performance keys)
    monkeypatch.setattr(api.work, 'account_key', lambda _: 'one')
    with Session(engine) as db:
        db.add(MarketplaceAccount(id='wb', tenant_id='pa1', provider='wb', account_key='one', label='WB', secret_ref='SECRET-REFERENCE'))
        db.add(MarketplaceStream(id='stream', tenant_id='pa1', account_id='wb', kind='stocks', interval_minutes=1440, error='Bearer SECRET-API-KEY'))
        db.commit()
    response = client.get('/v3/settings/streams')
    assert response.status_code == 200
    assert 'SECRET' not in response.text and 'Bearer' not in response.text and 'secret_ref' not in response.text
    saved = client.put('/v3/settings/streams/stream', json={'version': 1, 'enabled': False, 'interval_minutes': 1440})
    assert saved.status_code == 200, saved.text
    assert client.put('/v3/settings/streams/stream', json={'version': 1, 'enabled': False, 'interval_minutes': 1440}).status_code == 409
    assert client.put('/v3/settings/streams/stream', json={'version': 2, 'enabled': False, 'interval_minutes': 1440, 'token': 'synthetic'}).status_code == 422
    request = {'kind': 'stocks', 'since': date.today().isoformat(), 'until': date.today().isoformat()}
    response = client.post('/v3/settings/accounts/wb/capture', json=request)
    assert response.status_code == 202, response.text
    assert response.json()['status'] == 'queued'
    assert 'progress' not in response.json() and 'results' not in response.json()
    with Session(engine) as db:
        job = db.scalar(select(MarketplaceJob))
        assert job.status == 'queued' and job.attempts == 0 and job.pages == 0
        assert {'marketplace.capture_requested', 'marketplace.stream_configured'} <= set(db.scalars(select(Audit.action)))
    role(client, 'designer')
    assert client.put('/v3/settings/streams/stream', json={'version': 2, 'enabled': False, 'interval_minutes': 1440}).status_code == 403
    assert client.post('/v3/settings/accounts/wb/capture', json=request).status_code == 403
    role(client, 'head', 'other')
    assert client.post('/v3/settings/accounts/wb/capture', json=request).status_code == 403


def test_local_account_options_never_return_secret_references_or_scopes(client, engine):
    from apps.api.workspace_models import IntegrationAccount
    with Session(engine) as db:
        db.add(IntegrationAccount(tenant_id='pa1', system='wb', name='Кабинет для потока', secret_ref='PRIVATE-REFERENCE', scopes=['PRIVATE-SCOPE'], status='active'))
        db.commit()
    response = client.get('/v3/settings/local-stream-accounts')
    assert response.status_code == 200
    assert set(response.json()[0]) == {'id', 'system', 'name', 'status'}
    assert 'PRIVATE' not in response.text
    role(client, 'head', 'other')
    assert client.get('/v3/settings/local-stream-accounts').json() == []


def test_local_streams_checkpoint_reprocess_and_cancellation(client, engine):
    body = {'template_key': 'local.catalog', 'account_scope': 'local', 'name': 'Импорт каталога', 'import_stream': 'catalog:csv', 'active': True, 'interval_minutes': 1440}
    response = client.post('/v3/settings/local-streams', json=body)
    assert response.status_code == 201, response.text
    identity = response.json()['id']
    assert client.put(f'/v3/settings/local-streams/{identity}', json={**body, 'version': 1, 'interval_minutes': 60}).status_code == 200
    with Session(engine) as db:
        db.add(ImportBatch(id='batch', tenant_id='pa1', stream=body['import_stream'], source_key='test', payload_hash='a'*64, payload={}, row_count=1))
        db.commit()
    assert len(client.get(f'/v3/settings/local-streams/{identity}/batches').json()) == 1
    checkpoint = {'version': 0, 'cursor_kind': 'page', 'cursor_value': '1', 'declared_as_of': (now()-timedelta(minutes=1)).isoformat(), 'source_ref': 'Проверен импорт'}
    assert client.put(f'/v3/settings/local-streams/{identity}/checkpoint', json=checkpoint).status_code == 200
    assert client.put(f'/v3/settings/local-streams/{identity}/checkpoint', json=checkpoint).status_code == 409
    assert len(client.get(f'/v3/settings/local-streams/{identity}/checkpoints').json()) == 1
    request = {'version': 2, 'batch_id': 'batch', 'reason': 'Перечитать каталог', 'idempotency_key': 'p18-reprocess'}
    response = client.post(f'/v3/settings/local-streams/{identity}/reprocess', json=request)
    assert response.status_code == 201, response.text
    identity = response.json()['id']
    assert client.post(f'/v3/settings/local-streams/{response.json()["stream_id"]}/reprocess', json=request).json()['id'] == identity
    assert client.patch(f'/v3/settings/reprocess-requests/{identity}', json={'version': 1, 'action': 'verify', 'evidence_batch_id': 'batch'}).status_code == 409
    assert client.patch(f'/v3/settings/reprocess-requests/{identity}', json={'version': 1, 'action': 'cancel'}).json()['status'] == 'cancelled'
    assert client.get('/v3/settings/reprocess-requests').json()[0]['status'] == 'cancelled'


def warehouse_body(**extra):
    return {'filename': 'onec.txt', 'content_base64': base64.b64encode(REPORT.encode()).decode(), **extra}


def test_onec_preview_apply_unmatched_history_and_stale_preview(client, engine):
    with Session(engine) as db:
        db.add(SKU(id='sku', tenant_id='pa1', code='1201003133', name='Лимонад', category='Еда', cost=1, price=2, stock=3))
        db.commit()
    preview = client.post('/v3/supply/warehouse/file', json=warehouse_body())
    assert preview.status_code == 200, preview.text
    value = preview.json()
    assert value['matched'] == 1 and len(value['unmatched']) == 2
    with Session(engine) as db:
        assert db.get(SKU, 'sku').stock == 3
        assert not list(db.scalars(select(Audit)))
    assert client.post('/v3/supply/warehouse/file', json=warehouse_body(dry_run=False)).status_code == 409
    with Session(engine) as db:
        db.get(SKU, 'sku').stock = 4
        db.commit()
    assert client.post('/v3/supply/warehouse/file', json=warehouse_body(dry_run=False, preview_hash=value['preview_hash'])).status_code == 409
    value = client.post('/v3/supply/warehouse/file', json=warehouse_body()).json()
    applied = client.post('/v3/supply/warehouse/file', json=warehouse_body(dry_run=False, preview_hash=value['preview_hash']))
    assert applied.status_code == 200, applied.text
    overview = client.get('/v3/supply/warehouse').json()['data']
    assert len(overview['history']) == 1 and len(overview['products']) == 3
    with Session(engine) as db:
        assert db.get(SKU, 'sku').stock == 11509
        assert list(db.scalars(select(Audit.action))) == ['warehouse.stock_loaded']
    role(client, 'marketplace_manager')
    assert client.post('/v3/supply/warehouse/file', json=warehouse_body()).status_code == 403
    role(client)
    assert client.post('/v3/supply/warehouse/file', json={'content_base64': '??'}).status_code == 422


def test_telegram_link_on_fake_bot_preview_and_settings_do_not_send(client, engine, monkeypatch):
    from test_telegram_report_bot import message
    from test_telegram_report_settings import sales
    from apps.api.services import telegram_report as tg
    employee(engine)
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED', 'true')
    monkeypatch.setattr(config, 'secret_values', lambda: {'TELEGRAM_BOT_TOKEN': '123456:'+('s'*35), 'TELEGRAM_REPORT_CHAT_IDS': '42'})
    monkeypatch.setattr(tg.money_v2, 'sales', lambda db, user, since, until: sales(db, {**user, 'tenant_id': 'one'}, since, until))
    response = client.post('/v3/settings/telegram/bot/link')
    assert response.status_code == 200, response.text
    link = response.json()
    update = message(1, link['command'], date=now())
    # handle_update returns reply drafts; no Telegram sender is called.
    assert bot.handle_update(engine, 'pa1', update)
    assert client.get('/v3/settings/telegram/bot').json()['linked']
    assert '123456:' not in client.get('/v3/settings/telegram').text
    settings = client.get('/v3/settings/telegram').json()
    options = settings['settings']
    options['enabled'] = False
    response = client.post('/v3/settings/telegram/preview', json={'settings': options, 'version': 0, 'until': (date.today()-timedelta(days=1)).isoformat()})
    assert response.status_code == 200, response.text
    assert response.json()['external_messages_sent'] == 0 and response.json()['ai_calls'] == 0
    response = client.put('/v3/settings/telegram', json={**options, 'version': 0, 'request_key': str(uuid4())})
    assert response.status_code == 200, response.text
    target = settings['connection']['destinations'][0]['key']
    response = client.put('/v3/settings/telegram', json={**options, 'enabled': True, 'targets': [target], 'version': 1, 'request_key': str(uuid4())})
    assert response.status_code == 200 and response.json()['settings']['enabled'], response.text
    response = client.put('/v3/settings/telegram', json={**options, 'enabled': False, 'version': 2, 'request_key': str(uuid4())})
    assert response.status_code == 200 and not response.json()['settings']['enabled'], response.text
    assert client.get('/v3/settings/telegram/history').json()['items'] == []
    assert client.post('/v3/settings/telegram/bot/revoke').json()['linked'] is False
    with Session(engine) as db:
        assert link['code'] not in str(list(db.scalars(select(Audit.detail))))


def test_ai_admin_budgets_routes_prompt_versions_and_offline_evaluation(client, engine, monkeypatch):
    from apps.api.connectors import codex_cli
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    body = {'version': 0, 'scope': 'tenant', 'scope_key': '*', 'monthly_limit': '100.1234'}
    assert client.put('/v3/settings/ai/budgets', json=body).status_code == 403
    role(client, 'admin')
    assert client.put('/v3/settings/ai/budgets', json=body).status_code == 200
    assert client.put('/v3/settings/ai/budgets', json=body).status_code == 409
    assert client.get('/v3/settings/ai/admin').json()['budgets'][0]['monthly_limit'] == '100.1234'
    assert client.put('/v3/settings/ai/tasks/content_draft', json={'version': 0, 'enabled': False}).status_code == 200
    tasks = client.get('/v3/settings/ai/tasks').json()['tasks']
    assert next(v for v in tasks if v['code'] == 'content_draft')['version'] == 1
    suite = client.get('/v3/settings/ai/prompts/tasks').json()[0]
    prompt = {'code': 'p18_prompt', 'title': 'Проверка промпта', 'task_code': suite['task_code'], 'data_class': 'internal', 'template': 'Ответьте согласно схеме ответа', 'output_schema': suite['schema'], 'examples': []}
    response = client.post('/v3/settings/ai/prompts', json=prompt)
    assert response.status_code == 201, response.text
    family = response.json()['family']
    identity = family['id']
    version = response.json()['prompt_version']['id']
    assert len(client.get(f'/v3/settings/ai/prompts/{identity}/versions').json()) == 1
    response = client.post(f'/v3/settings/ai/prompts/{identity}/versions', json={'version': 1, 'template': prompt['template']+' новая версия', 'output_schema': suite['schema'], 'examples': []})
    assert response.status_code == 201, response.text
    response = client.post(f'/v3/settings/ai/prompts/versions/{version}/evaluate', json={'synthetic': True, 'provided_outputs': {}})
    assert response.status_code == 201, response.text
    run = response.json()
    assert client.get(f'/v3/settings/ai/prompts/{identity}/evals').json()[0]['id'] == run['id']
    response = client.post(f'/v3/settings/ai/prompts/{identity}/activate', json={'version': 2, 'prompt_version_id': version, 'eval_run_id': run['id']})
    assert response.status_code == (200 if run['metrics']['passed'] else 409), response.text
    role(client, 'head')
    assert client.get(f'/v3/settings/ai/prompts/{identity}/versions').status_code == 403


def test_queue_configuration_requeue_idempotency_and_metrics(client, engine):
    config = client.get('/v3/settings/queues').json()['settings']
    assert client.put('/v3/settings/queues', json=config).status_code == 200
    assert client.put('/v3/settings/queues', json=config).status_code == 409
    with Session(engine) as db:
        db.add(OutboxEvent(id='event', tenant_id='pa1', event_type='test.event', payload={}))
        db.add(QueueDelivery(id='delivery', tenant_id='pa1', event_id='event', state='dead', attempts=5, total_attempts=5))
        db.commit()
    body = {'version': 1, 'reason': 'Данные исправлены', 'idempotency_key': 'p18-retry'}
    response = client.post('/v3/settings/queues/delivery/requeue', json=body)
    assert response.status_code == 200, response.text
    assert client.post('/v3/settings/queues/delivery/requeue', json=body).json()['unchanged']
    assert client.get('/v3/settings/request-metrics').status_code == 200


def test_supplier_and_order_search_permission_tenant_and_literal_wildcards(client, engine):
    with Session(engine) as db:
        for identity, tenant in [('visible', 'pa1'), ('foreign', 'other')]:
            db.add(Supplier(id=identity, tenant_id=tenant, name='Поставщик 100%_'+identity, country='Россия', language='ru', lead_days=7, moq=1, pack_size=1))
            db.add(SKU(id='sku-'+identity, tenant_id=tenant, code='120001-'+identity, name='Лимонад', category='Еда', cost=1, price=2, stock=0))
            db.add(PurchaseOrder(id='order-'+identity, tenant_id=tenant, supplier_id=identity, sku_id='sku-'+identity, quantity=5, unit_cost=1, expected_on=date.today(), note='Маркер поставки '+identity))
        db.commit()
    result = client.get('/v3/search?q=100%25_').json()['items']
    assert {row['kind'] for row in result} == {'supplier', 'purchase_order'}
    assert {row['id'] for row in result} == {'visible', 'order-visible'}
    assert not client.get('/v3/search?q=foreign').json()['items']
    assert [row['id'] for row in client.get('/v3/search?q=Маркер').json()['items']] == ['order-visible']
    for value in ('marketplace_manager', 'designer', 'viewer'):
        role(client, value)
        assert not [r for r in client.get('/v3/search?q=Лимонад').json()['items'] if r['kind'] in ('supplier', 'purchase_order')]


def test_quick_create_product_core_reservations_and_expense_idempotency(client, engine):
    product = {'code': 'P18-TEST', 'name': 'Тестовый продукт', 'category': 'Еда', 'cost': '10.12', 'price': '30.34'}
    response = client.post('/v3/quick-create/product', json=product)
    assert response.status_code == 201, response.text
    assert response.json()['price'] == '30.34'
    assert client.post('/v3/quick-create/product', json=product).status_code == 409
    body = {'id': str(uuid4()), 'paid_on': date.today().isoformat(), 'period': date.today().isoformat(), 'amount': '12.34', 'account': 'manual', 'category_code': 'rent', 'kind': 'opex'}
    response = client.post('/v3/quick-create/expense', json=body)
    assert response.status_code == 201, response.text
    assert client.post('/v3/quick-create/expense', json=body).json()['id'] == body['id']
    assert client.post('/v3/quick-create/expense', json={**body, 'amount': '15'}).status_code == 409
    role(client, 'designer')
    assert client.post('/v3/quick-create/product', json=product).status_code == 403
    assert client.post('/v3/quick-create/expense', json=body).status_code == 403
    role(client)
    assert client.post('/v3/quick-create/expense', json={**body, 'id': str(uuid4()), 'category_code': 'salary', 'kind': 'salary'}).status_code == 403


def test_ai_global_pause_restores_routes_and_audits_changes(client, engine, monkeypatch):
    from decimal import Decimal
    from apps.api.ai_models import AIBudget, AIMonthLedger, AIRouteConfig
    from apps.api.connectors import codex_cli
    from apps.api.services import codex_runner

    employee(engine)
    role(client, 'admin')
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    monkeypatch.setattr(codex_runner, 'enabled', lambda: True)
    global_url = '/v3/settings/ai/global'
    tasks_url = '/v3/settings/ai/tasks'
    availability_url = '/v3/ai/availability'
    with Session(engine) as db:
        db.add_all([
            AIRouteConfig(tenant_id='pa1', task_code='block_explain', data_class='internal',
                          enabled=True, timeout_seconds=Decimal('74.50'), retries=3, provider='local_fixture', model='custom'),
            AIRouteConfig(tenant_id='pa1', task_code='block_explain', data_class='public', enabled=False),
            AIRouteConfig(tenant_id='pa1', task_code='day_summary', data_class='internal', enabled=False),
            AIRouteConfig(tenant_id='other', task_code='day_summary', data_class='internal', enabled=True),
            AIBudget(tenant_id='pa1', scope='task', scope_key='block_explain', monthly_limit=12, monthly_limit_units=120000),
            AIMonthLedger(tenant_id='pa1', scope='task', scope_key='block_explain', month=now().strftime('%Y-%m'), spent_units=12345),
        ])
        db.commit()
        original = db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id == 'pa1', AIRouteConfig.enabled.is_(True)))
        route_id, updated_at = original.id, original.updated_at

    initial = client.get(global_url).json()
    assert initial == {'enabled': True, 'version': 0, 'saved_task_codes': [], 'changed_by': None, 'changed_at': None}
    paused = client.put(global_url, json={'enabled': False, 'version': 0})
    assert paused.status_code == 200, paused.text
    assert paused.json()['saved_task_codes'] == ['block_explain', 'card_images']
    assert paused.json()['changed_by'] == 'Тестовый сотрудник'
    assert client.put(global_url, json={'enabled': True, 'version': 0}).json()['detail'] == 'Настройки изменились. Обновите страницу'
    assert client.put(tasks_url + '/day_summary', json={'enabled': True, 'version': 1}).json()['detail'].startswith('ИИ выключен в настройках')
    for code in ('block_explain', 'day_summary', 'card_images', 'system_assistant', 'supplier_discovery'):
        availability = client.get(availability_url, params={'task_code': code})
        assert availability.status_code == 200, availability.text
        assert availability.json()['reason_code'] == 'global_off'
        assert not availability.json()['available'] and not availability.json()['enabled']
    for path, body in [
        ('/v3/ai/jobs', {'task_code': 'day_summary', 'subject_id': 'today', 'idempotency_key': 'aig-paused'}),
        ('/v3/ai/block-context', {'block_id': 'aig', 'title': 'AIG', 'period': 'Сегодня', 'filters': {}, 'values': '111'}),
    ]:
        assert client.post(path, json=body).status_code == 409
    with Session(engine) as db:
        assert db.get(AIRouteConfig, route_id).updated_at == updated_at
        assert not db.get(AIRouteConfig, route_id).enabled
        assert db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id == 'other')).enabled
    role(client, 'marketplace_manager')
    states = client.get(tasks_url).json()
    assert not states['configurable'] and states['global'] == paused.json()
    task = next(item for item in states['tasks'] if item['code'] == 'block_explain')
    assert task['changed_by'] == 'Тестовый сотрудник' and task['changed_at']
    assert Decimal(task['monthly_budget']) == Decimal(12)
    assert Decimal(task['monthly_spent']) == Decimal('1.2345')
    assert client.put(global_url, json={'enabled': True, 'version': 1}).status_code == 403
    assert client.put(tasks_url + '/block_explain', json={'enabled': True, 'version': 2}).status_code == 403
    role(client, 'admin')
    restored = client.put(global_url, json={'enabled': True, 'version': 1})
    assert restored.status_code == 200, restored.text
    assert restored.json()['saved_task_codes'] == []
    assert client.put(global_url, json={'enabled': True, 'version': 2}).json()['version'] == 2
    with Session(engine) as db:
        current = db.get(AIRouteConfig, route_id)
        assert current.enabled and current.version == 3 and current.updated_at == updated_at
        assert db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id == 'pa1', AIRouteConfig.data_class == 'public')).enabled is False
        assert db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id == 'pa1', AIRouteConfig.task_code == 'day_summary')).enabled is False
        changes = list(db.scalars(select(Audit).where(Audit.action.in_(['ai.global_disabled', 'ai.global_enabled'])).order_by(Audit.created_at)))
        assert [change.action for change in changes] == ['ai.global_disabled', 'ai.global_enabled']
        assert all(change.actor == 'person' and change.detail['task_codes'] == ['block_explain', 'card_images'] for change in changes)
    assert client.put(tasks_url + '/block_explain', json={'enabled': False, 'version': 3}).status_code == 200
    assert client.get(availability_url, params={'task_code': 'block_explain'}).json()['reason_code'] == 'task_off'
    assert client.put(tasks_url + '/block_explain', json={'enabled': True, 'version': 4}).status_code == 200
    assert client.get(availability_url, params={'task_code': 'block_explain'}).json()['available']
    audit = client.get('/v3/settings/audit', params={'q': 'Выключил все ИИ-функции'}).json()
    assert audit['items'][0]['who'] == 'Тестовый сотрудник'
    assert 'Объяснение блока («Почему?»)' in audit['items'][0]['facts']
    monkeypatch.setenv('AI_JOBS_DAILY_LIMIT', '0')
    assert client.get(availability_url, params={'task_code': 'block_explain'}).json()['reason_code'] == 'daily_limit'
    with Session(engine) as db:
        current = db.get(AIRouteConfig, route_id)
        assert (current.provider, current.model, current.timeout_seconds, current.retries) == ('local_fixture', 'custom', Decimal('74.50'), 3)
