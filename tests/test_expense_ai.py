"""AI8 expense_classify: proposals only for rows rules/history cannot classify; payroll never sent."""
import asyncio
from decimal import Decimal
from uuid import uuid4
import socket
import pytest
from sqlalchemy.orm import Session, sessionmaker
from test_platform_finance_input import client as base_client, expense, grant
from apps.api.domains.platform_v3 import expenses
from apps.api.opex_models import CashRule
from apps.api.services import ai_jobs, expense_ai


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs): raise AssertionError('external network forbidden')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)


@pytest.fixture
def client(base_client):
    from apps.api.ai_models import AIRouteConfig
    base_client.app.include_router(expenses.router, prefix='/v3')
    with Session(base_client.app.state.engine) as db:
        db.add(AIRouteConfig(tenant_id='p14', task_code='expense_classify', data_class='internal', provider='mock', model='mock', enabled=True))
        db.commit()
    return base_client


def run_with(client, identity, payload, seen):
    from apps.api.services.ai_gateway import ProviderResult
    class Mock:
        name = 'mock'; region = 'local'
        async def invoke(self, request, model):
            seen.append(request.input_text)
            return ProviderResult(payload=payload(request.input_text) if callable(payload) else payload, cost=Decimal(0), tokens=1)
    factory = sessionmaker(client.app.state.engine)
    with factory() as db: assert ai_jobs.claim(db) == identity
    asyncio.run(ai_jobs.run(factory, {'mock': Mock()}, identity))


def unclassified(client, **kw):
    r = client.post('/v3/expenses', json=expense(kind='unclassified', category_code='', **kw))
    assert r.status_code == 201, r.text
    return r.json()


def test_ai_proposals_fill_only_gaps_and_flow_into_accept(client):
    by_rule = unclassified(client, counterparty='Арендодатель')
    open_row = unclassified(client, counterparty='ООО Типография', note='Печать этикеток')
    with Session(client.app.state.engine) as db:
        db.add(CashRule(tenant_id='p14', match_text='арендодатель', category_code='rent', kind='opex')); db.commit()
    job = client.post('/v3/expenses/ai-classify', json={'period': '2026-11', 'request_key': str(uuid4())})
    assert job.status_code == 202, job.text
    seen = []
    run_with(client, job.json()['id'], {'items': [{'id': open_row['id'], 'category_code': 'design', 'confidence': 'high',
                                                    'reason': 'Печать этикеток — упаковка'}]}, seen)
    assert open_row['id'] in seen[0] and by_rule['id'] not in seen[0]  # rule-covered rows are not sent
    status = client.get('/v3/expenses/ai-classify/' + job.json()['id']).json()
    assert status['status'] == 'done' and status['proposals'] == 1, status
    items = {i['expense']['id']: i for i in client.get('/v3/expenses/suggestions?period=2026-11').json()['items']}
    ai = items[open_row['id']]['suggestion']
    assert ai['source'] == 'ai' and ai['category_code'] == 'design' and ai['explanation'].startswith('ИИ:')
    assert items[by_rule['id']]['suggestion']['source'] == 'rule'
    body = {'items': [{'id': open_row['id'], 'version': open_row['version']}], 'minimum_confidence': .8}
    preview = client.post('/v3/expenses/suggestions/preview', json=body)
    assert preview.status_code == 200, preview.text
    assert client.post('/v3/expenses/suggestions/accept', json={**body, 'preview_hash': preview.json()['preview_hash']}).status_code == 200


def test_unknown_or_salary_category_is_dropped(client):
    row = unclassified(client, counterparty='Неизвестно')
    job = client.post('/v3/expenses/ai-classify', json={'period': '2026-11', 'request_key': str(uuid4())}).json()
    seen = []
    run_with(client, job['id'], {'items': [{'id': row['id'], 'category_code': 'salary', 'confidence': 'high', 'reason': 'Похоже на зарплату'}]}, seen)
    assert '"salary"' not in seen[0].split('"expenses"')[0]  # salary is not offered as a category
    items = {i['expense']['id']: i for i in client.get('/v3/expenses/suggestions?period=2026-11').json()['items']}
    assert items.get(row['id'], {}).get('suggestion') is None


def test_payroll_rows_never_sent(client):
    grant(client)
    salary = client.post('/v3/expenses', json=expense(kind='salary', category_code='salary', counterparty='Сотрудник')).json()
    plain = unclassified(client, counterparty='Сервис')
    job = client.post('/v3/expenses/ai-classify', json={'period': '2026-11', 'request_key': str(uuid4())}).json()
    seen = []
    run_with(client, job['id'], {'items': []}, seen)
    assert plain['id'] in seen[0] and salary['id'] not in seen[0] and 'Сотрудник' not in seen[0]


def test_nothing_to_classify_and_validation(client):
    client.app.state.user = {**client.app.state.user, 'tenant_id': 'empty'}
    r = client.post('/v3/expenses/ai-classify', json={'period': '2026-11', 'request_key': str(uuid4())})
    assert r.status_code == 409
    assert client.post('/v3/expenses/ai-classify', json={'period': '2026-13', 'request_key': str(uuid4())}).status_code == 422
    with pytest.raises(ValueError):
        expense_ai.check(expense_ai.Proposals.model_validate({'items': [
            {'id': 'a', 'category_code': 'rent', 'confidence': 'low', 'reason': 'abc'},
            {'id': 'a', 'category_code': 'rent', 'confidence': 'low', 'reason': 'abc'}]}))
