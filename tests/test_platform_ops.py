"""PA2 offline contracts: real local services, synthetic data, no external calls."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
import socket
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from apps.api.main import app as full_app  # register all core models, no lifespan
from apps.api.models import Audit, Base, SKU
from apps.api.security import actor, PERMISSIONS
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from apps.api.opex_models import CashPayrollGrant, OpexEntry
from apps.api.ai_models import AIRouteConfig
from apps.api.ai_job_models import AIJob
from apps.api.mp_action_models import MPAction
from apps.api.workspace_models import Employee, Review, Supplier
from apps.api.services import cash_ledger, pnl, ai_jobs
from apps.api.domains.platform_v3 import finance, feedback, supply, settings

READS = [
    ('/pnl?months=2026-09,2026-10', 'finance.read'),
    ('/pnl/2026-10/close', 'finance.read'),
    ('/expenses?period=2026-10', 'finance.read'),
    ('/finance/rules', 'finance.read'), ('/finance/sources', 'finance.read'),
    ('/finance/structure?period=2026-10', 'finance.read'),
    ('/finance/unit?month=2026-10', 'finance.read'), ('/finance/payouts', 'finance.read'),
    ('/costs', 'finance.read'), ('/feedback', 'reviews.read'),
    ('/feedback/insights', 'reviews.read'), ('/feedback/templates', 'reviews.read'),
    ('/supply/replenishment', 'procurement.read'), ('/supply/stock', 'catalog.read'),
    ('/supply/warehouse', 'catalog.read'), ('/supply/wb', 'catalog.read'),
    ('/supply/stuck', 'catalog.read'), ('/supply/turnover', 'catalog.read'),
    ('/supply/ozon-regions', 'catalog.read'), ('/supply/orders', 'procurement.read'),
    ('/supply/suppliers', 'suppliers.read'), ('/supply/lots', 'procurement.read'),
    ('/settings/integrations', 'integrations.read'), ('/settings/notifications', 'notifications.read'),
    ('/settings/audit', 'audit.read'), ('/settings/sessions', None),
    ('/settings/ai', 'notifications.read'), ('/settings/automation', 'automation.write'),
]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('PA2 tests forbid outbound connections')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    for key in ('AUTOPILOT_LIVE_WRITES', 'AUTOPILOT_LIVE_KINDS', 'MP_CATALOG_SYNC_ENABLED'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('TELEGRAM_REPORT_SECRET_ENV_FILE', '/tmp/codex-PA2-absent-env')


@pytest.fixture
def client(tmp_path, monkeypatch):
    from apps.api.services import platform_ops_cache
    platform_ops_cache.clear()
    engine = create_engine('sqlite:///' + str(tmp_path / 'ops.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.state.engine = engine
    app.state.user = {'id': 'owner', 'roles': ['head'], 'tenant_id': 'test', 'demo': False}
    def identity():
        if app.state.user is None:
            raise HTTPException(401, 'Требуется вход')
        return app.state.user
    app.dependency_overrides[actor] = identity
    from apps.api.services import platform_snapshots
    # Authentication is synthetic here; resolve that same actor during the
    # cold snapshot's ACL recheck. Real session/revocation tests live in PA3/P2.
    monkeypatch.setattr(platform_snapshots, 'current_actor', lambda *_: identity())
    for router in (finance.router, feedback.router, supply.router, settings.router):
        app.include_router(router, prefix='/v3')
    with TestClient(app) as connection:
        yield connection
    engine.dispose()


def seed(client):
    engine = client.app.state.engine
    with Session(engine) as db:
        cash_ledger.seed(db, 'test')
        db.add(Employee(tenant_id='test', name='Тестовый владелец', subject='owner', roles=['head']))
        sku = SKU(id='sku', tenant_id='test', code='PA2-1', name='Тестовая гранола', category='Еда', cost=Decimal('30.12'), price=100, stock=15)
        db.add(sku)
        db.add(Supplier(tenant_id='test', name='Тестовый поставщик', country='Россия', language='Русский', lead_days=14, moq=1, pack_size=1))
        for provider in ('wb', 'ozon', 'ym'):
            db.add(Account(id=provider, tenant_id='test', provider=provider, account_key='20' if provider == 'ym' else 'primary', label=provider, secret_ref='env'))
            db.add(Offer(tenant_id='test', account_id=provider, external_sku='123', article='PA2-1', name=sku.name, sku_id='sku', unit_factor=1))
            for kind in ('reviews', 'questions'):
                db.add(Fact(id=provider + '-' + kind, tenant_id='test', account_id=provider, kind=kind,
                    source_id='123' if kind == 'reviews' else '456', external_sku='123', day=date(2026, 10, 10),
                    category='waiting', quantity=2 if kind == 'reviews' else None, amount=None, payload_hash='a' * 64, job_id='synthetic',
                    raw={'text': 'Повреждена упаковка' if kind == 'reviews' else 'Какой состав?', 'answer': {}}))
        db.add(Review(tenant_id='test', channel='WB', source_id='123', sku_id='sku', text='Дубликат из старого реестра', rating=2, safety_flag=False))
        db.add(Review(id='legacy', tenant_id='test', channel='WB', source_id='legacy', sku_id='sku', text='Старый отзыв', rating=5, safety_flag=False))
        db.add(OpexEntry(id='rent', tenant_id='test', day=date(2026, 11, 1), period=date(2026, 10, 1), amount=Decimal('123.45'),
            account='manual', direction='out', kind='opex', category='Аренда', category_code='rent', counterparty='Арендодатель', created_by='owner'))
        db.add(OpexEntry(id='salary', tenant_id='test', day=date(2026, 10, 15), period=date(2026, 10, 1), amount=Decimal('789.01'),
            account='manual', direction='out', kind='salary', category='Зарплата', category_code='salary', counterparty='PRIVATE EMPLOYEE', created_by='owner'))
        db.commit()
    from apps.api.services import platform_ops_cache
    platform_ops_cache.clear()


@pytest.mark.parametrize('path,permission', READS)
def test_read_contracts_empty_normal_and_unauthenticated(client, path, permission):
    response = client.get('/v3' + path)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    seed(client)
    response = client.get('/v3' + path)
    assert response.status_code == 200, response.text
    assert 'PRIVATE EMPLOYEE' not in response.text
    client.app.state.user = None
    assert client.get('/v3' + path).status_code == 401


@pytest.mark.parametrize('role', ['viewer', 'designer', 'marketplace_manager', 'finance', 'buyer', 'logistician', 'admin'])
def test_every_read_permission(client, role):
    client.app.state.user['roles'] = [role]
    for path, permission in READS:
        response = client.get('/v3' + path)
        expected = 200 if permission is None or permission in PERMISSIONS[role] else 403
        assert response.status_code == expected, (role, path, response.text)


def test_pnl_matches_core_to_the_cent_and_unknowns_remain_unknown(client):
    seed(client)
    response = client.get('/v3/pnl?months=2026-10')
    assert response.status_code == 200, response.text
    data = response.json()['months'][0]
    with Session(client.app.state.engine) as db:
        core = pnl.report(db, client.app.state.user, '2026-10')
        # DD1 adds an attention mark to each total; the numbers stay those of the core.
        assert [{k: v for k, v in t.items() if k != 'attention'} for t in data['totals']] == core['totals']
        assert [r['amount'] for r in data['rows']] == [r['amount'] for r in core['rows']]
        # A cold screen persists its private projection, without changing accounting.
        assert list(db.scalars(select(Audit.action))) == []
    checklist = client.get('/v3/pnl/2026-10/close').json()
    assert len(checklist['steps']) == 9
    assert not checklist['can_close']
    assert any(r['amount'] is None for r in data['rows'])
    for months in ('2026-99', '2026-10,2026-10', ','.join(f'2026-{m:02}' for m in range(1, 14))):
        assert client.get('/v3/pnl', params={'months': months}).status_code == 422


def test_manual_line_versions_history_and_close_blockers(client):
    seed(client)
    data = client.get('/v3/pnl?months=2026-10').json()['months'][0]
    body = {'version': data['version'], 'source_hash': data['source_hash'], 'mode': 'replace', 'amount': '432.10',
            'source_note': 'Подтверждённый документ', 'verified': True}
    response = client.put('/v3/pnl/2026-10/manual/interest', json=body)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert next(r for r in saved['rows'] if r['code'] == 'interest')['amount'] == '432.10'
    assert saved['history'] and saved['version'] > data['version']
    assert client.put('/v3/pnl/2026-10/manual/interest', json=body).status_code == 409
    assert client.post('/v3/pnl/2026-10/close', json={'version': saved['version'], 'source_hash': saved['source_hash'], 'reason': 'Проверка'}).status_code == 422
    client.app.state.user['roles'] = ['finance']
    assert client.post('/v3/pnl/2026-10/close', json={'version': saved['version'], 'source_hash': saved['source_hash'], 'reason': 'Проверка'}).status_code == 403


def test_salary_grant_listing_edit_and_history_cannot_be_bypassed_by_head_or_admin(client):
    seed(client)
    engine = client.app.state.engine
    for role in ('head', 'admin', 'finance'):
        client.app.state.user['roles'] = [role]
        result = client.get('/v3/expenses?period=2026-10').json()
        assert [r['id'] for r in result['items']] == ['rent']
        assert result['payroll_access'] is False
        assert client.patch('/v3/expenses/salary', json={'version': 1, 'note': 'test'}).status_code == 404
        assert client.get('/v3/expenses/salary/history').status_code == 404
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='test', subject_hash=sha256(b'owner').hexdigest(), source_ref='test-owner-decision'))
        db.commit()
    assert len(client.get('/v3/expenses?period=2026-10').json()['items']) == 2
    updated = client.patch('/v3/expenses/salary', json={'version': 1, 'category_code': 'rent', 'kind': 'opex'})
    assert updated.status_code == 200, updated.text
    assert client.get('/v3/expenses/salary/history').json()['items']
    client.app.state.user['id'] = 'other'
    assert [r['id'] for r in client.get('/v3/expenses?period=2026-10').json()['items']] == ['rent']
    assert client.get('/v3/expenses/salary/history').status_code == 404
    assert client.patch('/v3/expenses/rent', json={'version': 1, 'category_code': 'salary', 'kind': 'salary'}).status_code == 403


def test_expenses_use_accrual_period_patch_and_history_are_atomic(client):
    seed(client)
    assert client.get('/v3/expenses?period=2026-11').json()['items'] == []
    response = client.patch('/v3/expenses/rent', json={'version': 1, 'period': '2026-09-01', 'note': 'Уточнение периода'})
    assert response.status_code == 200, response.text
    assert response.json()['version'] == 2
    assert client.patch('/v3/expenses/rent', json={'version': 1, 'note': 'устарело'}).status_code == 409
    assert client.get('/v3/expenses?period=2026-10').json()['items'] == []
    assert client.get('/v3/expenses/rent/history').json()['items']
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'cash.updated'))


def test_feedback_all_providers_filters_cursor_duplicates_and_tenant_isolation(client):
    seed(client)
    all_rows = client.get('/v3/feedback').json()['items']
    assert len(all_rows) == 7
    assert {r['provider'] for r in all_rows} == {'wb', 'ozon', 'ym'}
    assert not any(r['text'] == 'Дубликат из старого реестра' for r in all_rows)
    first = client.get('/v3/feedback?limit=2').json()
    second = client.get('/v3/feedback', params={'limit': 2, 'cursor': first['next_cursor']}).json()
    assert not {r['id'] for r in first['items']} & {r['id'] for r in second['items']}
    assert client.get('/v3/feedback', params={'provider': 'ym', 'cursor': first['next_cursor']}).status_code == 422
    assert len(client.get('/v3/feedback?provider=ym&kind=question&unanswered=true').json()['items']) == 1
    assert len(client.get('/v3/feedback?rating=2&product=sku&until=2026-10-31').json()['items']) == 3
    client.app.state.user['tenant_id'] = 'other'
    assert client.get('/v3/feedback').json()['items'] == []
    assert client.post('/v3/feedback/fact:wb-reviews/draft', json={'request_key': str(uuid4())}).status_code == 404


def test_templates_crud_versions_and_audit(client):
    body = {'code': 'thanks', 'title': 'Благодарность', 'text': 'Здравствуйте! Спасибо за отзыв.'}
    assert client.post('/v3/feedback/templates', json=body).status_code == 201
    assert client.post('/v3/feedback/templates', json=body).status_code == 409
    assert client.put('/v3/feedback/templates/thanks', json={**body, 'version': 1, 'active': False}).json()['version'] == 2
    assert client.put('/v3/feedback/templates/thanks', json={**body, 'version': 1}).status_code == 409
    assert client.request('DELETE', '/v3/feedback/templates/thanks', json={'version': 1}).status_code == 409
    assert client.request('DELETE', '/v3/feedback/templates/thanks', json={'version': 2}).json()['deleted'] is True
    assert client.get('/v3/feedback/templates').json()['items'] == []
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit)) == 3


def test_send_requires_confirmation_creates_only_valid_local_drafts_and_rolls_back_batch(client):
    seed(client)
    rows = client.get('/v3/feedback?until=2026-10-31').json()['items']
    replies = [{'id': r['id'], 'version': r['version'], 'text': 'Спасибо! Проверим упаковку.', 'confirmed': True} for r in rows]
    assert client.post('/v3/feedback/send', json={'items': [{**replies[0], 'confirmed': False}]}).status_code == 422
    assert client.post('/v3/feedback/send', json={'items': [replies[0], {**replies[-1], 'version': 1}]}).status_code == 409
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(MPAction)) == 0
    response = client.post('/v3/feedback/send', json={'items': replies})
    assert response.status_code == 201, response.text
    assert len(response.json()['items']) == 6
    assert all(r['status'] == 'draft' and r['confirmed_by'] is None and not r['preview']['validation_errors'] for r in response.json()['items'])
    client.app.state.user['roles'] = ['buyer']
    assert client.post('/v3/feedback/send', json={'items': [replies[0]]}).status_code == 403


def test_new_ai_tasks_run_with_mock_codex_and_are_private(client, monkeypatch):
    from apps.api.connectors import codex_cli
    from apps.api.services.ai_codex import CodexProvider
    seed(client)
    captured = []
    async def complete(prompt, **kwargs):
        captured.append(prompt)
        return json.dumps({'text': 'Здравствуйте! Спасибо за отзыв.', 'missing': []}, ensure_ascii=False), {'input_tokens': 10, 'output_tokens': 5}
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    monkeypatch.setattr(codex_cli, 'complete', complete)
    engine = client.app.state.engine
    with Session(engine) as db:
        for task in ('review_reply', 'question_answer'):
            db.add(AIRouteConfig(tenant_id='test', task_code=task, data_class='internal', provider='codex', model='codex', region='foreign', enabled=True, timeout_seconds=180, retries=0))
        db.commit()
    for item in ('fact:wb-reviews', 'fact:ozon-questions'):
        key = str(uuid4())
        response = client.post('/v3/feedback/' + item + '/draft', json={'request_key': key})
        assert response.status_code == 202, response.text
        job = response.json()
        assert client.post('/v3/feedback/' + item + '/draft', json={'request_key': key}).json()['id'] == job['id']
        sessions = sessionmaker(bind=engine)
        with sessions() as db:
            identity = ai_jobs.claim(db)
        asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, identity))
        with sessions() as db:
            result = ai_jobs.visible(db, client.app.state.user, job['id'])
            assert result.status == 'done', result.error
            assert result.result['text'].startswith('Здравствуйте')
            with pytest.raises(HTTPException) as error:
                ai_jobs.visible(db, {**client.app.state.user, 'id': 'someone-else'}, job['id'])
            assert error.value.status_code == 404
        status = client.get('/v3/feedback/drafts/' + job['id'])
        assert status.status_code == 200 and status.json()['status'] == 'done'
        assert client.get('/v3/feedback/' + item + '/draft').json()['job']['id'] == job['id']
        client.app.state.user['id'] = 'someone'
        assert client.get('/v3/feedback/drafts/' + job['id']).status_code == 404
        client.app.state.user['id'] = 'owner'
    assert any('Повреждена упаковка' in p for p in captured)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(MPAction)) == 0


def test_mutation_permissions_missing_objects_and_unauthenticated(client):
    requests = [
        ('PUT', '/pnl/2026-10/manual/interest', {'version': 0, 'source_hash': 'a' * 64}),
        ('POST', '/pnl/2026-10/close', {'version': 1, 'source_hash': 'a' * 64, 'reason': 'Проверка'}),
        ('PATCH', '/expenses/missing', {'version': 1}),
        ('POST', '/feedback/missing/draft', {'request_key': str(uuid4())}),
        ('POST', '/feedback/templates', {'code': 'new', 'title': 'Тест', 'text': 'Спасибо за отзыв!'}),
        ('PUT', '/feedback/templates/new', {'code': 'new', 'title': 'Тест', 'text': 'Спасибо за отзыв!', 'version': 1}),
        ('DELETE', '/feedback/templates/new', {'version': 1}),
        ('POST', '/feedback/send', {'items': [{'id': 'missing', 'version': 1, 'text': 'Спасибо', 'confirmed': True}]}),
    ]
    client.app.state.user['roles'] = ['viewer']
    for method, path, body in requests:
        assert client.request(method, '/v3' + path, json=body).status_code == 403
    client.app.state.user = None
    for method, path, body in requests:
        assert client.request(method, '/v3' + path, json=body).status_code == 401


def test_settings_keep_tokens_private_and_notifications_are_versioned(client, monkeypatch):
    seed(client)
    monkeypatch.setenv('WB_API_TOKEN', 'private-wb-secret')
    response = client.get('/v3/settings/integrations')
    assert response.json()['tokens']['wb'] == 'задан'
    assert 'private-wb-secret' not in response.text
    assert client.put('/v3/settings/notifications', json={'version': 0, 'enabled': False}).status_code == 200
    assert client.put('/v3/settings/notifications', json={'version': 0, 'enabled': True}).status_code == 409
    assert client.get('/v3/settings/notifications').json()['preferences']['enabled'] is False
    assert client.put('/v3/settings/automation', json={'AUTOPILOT_LIVE_WRITES': True}).status_code == 405


def test_every_route_has_an_openapi_response_model(client):
    for router in (finance.router, feedback.router, supply.router, settings.router):
        for route in router.routes:
            assert route.response_model is not None, route.path
            assert '/v3' + route.path in full_app.openapi()['paths']


def grant(client):
    with Session(client.app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='test', subject_hash=sha256(b'owner').hexdigest(), source_ref='test-owner-decision'))
        db.commit()


def test_rules_require_payroll_grant_even_for_ordinary_labels_and_use_preview_cas(client):
    seed(client)
    body = {'label': 'Аренда', 'kind': 'opex', 'category_code': 'rent', 'version': 0}
    for path in ('/v3/finance/rules/preview', '/v3/finance/rules'):
        method = 'POST' if path.endswith('/preview') else 'PUT'
        assert client.request(method, path, json=body).status_code == 403
    grant(client)
    preview = client.post('/v3/finance/rules/preview', json=body)
    assert preview.status_code == 200, preview.text
    body['preview_hash'] = preview.json()['preview_hash']
    saved = client.put('/v3/finance/rules', json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()['version'] == 1
    assert client.put('/v3/finance/rules', json=body).status_code == 409
    assert len(client.get('/v3/finance/rules').json()['items']) == 1
    client.app.state.user['roles'] = ['viewer']
    for method, path in (('POST', '/v3/finance/rules/preview'), ('PUT', '/v3/finance/rules')):
        assert client.request(method, path, json=body).status_code == 403
    client.app.state.user = None
    assert client.put('/v3/finance/rules', json=body).status_code == 401


def test_source_configuration_and_import_history_tenant_and_salary_boundary(client):
    from apps.api.finance_source_models import FinancialLinkedSource, FinancialSourceRun
    seed(client)
    assert client.get('/v3/finance/sources/missing/history').status_code == 404
    with Session(client.app.state.engine) as db:
        db.add(FinancialLinkedSource(id='source', tenant_id='test', document_id='synthetic-doc', url='https://docs.google.com/spreadsheets/d/synthetic-doc',
            name='Тестовый источник', owner_subject='owner', owner_roles=['head'], configuration={'private': True}))
        db.add(FinancialSourceRun(id='run', tenant_id='test', source_id='source', job_id='job', source_version=1,
            raw_hash='a' * 64, content_hash='b' * 64, preview_hash='c' * 64,
            snapshot={'rows': [{'counterparty': 'PRIVATE EMPLOYEE'}]}, summary={'changed': 1}))
        db.add(Audit(tenant_id='test', actor='owner', action='finance.source_configured', detail={'source_id': 'source', 'version': 1}))
        db.commit()
    sources = client.get('/v3/finance/sources').json()['items']
    assert sources[0]['url'] == '' and sources[0]['can_review'] is False
    history = client.get('/v3/finance/sources/source/history')
    assert history.status_code == 200, history.text
    assert len(history.json()['items']) == len(history.json()['changes']) == 1
    assert 'PRIVATE EMPLOYEE' not in history.text
    grant(client)
    assert client.get('/v3/finance/sources').json()['items'][0]['url'].startswith('https://')
    client.app.state.user['roles'] = ['viewer']
    assert client.get('/v3/finance/sources/source/history').status_code == 403
    client.app.state.user['roles'] = ['head']
    client.app.state.user['tenant_id'] = 'other'
    assert client.get('/v3/finance/sources/source/history').status_code == 404
    client.app.state.user = None
    assert client.get('/v3/finance/sources/source/history').status_code == 401


def test_successful_close_freezes_core_snapshot_and_refuses_further_edits(client):
    from apps.api.pnl_schemas import PnlSave
    with Session(client.app.state.engine) as db:
        current = pnl.report(db, client.app.state.user, '2026-10')
        body = PnlSave(version=0, source_hash=current['source_hash'], settings={**current['settings'],
            'tax_regime': 'Подтверждено бухгалтером', 'vat_status': 'not_payer', 'business_expenses_confirmed': True,
            'delivery_treatment': 'included_in_cogs', 'self_buyouts': 'as_source'}, lines=[{
                'code': code, 'mode': 'replace', 'amount': '100.00' if code == 'sales' else '0.00',
                'source_note': 'Тестовый подтверждённый документ', 'verified': True} for code in pnl.LABELS])
        saved = pnl.save(db, client.app.state.user, '2026-10', body)
        db.commit()
    assert saved['can_close']
    response = client.post('/v3/pnl/2026-10/close', json={'version': saved['version'], 'source_hash': saved['source_hash'], 'reason': 'Проверка месяца'})
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'closed'
    assert all(s['state'] == 'complete' for s in response.json()['steps'])
    assert client.get('/v3/pnl/2026-10/close').json()['status'] == 'closed'
    current = client.get('/v3/pnl?months=2026-10').json()['months'][0]
    assert client.put('/v3/pnl/2026-10/manual/sales', json={'version': current['version'], 'source_hash': current['source_hash']}).status_code == 409


def test_cache_invalidates_on_audit_and_revoked_grant_and_never_crosses_logins(client):
    from apps.api.services import platform_ops_cache
    seed(client)
    grant(client)
    calls = []
    def compute():
        calls.append(1)
        return {'private': True}
    user = client.app.state.user
    with Session(client.app.state.engine) as db:
        assert platform_ops_cache.cached(db, user, 'test', compute) == {'private': True}
        assert platform_ops_cache.cached(db, user, 'test', compute) == {'private': True}
        assert len(calls) == 1
        platform_ops_cache.cached(db, {**user, 'id': 'someone'}, 'test', compute)
        assert len(calls) == 2
        db.add(Audit(tenant_id='test', actor='owner', action='finance.test.change', detail={}))
        db.commit()
        platform_ops_cache.cached(db, user, 'test', compute)
        assert len(calls) == 3
        db.delete(db.scalar(select(CashPayrollGrant)))
        db.commit()
        platform_ops_cache.cached(db, user, 'test', compute)
        assert len(calls) == 4


def test_actual_review_capture_category_local_answer_and_precise_deadline(client):
    seed(client)
    created = datetime.now(timezone.utc) - timedelta(hours=1)
    with Session(client.app.state.engine) as db:
        fact = db.get(Fact, 'wb-reviews')
        fact.category = 'review'
        fact.day = created.date()
        fact.raw = {'text': 'Комментарий', 'pros': 'Вкусно', 'cons': 'Помята упаковка', 'state': 'none', 'createdDate': created.isoformat()}
        db.commit()
    result = client.get('/v3/feedback?provider=wb&kind=review&unanswered=true').json()['items']
    row = next(r for r in result if r['id'] == 'fact:wb-reviews')
    assert row['answered'] is False and row['overdue'] is False
    assert 'Достоинства: Вкусно' in row['text'] and 'Недостатки: Помята упаковка' in row['text']
    assert row['id'] not in {r['id'] for r in client.get('/v3/feedback?overdue=true').json()['items']}
    with Session(client.app.state.engine) as db:
        review = db.scalar(select(Review).where(Review.source_id == '123'))
        review.status = 'answered'
        review.version += 1
        db.commit()
    assert row['id'] not in {r['id'] for r in client.get('/v3/feedback?provider=wb&unanswered=true').json()['items']}
    assert client.post('/v3/feedback/send', json={'items': [{'id': row['id'], 'version': row['version'], 'text': 'Спасибо!', 'confirmed': True}]}).status_code == 409


def test_ai_disabled_and_revoked_employee_never_invokes_codex(client, monkeypatch):
    seed(client)
    engine = client.app.state.engine
    request = {'request_key': str(uuid4())}
    assert client.get('/v3/feedback/fact:wb-reviews/draft').json() == {'job': None}
    assert client.get('/v3/feedback/drafts/missing').status_code == 404
    client.app.state.user['roles'] = ['viewer']
    assert client.get('/v3/feedback/drafts/missing').status_code == 403
    assert client.get('/v3/feedback/fact:wb-reviews/draft').status_code == 403
    client.app.state.user['roles'] = ['head']
    assert client.post('/v3/feedback/fact:wb-reviews/draft', json=request).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(AIJob)) == 0
        db.add(AIRouteConfig(tenant_id='test', task_code='review_reply', data_class='internal', provider='codex', model='codex', region='foreign', enabled=True, timeout_seconds=180, retries=0))
        db.commit()
    result = client.post('/v3/feedback/fact:wb-reviews/draft', json=request)
    assert result.status_code == 202, result.text
    with Session(engine) as db:
        employee = db.scalar(select(Employee).where(Employee.subject == 'owner'))
        employee.roles = ['viewer']
        db.commit()
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        identity = ai_jobs.claim(db)
    asyncio.run(ai_jobs.run(sessions, {}, identity))
    with Session(engine) as db:
        assert db.get(AIJob, result.json()['id']).status == 'failed'


def test_effective_scope_and_revoked_permissions_fail_closed(client):
    from apps.api.services.access_policy import calculate
    from apps.api.services.access_scope_guard import bind_effective_actor
    seed(client)
    user = client.app.state.user
    config = {'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}, 'denies': ['reviews.read', 'finance.read']}
    client.app.state.user = bind_effective_actor(user, calculate(user, config, 1))
    assert client.get('/v3/feedback').status_code == 403
    assert client.get('/v3/pnl?months=2026-10').status_code == 403
    config = {'brands': {'mode': 'allowlist', 'values': ['Другой бренд']}, 'categories': {'mode': 'all'}}
    client.app.state.user = bind_effective_actor(user, calculate(user, config, 2))
    assert client.get('/v3/feedback').json()['items'] == []
    assert client.get('/v3/pnl?months=2026-10').status_code == 403
    assert client.get('/v3/supply/stock').status_code == 403


def test_queue_and_sessions_show_only_permitted_metadata(client):
    with Session(client.app.state.engine) as db:
        for author in ('owner', 'other'):
            db.add(AIJob(tenant_id='test', task_code='review_reply', subject_type='feedback', subject_id='unused',
                requested_by=author, roles=['marketplace_manager'], idempotency_key=author, status='done',
                result={'text': 'PRIVATE GENERATED TEXT'}, error='PRIVATE ERROR'))
        db.commit()
    client.app.state.user['roles'] = ['marketplace_manager']
    queue = client.get('/v3/settings/ai')
    assert queue.status_code == 200, queue.text
    assert len(queue.json()['queue']) == 1
    assert 'PRIVATE' not in queue.text
    assert client.get('/v3/settings/sessions?scope=tenant').status_code == 403
    client.app.state.user['roles'] = ['head']
    queue = client.get('/v3/settings/ai')
    assert len(queue.json()['queue']) == 2 and 'PRIVATE' not in queue.text


@pytest.mark.parametrize('endpoint', ['wb', 'ozon-regions'])
def test_supply_horizon_query_parses_http_integers(client, endpoint):
    for days in (14, 28, 42):
        response = client.get('/v3/supply/' + endpoint, params={'days': days})
        assert response.status_code == 200, response.text
        assert response.json()['data']['days'] == days
    assert client.get('/v3/supply/' + endpoint + '?days=15').status_code == 422


def test_yandex_payouts_use_existing_bank_order_reconciliation(client, monkeypatch):
    from apps.api.services import payout_register_v2, platform_ops_cache, yandex_payments
    monkeypatch.setattr(payout_register_v2, 'moscow_today', lambda: date(2026, 10, 20))
    seed(client)
    with Session(client.app.state.engine) as db:
        db.add(Fact(id='ym-payment', tenant_id='test', account_id='ym', kind='payments', source_id='payment', external_sku='',
            day=date(2026, 10, 20), category='payment', quantity=None, amount=Decimal('100.12'), job_id='synthetic', payload_hash='a' * 64,
            raw={'bankOrderId': '101', 'bankOrderDate': '2026-10-20', 'bankSum': '100.12'}))
        db.commit()
    rows = client.get('/v3/finance/payouts').json()['items']
    item = next(r for r in rows if r['provider'] == 'ym')
    assert item['basis'] == 'bank_order' and item['state'] == 'waiting' and item['amount'] == '100.12'
    with Session(client.app.state.engine) as db:
        order = next(iter(yandex_payments.orders(db, 'test').values()))
        db.add(OpexEntry(tenant_id='test', day=date(2026, 10, 20), period=date(2026, 10, 1), amount=Decimal('100.12'), account='manual',
            direction='in', kind='marketplace_income', category='Выплата', category_code='marketplace_income',
            counterparty='Яндекс Маркет', links={'payout_id': 'ym-payment', 'ym_source_hash': yandex_payments.proof(order)}, created_by='owner'))
        db.add(Audit(tenant_id=client.app.state.user['tenant_id'], actor='owner', action='cash.updated', detail={}))
        db.commit()
    platform_ops_cache.clear()
    item = next(r for r in client.get('/v3/finance/payouts').json()['items'] if r['provider'] == 'ym')
    assert item['state'] == 'matched' and item['received'] == '100.12' and item['difference'] == '0.00'
