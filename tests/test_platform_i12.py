"""I12: offline model runs, source rights, numerical guards and human-only acceptance."""
import asyncio
import json
import socket
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session, sessionmaker

from test_reports_v3 import engine, client, no_network, user  # noqa: F401
from apps.api.main import app
from apps.api.models import SKU, Audit, Task, now
from apps.api.local_account_models import LocalAccount
from apps.api.ai_models import AIRouteConfig, AIBudget
from apps.api.ai_job_models import AIJob
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.report_models import FactSKUDay as Fact, BITS
from apps.api.opex_models import OpexEntry
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer, MarketplaceSnapshot
from apps.api.security import actor
from apps.api.services import ai_jobs, block_ai, anomalies, article_suggest, price_advice, finance_new_articles, telegram_ai, telegram_report as tg
from apps.api.services.ai_gateway import ProviderResult, user_key
from apps.api.services import platform_snapshots as snapshots

WHO = user(identity='local:i12-head')
EXPLANATION = {'summary': 'Продажи изменились, проверьте наличие.', 'drivers': [],
               'next_steps': ['Проверить наличие товара'], 'caveats': ['Причина по этим данным неизвестна']}
CHANNEL = {'provider': 'wb', 'current_price': '100', 'seller_price': '100', 'buyer_price': '90',
           'cost': '40', 'realised': '1', 'keep': '.8', 'fixed': '10', 'complete': True}
PRICE = {'action': 'raise', 'provider': 'wb', 'price': '110.00', 'expected_effect': 'Эффект неизвестен: мало наблюдений',
         'why': 'Проверить цену с учётом расходов', 'risks': ['Спрос может снизиться']}


class Model:
    name = 'local_fixture'
    region = 'local'

    def __init__(self, output): self.output, self.calls = output, 0

    async def invoke(self, request, model):
        self.calls += 1
        return ProviderResult(payload=self.output, cost=Decimal(0), tokens=1)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(socket.socket, 'connect', lambda *a: pytest.fail('I12 external network forbidden'))


@pytest.fixture
def seeded(engine, client, monkeypatch):
    with Session(engine) as db:
        for short, role in (('head', 'head'), ('manager', 'marketplace_manager'), ('other', 'head')):
            db.add(LocalAccount(id='i12-'+short, tenant_id='p9', login='i12-'+short, roles=[role], active=True, password_hash='synthetic'))
        db.add(SKU(id='sku', tenant_id='p9', name='Товар', code='I12', category='Еда', price=100, cost=40, stock=10, status='active'))
        db.add(OpexEntry(tenant_id='p9', day=date(2026, 11, 1), period=date(2026, 11, 1), amount=500,
            category='зюзюбрик', category_code='', kind='unclassified', direction='out', source={'label': 'зюзюбрик'}, created_by='test'))
        for code in ('block_explain', 'anomaly_explain', 'article_suggest', 'price_advice', 'day_summary', 'weekly_comment', 'review_reply', 'question_answer'):
            db.add(AIRouteConfig(tenant_id='p9', task_code=code, data_class='internal', provider='local_fixture', model='local-test', region='local',
                enabled=True, timeout_seconds=1, retries=0, version=1))
        db.commit()
    monkeypatch.setattr(price_advice.price_preview_v2, 'preview', lambda *a: {'name': 'Товар', 'channels': [dict(CHANNEL)], 'history': []})
    monkeypatch.setattr(price_advice.insight_analyses, 'elasticity', lambda *a: {'items': []})
    monkeypatch.setattr(price_advice.stock_v2, 'overview', lambda *a: {'products': []})
    app.dependency_overrides[actor] = lambda: WHO
    return engine


def context(client, **patch):
    return client.post('/v3/ai/block-context', json={'block_id': 'sales', 'title': 'Продажи', 'period': 'Сегодня',
        'filters': {}, 'values': {'units': 10, 'revenue': '1 250,50'}, **patch})


def ready_anomalies(client, engine, who=WHO):
    path = '/v3/insights/anomalies'
    pending = client.get(path)
    assert pending.status_code == 202
    assert pending.headers['Retry-After'] == '2' and not pending.content
    with Session(engine) as db:
        pk, _ = snapshots.identity(db, who, 'anomalies', {'days': 28})
    assert snapshots.refresh(engine, pk)
    response = client.get(path)
    assert response.status_code == 200
    with Session(engine) as db:
        assert response.json() == anomalies.calculate(db, who)
    return response.json()


def enqueue(client, task, subject, key=None):
    return client.post('/v3/ai/jobs', json={'task_code': task, 'subject_id': subject, 'idempotency_key': key or str(uuid4())})


def run(engine, identity, output):
    model = Model(output)
    with Session(engine) as db:
        assert ai_jobs.claim(db) == identity
    asyncio.run(ai_jobs.run(sessionmaker(bind=engine), {'local_fixture': model}, identity))
    with Session(engine) as db:
        return ai_jobs.present(db.get(AIJob, identity))


@pytest.mark.parametrize('code', ['block_explain', 'anomaly_explain', 'article_suggest', 'price_advice'])
def test_new_tasks_schema_idempotency_and_mock_runner(client, seeded, code):
    subject = {'block_explain': context(client).json()['id'], 'anomaly_explain': str(anomalies.today()-timedelta(days=1)),
               'article_suggest': '*', 'price_advice': 'sku'}[code]
    output = {'block_explain': EXPLANATION, 'anomaly_explain': EXPLANATION,
              'article_suggest': {'items': [{'label': 'зюзюбрик', 'category_code': 'rent', 'confidence': .9, 'why': 'Проверьте назначение'}]},
              'price_advice': PRICE}[code]
    key = str(uuid4())
    first = enqueue(client, code, subject, key)
    assert first.status_code == 202, first.text
    assert enqueue(client, code, subject, key).json()['id'] == first.json()['id']
    assert enqueue(client, code, subject).json()['id'] == first.json()['id']
    result = run(seeded, first.json()['id'], output)
    assert result['status'] == 'done', result
    assert client.get('/v3/ai/jobs/'+result['id']).json()['result'] == output
    assert client.get('/v3/ai/jobs/latest', params={'task_code': code, 'subject_id': subject}).json()['job']['id'] == result['id']
    with Session(seeded) as db:
        assert db.scalar(select(Audit.id).where(Audit.action == 'ai.job_status'))
        assert db.scalar(select(func.count()).select_from(Task)) == 0


def test_context_privacy_ttl_limits_and_revocation(client, seeded):
    ctx = context(client)
    assert ctx.status_code == 201
    assert context(client, values='я'*11000).status_code == 413
    app.dependency_overrides[actor] = lambda: user(identity='local:i12-other')
    assert enqueue(client, 'block_explain', ctx.json()['id']).status_code == 404
    app.dependency_overrides[actor] = lambda: {**WHO, 'tenant_id': 'foreign'}
    assert enqueue(client, 'block_explain', ctx.json()['id']).status_code == 409  # route absent; no leaked context
    app.dependency_overrides[actor] = lambda: WHO
    with Session(seeded) as db:
        row = db.scalar(select(PlatformReadSnapshot).where(PlatformReadSnapshot.key == ctx.json()['id']))
        row.computed_at = now()-timedelta(days=2); db.commit()
    assert enqueue(client, 'block_explain', ctx.json()['id']).status_code == 404
    assert context(client).status_code == 201
    with Session(seeded) as db: assert db.get(PlatformReadSnapshot, ('p9', block_ai.KIND, ctx.json()['id'])) is None
    app.dependency_overrides[actor] = lambda: {**WHO, 'roles': []}
    assert context(client).status_code == 403
    assert client.get('/v3/insights/anomalies').status_code == 403


def test_disabled_budget_empty_and_role_guards(client, seeded):
    with Session(seeded) as db:
        db.scalar(select(AIRouteConfig).where(AIRouteConfig.task_code == 'block_explain')).enabled = False
        db.commit()
    assert enqueue(client, 'block_explain', context(client).json()['id']).status_code == 409
    available = client.get('/v3/ai/availability?task_code=block_explain').json()
    assert not available['enabled'] and not available['available'] and 'выключена' in available['reason']
    assert ready_anomalies(client, seeded)['items'] == []
    assert client.get('/v3/insights/anomalies?days=29').status_code == 422
    assert client.get('/v3/ai/jobs/latest', params={'task_code': 'price_advice', 'subject_id': 'sku'}).json()['job'] is None
    app.dependency_overrides[actor] = lambda: user(role='marketplace_manager', identity='local:i12-manager')
    assert enqueue(client, 'price_advice', 'sku').status_code == 403
    assert enqueue(client, 'article_suggest', '*').status_code == 403
    app.dependency_overrides[actor] = lambda: WHO
    with Session(seeded) as db:
        db.add(AIBudget(tenant_id='p9', scope='task', scope_key='price_advice', monthly_limit=0, monthly_limit_units=0)); db.commit()
    assert 'бюджет' in enqueue(client, 'price_advice', 'sku').json()['detail']
    assert not client.get('/v3/ai/availability?task_code=price_advice').json()['available']


def test_invented_numbers_category_direction_and_price_guards(client, seeded):
    ctx = context(client).json()['id']
    identity = enqueue(client, 'block_explain', ctx).json()['id']
    assert run(seeded, identity, {**EXPLANATION, 'summary': 'Рост на 999999'})['status'] == 'failed'
    block_ai.validate({'value': '1 250,50'}, block_ai.Explanation(**{**EXPLANATION, 'summary': 'Значение 1250.50'}))
    with pytest.raises(ValueError): block_ai.validate({'value': 10}, block_ai.Explanation(**{**EXPLANATION, 'summary': 'Значение 20'}))
    with Session(seeded) as db:
        facts = article_suggest.source(db, WHO, '*')
        assert '500' not in json.dumps(facts) and 'amount' not in json.dumps(facts)
        for code in ('invented', 'marketplace_income'):
            with pytest.raises(ValueError):
                article_suggest.validate(facts, article_suggest.Suggestions(items=[article_suggest.Item(label='зюзюбрик', category_code=code, confidence=.9, why='Проверить')]))
    for patch in ({'price': '116'}, {'provider': 'ozon'}, {'price': '40', 'action': 'lower'}, {'price': '99', 'action': 'raise'}):
        with pytest.raises(ValueError): price_advice.validate({'channels': [CHANNEL]}, price_advice.Advice(**{**PRICE, **patch}))
    with pytest.raises(ValueError): price_advice.validate({'channels': [{**CHANNEL, 'cost': None}]}, price_advice.Advice(**PRICE))
    identity = enqueue(client, 'price_advice', 'sku').json()['id']
    assert run(seeded, identity, {**PRICE, 'price': '116'})['status'] == 'failed'


def test_ai_article_fallback_is_only_a_suggestion(client, seeded):
    identity = enqueue(client, 'article_suggest', '*').json()['id']
    result = run(seeded, identity, {'items': [{'label': 'зюзюбрик', 'category_code': 'rent', 'confidence': .9, 'why': 'Нужна проверка'}]})
    assert result['status'] == 'done'
    with Session(seeded) as db:
        item = finance_new_articles.unknown(db, WHO)[0]
        assert item['suggestion']['source'] == 'ai' and item['suggestion']['category_code'] == 'rent'
        assert db.scalar(select(OpexEntry)).kind == 'unclassified'


def test_price_apply_creates_only_human_task_and_is_idempotent(client, seeded, monkeypatch):
    identity = enqueue(client, 'price_advice', 'sku').json()['id']
    assert run(seeded, identity, PRICE)['status'] == 'done'
    # Keep the actual existing human-task flow, with only its read model mocked.
    monkeypatch.setattr(price_advice.price_preview_v2, 'preview', lambda *a: {'name': 'Товар', 'channels': [{**CHANNEL, 'name': 'WB'}], 'history': []})
    assert client.post(f'/v3/ai/jobs/{identity}/apply-price', json={'confirmed': False}).status_code == 422
    r = client.post(f'/v3/ai/jobs/{identity}/apply-price', json={'confirmed': True})
    assert r.status_code == 201, r.text
    assert client.post(f'/v3/ai/jobs/{identity}/apply-price', json={'confirmed': True}).json() == r.json()
    with Session(seeded) as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 1
        assert db.get(SKU, 'sku').price == 100
        assert db.get(AIJob, identity).decision == 'accepted'


def test_anomalies_control_case_complete_days_money_rights_stock_and_daily_audit(client, seeded, monkeypatch):
    # The signal logic under test, not the MP2 provisional-day lag (tests/test_mp2.py covers it).
    from apps.api.services import sales_settlement
    monkeypatch.setattr(sales_settlement, 'cutoffs', lambda db, tenant, at=None: dict.fromkeys(('wb', 'ozon', 'ym'), at or sales_settlement.today()))
    end = anomalies.today()-timedelta(days=1)
    with Session(seeded) as db:
        db.add(MarketplaceAccount(id='a', tenant_id='p9', provider='wb', account_key='test', label='WB', secret_ref='unused'))
        db.add(MarketplaceOffer(tenant_id='p9', account_id='a', external_sku='offer', sku_id='sku', unit_factor=1))
        for i in range(29):
            # Mean prior units 10; population sd 1. Today's 20 => z = 10.
            units = 20 if i == 0 else 9 if i % 2 else 11
            db.add(Fact(tenant_id='p9', day=end-timedelta(days=i), provider='wb', account_id='a', sku_id='sku',
                offer='offer', grain='offer', units=units, revenue_operational=units*100,
                complete_mask=BITS['units']|BITS['revenue_operational']))
        for offset, value in ((-3, 10000), (-2, 10000), (-1, 10000), (0, 30001)):
            month = anomalies.month_shift(end.replace(day=1), offset)
            db.add(OpexEntry(tenant_id='p9', day=month, period=month, amount=value, category='Аренда', category_code='rent',
                kind='opex', direction='out', created_by='test'))
        for day, qty in ((end-timedelta(days=1), 5), (end, 0)):
            db.add(MarketplaceSnapshot(tenant_id='p9', account_id='a', job_id=str(day), kind='stocks',
                captured_at=datetime.combine(day, datetime.min.time(), timezone.utc)+timedelta(hours=12),
                payload={'offers': ['offer'], 'rows': [{'sku': 'offer', 'kind': 'stocks', 'quantity': qty}]}))
        db.commit()
    full = ready_anomalies(client, seeded)['items']
    assert {r['metric'] for r in full} == {'units', 'revenue', 'expense', 'stock'}
    assert next(r for r in full if r['metric'] == 'units')['z'] == 10
    manager = user(role='marketplace_manager', identity='local:i12-manager')
    app.dependency_overrides[actor] = lambda: manager
    restricted = ready_anomalies(client, seeded, manager)['items']
    assert {r['metric'] for r in restricted} == {'units', 'stock'}
    assert '30001' not in json.dumps(restricted) and 'revenue' not in json.dumps(restricted)
    assert anomalies.tick(seeded)['found'] == 4
    assert anomalies.tick(seeded)['found'] == 0
    with Session(seeded) as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'anomaly.found')) == 4
        row = db.scalar(select(Fact).where(Fact.day == end-timedelta(days=2)))
        row.complete_mask = 0; db.commit()
        assert not any(r['kind'] == 'sales' for r in anomalies.calculate(db, WHO)['items'])


def test_telegram_comment_uses_task_with_exact_report_and_no_send(client, seeded):
    report = {'since': '2026-11-09', 'until': '2026-11-15', 'previous_since': '2026-11-02', 'previous_until': '2026-11-08',
              'complete': True, 'total': {'name': 'WB', 'now': 100, 'change': 0},
              'channels': [{'provider': 'wb', 'name': 'WB', 'now': 100, 'change': 0, 'complete': True, 'leaders': []}],
              'title': 'Продажи', 'comparison_enabled': True}
    value = 'Продажи по доступным площадкам без изменений. Данные загружены полностью.'
    model = Model({'comment': value})
    assert telegram_ai.comment(seeded, WHO, report, {'local_fixture': model}) == value
    assert telegram_ai.comment(seeded, WHO, report, {'local_fixture': model}) == value and model.calls == 1
    text = tg.plain_html({**report, 'comment': value})
    assert value in text
    with Session(seeded) as db:
        db.scalar(select(AIRouteConfig).where(AIRouteConfig.task_code == 'weekly_comment')).enabled = False; db.commit()
    assert telegram_ai.comment(seeded, WHO, report, {'local_fixture': model}) is None
    assert value not in tg.plain_html(report)


def test_batch_bound_and_unknown_job_status(client, seeded):
    assert client.post('/v3/feedback/drafts/batch', json={'ids': ['x']*51, 'request_key': str(uuid4())}).status_code == 422
    assert client.post('/v3/feedback/drafts/batch', json={'ids': [], 'request_key': str(uuid4())}).status_code == 422
    assert client.get('/v3/ai/jobs/missing').status_code == 404


def test_batch_queues_review_and_question_atomically_without_publication(client, seeded):
    from apps.api.workspace_models import Review
    from apps.api.marketplace_work_models import MarketplaceFact
    from apps.api.mp_action_models import MPAction
    with Session(seeded) as db:
        db.add(Review(id='i12-review', tenant_id='p9', source_id='review', channel='WB', sku_id='sku',
            text='Хороший товар', rating=5, safety_flag=False))
        db.add(MarketplaceAccount(id='reviews', tenant_id='p9', provider='wb', account_key='reviews', label='WB', secret_ref='unused'))
        db.add(MarketplaceOffer(tenant_id='p9', account_id='reviews', external_sku='offer', sku_id='sku', unit_factor=1))
        db.add(MarketplaceFact(id='i12-question', tenant_id='p9', account_id='reviews', source_id='question', external_sku='offer',
            kind='questions', category='new', day=anomalies.today(), raw={'text': 'Как хранить товар?'}, payload_hash='synthetic', job_id='fixture'))
        db.commit()
    body = {'ids': ['review:i12-review', 'fact:i12-question'], 'request_key': str(uuid4())}
    response = client.post('/v3/feedback/drafts/batch', json=body)
    assert response.status_code == 202, response.text
    jobs = response.json()['items']
    assert [r['task_code'] for r in jobs] == ['review_reply', 'question_answer']
    for job in jobs: assert run(seeded, job['id'], {'text': 'Спасибо за обращение! Проверим ваш комментарий.', 'missing': []})['status'] == 'done'
    assert [r['id'] for r in client.post('/v3/feedback/drafts/batch', json=body).json()['items']] == [r['id'] for r in jobs]
    failed = client.post('/v3/feedback/drafts/batch', json={'ids': ['review:i12-review', 'review:missing'], 'request_key': str(uuid4())})
    assert failed.status_code == 404
    with Session(seeded) as db:
        assert db.scalar(select(func.count()).select_from(AIJob)) == 2
        assert db.scalar(select(func.count()).select_from(MPAction)) == 0
        assert db.get(Review, 'i12-review').draft == ''
    app.dependency_overrides[actor] = lambda: user(role='viewer')
    assert client.post('/v3/feedback/drafts/batch', json=body).status_code == 403


@pytest.mark.parametrize('method,path,body', [
    ('GET', '/v3/ai/availability?task_code=block_explain', None),
    ('POST', '/v3/ai/block-context', {'block_id': 'x', 'title': 'x', 'period': '', 'values': []}),
    ('POST', '/v3/ai/jobs', {'task_code': 'article_suggest', 'subject_id': '*', 'idempotency_key': 'no-auth-key'}),
    ('GET', '/v3/ai/jobs/latest?task_code=article_suggest&subject_id=*', None),
    ('GET', '/v3/ai/jobs/missing', None),
    ('POST', '/v3/ai/jobs/missing/apply-price', {'confirmed': True}),
    ('GET', '/v3/insights/anomalies', None),
    ('POST', '/v3/feedback/drafts/batch', {'ids': ['x'], 'request_key': str(uuid4())}),
])
def test_every_new_endpoint_requires_identity(client, seeded, method, path, body):
    app.dependency_overrides.pop(actor)
    assert client.request(method, path, json=body).status_code == 401


def test_budget_labels_hide_user_hash(client, seeded):
    app.dependency_overrides[actor] = lambda: {**WHO, 'roles': ['admin']}
    with Session(seeded) as db:
        db.add(AIBudget(tenant_id='p9', scope='user', scope_key=user_key('local:i12-manager'), monthly_limit=10, monthly_limit_units=100000)); db.commit()
    r = client.get('/v3/settings/ai/admin')
    assert r.status_code == 200, r.text
    budget = next(b for b in r.json()['budgets'] if b['scope'] == 'user')
    assert budget['scope_label'] and user_key('local:i12-manager') not in budget['scope_label']
    app.dependency_overrides[actor] = lambda: user(role='marketplace_manager', identity='local:i12-manager')
    assert client.get('/v3/settings/ai').status_code == 200


@pytest.mark.parametrize('code', ['block_explain', 'anomaly_explain', 'article_suggest', 'price_advice'])
def test_each_task_rejects_invalid_model_schema_and_disabled_route(client, seeded, code):
    subject = {'block_explain': context(client).json()['id'], 'anomaly_explain': str(anomalies.today()-timedelta(days=1)),
               'article_suggest': '*', 'price_advice': 'sku'}[code]
    first = enqueue(client, code, subject)
    assert first.status_code == 202
    result = run(seeded, first.json()['id'], {'unexpected': 'schema violation'})
    assert result['status'] == 'failed' and result['result'] is None
    with Session(seeded) as db:
        db.scalar(select(AIRouteConfig).where(AIRouteConfig.task_code == code)).enabled = False; db.commit()
    assert enqueue(client, code, subject).status_code == 409


def test_fresh_rights_protect_completed_personal_and_weekly_drafts(client, seeded):
    ctx = context(client).json()['id']
    identity = enqueue(client, 'block_explain', ctx).json()['id']
    assert run(seeded, identity, EXPLANATION)['status'] == 'done'
    with Session(seeded) as db:
        db.get(LocalAccount, 'i12-head').roles = ['marketplace_manager']; db.commit()
    app.dependency_overrides[actor] = lambda: {**WHO, 'roles': ['marketplace_manager']}
    assert client.get('/v3/ai/jobs/'+identity).status_code == 403
    assert enqueue(client, 'weekly_comment', str(anomalies.today())).status_code == 403


def test_empty_price_and_article_facts_and_salary_exclusion(client, seeded, monkeypatch):
    monkeypatch.setattr(price_advice.price_preview_v2, 'preview', lambda *a: {'name': 'Товар', 'channels': [], 'history': []})
    result = enqueue(client, 'price_advice', 'sku')
    assert result.status_code == 409 and 'нет данных' in result.json()['detail']
    with Session(seeded) as db:
        for label in ('ФОТ отдела', 'Зарплата', 'Фотосъёмка'):
            db.add(OpexEntry(tenant_id='p9', day=date(2026,11,1), period=date(2026,11,1), amount=99999,
                category=label, category_code='', kind='unclassified', direction='out', source={'label': label}, created_by='test'))
        db.commit()
        facts = article_suggest.source(db, WHO, '*')
        assert any(r['label'] == 'фотосъемка' for r in facts['labels'])
        assert not any('фот отдела' in r['label'] or 'зарплата' in r['label'] for r in facts['labels'])
        assert '99999' not in json.dumps(facts)
        assert article_suggest.source(db, WHO, 'unknown-source')['labels'] == []


def test_anomalies_reuse_snapshot_until_inputs_change(client, seeded, monkeypatch):
    path = '/v3/insights/anomalies'
    calls = []
    real = anomalies.calculate
    with Session(seeded) as db:
        pk, _ = snapshots.identity(db, WHO, 'anomalies', {'days': 28})
    monkeypatch.setattr(anomalies, 'calculate', lambda db, who, days=28: calls.append(days) or real(db, who, days))
    assert client.get(path).status_code == 202
    assert client.get(path).status_code == 202
    assert calls == []
    assert snapshots.refresh(seeded, pk)
    initial = client.get(path)
    assert initial.status_code == 200
    assert client.get(path).json() == initial.json()
    assert calls == [28]
    with Session(seeded) as db:
        db.add(Fact(tenant_id='p9', day=anomalies.today()-timedelta(days=1), provider='wb', account_id='a', sku_id='sku',
                    offer='offer', grain='offer', units=1, revenue_operational=100,
                    complete_mask=BITS['units'] | BITS['revenue_operational']))
        db.get(PlatformReadSnapshot, pk).computed_at = now()-snapshots.MIN_REFRESH
        db.commit()
    stale = client.get(path)
    assert stale.status_code == 200 and stale.headers['X-Snapshot-Refreshing'] == 'true'
    assert stale.json() == initial.json() and calls == [28]
    assert snapshots.refresh(seeded, pk)
    assert calls == [28, 28]
    assert 'X-Snapshot-Refreshing' not in client.get(path).headers


def test_anomalies_fallback_uses_today_actor_scope_and_same_period(client, seeded):
    path = '/v3/insights/anomalies'
    yesterday = now() - timedelta(days=1)
    pk = snapshots.enqueue(seeded, WHO, 'anomalies', {'days': 28}, at=yesterday)
    previous = {'items': [], 'reason': 'сводка за вчера'}
    with Session(seeded) as db:
        row = db.get(PlatformReadSnapshot, pk)
        row.payload, row.computed_at, row.requested_at = previous, yesterday, None
        db.commit()
    response = client.get(path)
    assert response.status_code == 200 and response.headers['X-Snapshot-Refreshing'] == 'true'
    assert response.json() == previous
    assert client.get(path + '?days=7').status_code == 202
    app.dependency_overrides[actor] = lambda: user(role='marketplace_manager', identity='local:i12-manager')
    assert client.get(path).status_code == 202
    app.dependency_overrides[actor] = lambda: {**WHO, 'tenant_id': 'foreign'}
    assert client.get(path).status_code == 202


def test_snapshot_worker_keeps_ai_block_context(client, seeded):
    """Prod 26.11: the read-snapshot worker refreshed AI block contexts as snapshots, failed the
    ACL key check and deleted them ~100 s later, so finished explanations answered 404."""
    from apps.api.services import platform_snapshots
    ctx = context(client).json()['id']
    job = enqueue(client, 'block_explain', ctx).json()['id']
    assert run(seeded, job, EXPLANATION)['status'] == 'done'
    with Session(seeded) as db:
        row = db.get(PlatformReadSnapshot, ('p9', block_ai.KIND, ctx))
        row.computed_at = now() - timedelta(hours=2); db.commit()
    platform_snapshots.tick(seeded)
    assert platform_snapshots.refresh(seeded, ('p9', block_ai.KIND, ctx)) is False
    with Session(seeded) as db:
        assert db.get(PlatformReadSnapshot, ('p9', block_ai.KIND, ctx)) is not None
    assert client.get('/v3/ai/jobs/'+job).json()['result'] == EXPLANATION
