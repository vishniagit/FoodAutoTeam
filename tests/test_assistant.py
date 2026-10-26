import asyncio
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.ai_models import AICall, AIMonthLedger
from apps.api.assistant_models import AssistantConversation, AssistantMessage
from apps.api.connectors import openai_responses
from apps.api.connectors.http import RateLimitError, TransientError
from apps.api.main import app
from apps.api.models import now
from apps.api.services import assistant as service
from test_api import client, login


@pytest.fixture
def ready(client, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('ASSISTANT_INPUT_RUB_PER_MTOK', '100')
    monkeypatch.setenv('ASSISTANT_OUTPUT_RUB_PER_MTOK', '400')
    login(client)
    response = client.post('/knowledge', json={'code': 'guide-settings', 'title': 'Настройки', 'owner': 'Администратор',
        'source_ref': 'docs/knowledge/blocks/09-settings.md', 'effective_from': '2026-01-01', 'review_on': '2027-12-31',
        'access_roles': ['admin', 'head'], 'sections': [
            {'key': 'rules', 'title': 'Правила сигналов', 'text': 'Правило включают на экране /settings/rules: выберите режим и порог.'},
            {'key': 'roles', 'title': 'Роли и права', 'text': 'Роль сотруднику назначают в разделе Команда → Люди.'}]})
    assert response.status_code == 201, response.text
    login(client, 'admin')
    assert client.put('/assistant/settings', json={'enabled': True, 'monthly_limit': '100', 'route_version': 0}).status_code == 200
    return client


class Fake:
    """Scripted Responses API: each entry is a list of output items or an exception."""
    def __init__(self, *rounds):
        self.rounds, self.requests = list(rounds), []

    async def __call__(self, payload, timeout):
        self.requests.append(json.loads(json.dumps(payload)))
        step = self.rounds.pop(0)
        if isinstance(step, Exception): raise step
        return {'status': 'completed', 'output': step, 'usage': {'input_tokens': 1000, 'output_tokens': 100}}


def call(name, arguments, identity='call_1'):
    return {'type': 'function_call', 'call_id': identity, 'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)}


def message(text):
    return {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': text}]}


def ask(client, question='Как включить правило?', **extra):
    return client.post('/assistant/ask', json={'question': question, 'page': '/settings', 'idempotency_key': str(uuid.uuid4()), **extra})


def database():
    return Session(app.state.engine)


def test_only_administrator_uses_the_assistant(client):
    assert client.get('/assistant/status').status_code == 401
    for role in ('head', 'buyer', 'finance', 'viewer'):
        login(client, role)
        assert client.get('/assistant/status').status_code == 403
        assert ask(client).status_code == 403
    login(client, 'admin')
    status = client.get('/assistant/status').json()
    assert status['available'] is False and status['retention_days'] == 30


def test_cannot_enable_without_server_key_and_prices(client, monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    login(client, 'admin')
    response = client.put('/assistant/settings', json={'enabled': True, 'monthly_limit': '100', 'route_version': 0})
    assert response.status_code == 409
    assert ask(client).status_code == 409


def test_answer_reads_help_and_data_and_settles_budget(ready, monkeypatch):
    fake = Fake([call('read_help', {'ids': ['guide-settings#rules']}),
                 call('read_data', {'source': 'settings_overview', 'since': None, 'until': None}, 'call_2')],
                [message('Откройте /settings/rules и выберите режим.')])
    monkeypatch.setattr(openai_responses, 'create_response', fake)
    response = ask(ready)
    assert response.status_code == 200, response.text
    reply = response.json()['message']
    assert reply['text'] == 'Откройте /settings/rules и выберите режим.'
    assert {'kind': 'help', 'title': 'Настройки → Правила сигналов', 'href': '/team/knowledge?doc=guide-settings#kb-rules'} in reply['sources']
    assert {'kind': 'data', 'title': 'Правила сигналов и потоки данных', 'href': '/settings'} in reply['sources']
    first, second = fake.requests
    assert first['tools'] == service.TOOLS and first['model'] == 'gpt-6.1-sol'
    assert 'guide-settings#rules — Настройки → Правила сигналов' in first['instructions']
    assert '/settings' in first['instructions']
    outputs = [item for item in second['input'] if item.get('type') == 'function_call_output']
    assert 'выберите режим и порог' in outputs[0]['output']
    assert json.loads(outputs[1]['output'])['data']['rules']
    # Two rounds × (1000 in × 100 ₽ + 100 out × 400 ₽) per million tokens.
    with database() as db:
        row = db.scalar(select(AICall).where(AICall.task_code == 'system_assistant'))
        assert (row.status, row.actual_cost, row.tokens, row.provider) == ('completed', Decimal('0.2800'), 2200, 'openai')
        ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.scope == 'task'))
        assert (ledger.spent_units, ledger.reserved_units) == (2800, 0)
    status = ready.get('/assistant/status').json()
    assert status['available'] and status['budget']['spent'] == '0.2800'


def test_follow_up_sends_history_and_retry_returns_saved_answer(ready, monkeypatch):
    fake = Fake([message('Первый ответ.')], [message('Второй ответ.')])
    monkeypatch.setattr(openai_responses, 'create_response', fake)
    key = str(uuid.uuid4())
    first = ready.post('/assistant/ask', json={'question': 'Первый вопрос', 'idempotency_key': key}).json()
    again = ready.post('/assistant/ask', json={'question': 'Первый вопрос', 'idempotency_key': key})
    assert again.status_code == 200 and again.json()['message']['id'] == first['message']['id']
    assert len(fake.requests) == 1
    ask(ready, 'Второй вопрос', conversation_id=first['conversation_id'])
    assert fake.requests[1]['input'] == [{'role': 'user', 'content': 'Первый вопрос'}, {'role': 'assistant', 'content': 'Первый ответ.'},
                                         {'role': 'user', 'content': 'Второй вопрос'}]
    history = ready.get('/assistant/conversations').json()['items']
    assert [item['title'] for item in history] == ['Первый вопрос']
    texts = [item['text'] for item in ready.get('/assistant/conversations/' + first['conversation_id']).json()['messages']]
    assert texts == ['Первый вопрос', 'Первый ответ.', 'Второй вопрос', 'Второй ответ.']


def test_question_contacts_are_masked_before_sending(ready, monkeypatch):
    fake = Fake([message('Готово.')])
    monkeypatch.setattr(openai_responses, 'create_response', fake)
    ask(ready, 'Напиши ivan@example.com или +7 912 345-67-89')
    assert fake.requests[0]['input'][-1]['content'] == 'Напиши [EMAIL] или [PHONE]'


def test_personal_fields_are_removed_from_data():
    data = {'tasks': [{'title': 'Проверить цены', 'assignee_name': 'Иван Петров', 'assignee_id': 'u1', 'status': 'open'}],
            'note': 'Звоните 8 (912) 345-67-89'}
    cleaned = service.redact(data)
    assert cleaned['tasks'] == [{'title': 'Проверить цены', 'status': 'open'}]
    assert cleaned['note'] == 'Звоните [PHONE]'
    # Team setup lists people at the top level; that source drops the list entirely.
    assert service.redact({'items': [{'name': 'Иван'}], 'unassigned': 5}, ('items',)) == {'unassigned': 5}


def test_data_reads_keep_the_callers_rights(client):
    login(client, 'viewer')
    headers = {'cookie': '; '.join(f'{key}={value}' for key, value in client.cookies.items())}
    result = asyncio.run(service.read_data(app, headers, 'finance_overview'))
    assert result == {'error': 'Недостаточно прав на этот раздел'}
    assert asyncio.run(service.read_data(app, {}, 'settings_overview')) == {'error': 'Недостаточно прав на этот раздел'}
    assert 'error' in asyncio.run(service.read_data(app, headers, 'pnl', '2026-10-31', '2026-10-01'))


def test_conversations_are_private_and_expire_after_30_days(ready, monkeypatch):
    monkeypatch.setattr(openai_responses, 'create_response', Fake([message('Ответ.')]))
    mine = ask(ready).json()['conversation_id']
    with database() as db:
        other = AssistantConversation(tenant_id='demo', owner_id='local:someone', title='Чужой')
        foreign = AssistantConversation(tenant_id='other', owner_id='demo:admin', title='Другая организация')
        old = AssistantConversation(tenant_id='demo', owner_id='demo:admin', title='Старый', updated_at=now() - timedelta(days=31))
        db.add_all([other, foreign, old]); db.flush()
        db.add(AssistantMessage(tenant_id='demo', conversation_id=old.id, role='user', text='старое', sources=[]))
        db.commit()
        other_id, foreign_id, old_id = other.id, foreign.id, old.id
    assert ready.get('/assistant/conversations/' + other_id).status_code == 404
    assert ready.get('/assistant/conversations/' + foreign_id).status_code == 404
    assert ask(ready, conversation_id=other_id).status_code == 404
    assert [item['id'] for item in ready.get('/assistant/conversations').json()['items']] == [mine]
    with database() as db:
        assert db.get(AssistantConversation, old_id) is None
        assert not db.scalars(select(AssistantMessage).where(AssistantMessage.conversation_id == old_id)).all()
    assert ready.delete('/assistant/conversations/' + mine).json() == {'deleted': True}
    assert ready.get('/assistant/conversations').json()['items'] == []


def test_rating_an_answer(ready, monkeypatch):
    monkeypatch.setattr(openai_responses, 'create_response', Fake([message('Ответ.')]))
    reply = ask(ready).json()['message']
    assert ready.put(f"/assistant/messages/{reply['id']}/rating", json={'rating': -1}).json()['rating'] == -1
    assert ready.put(f"/assistant/messages/{reply['id']}/rating", json={'rating': 2}).status_code == 422


def test_provider_failure_releases_reservation(ready, monkeypatch):
    monkeypatch.setattr(openai_responses, 'create_response', Fake(RateLimitError('openai_rate_limit', 429)))
    response = ask(ready)
    assert response.status_code == 502 and 'Лимит' in response.json()['detail']
    with database() as db:
        assert db.scalar(select(AICall)).status == 'failed'
        ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.scope == 'task'))
        assert (ledger.spent_units, ledger.reserved_units) == (0, 0)
    assert ready.get('/assistant/conversations').json()['items'] == []


def test_timeout_keeps_cost_uncertain(ready, monkeypatch):
    monkeypatch.setattr(openai_responses, 'create_response', Fake(TransientError('openai_timeout')))
    assert ask(ready).status_code == 504
    with database() as db:
        assert db.scalar(select(AICall)).status == 'uncertain'


def test_budget_limits_questions(ready, monkeypatch):
    monkeypatch.setattr(openai_responses, 'create_response', Fake([message('Ответ.')]))
    status = ready.get('/assistant/status').json()
    assert ready.put('/assistant/settings', json={'enabled': True, 'monthly_limit': '0.01', 'route_version': status['route_version']}).status_code == 200
    response = ask(ready)
    assert response.status_code == 409 and 'бюджет' in response.json()['detail']


def test_disabled_assistant_does_not_call_the_model(ready, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(openai_responses, 'create_response', fake)
    status = ready.get('/assistant/status').json()
    assert ready.put('/assistant/settings', json={'enabled': False, 'monthly_limit': '100', 'route_version': status['route_version']}).status_code == 200
    assert ask(ready).status_code == 409 and fake.requests == []
    stale = ready.put('/assistant/settings', json={'enabled': True, 'monthly_limit': '100', 'route_version': status['route_version']})
    assert stale.status_code == 409


def test_transport_sends_stateless_request(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    seen = {}
    def handler(request):
        seen.update(url=str(request.url), auth=request.headers['authorization'], body=json.loads(request.content))
        return httpx.Response(200, json={'status': 'completed', 'output': []})
    asyncio.run(openai_responses.create_response({'model': 'm', 'input': []}, transport=httpx.MockTransport(handler)))
    assert seen == {'url': 'https://api.openai.com/v1/responses', 'auth': 'Bearer test-key', 'body': {'model': 'm', 'input': [], 'store': False}}
    def limited(request): return httpx.Response(429, json={})
    with pytest.raises(RateLimitError):
        asyncio.run(openai_responses.create_response({'model': 'm'}, transport=httpx.MockTransport(limited)))


def test_help_search_matches_word_forms():
    sections = {'guide-finance#pnl': {'id': 'guide-finance#pnl', 'document': 'Финансы', 'title': 'Отчёт о прибыли',
        'text': 'Прибыль считается после расходов.', 'href': '/x'}}
    assert service.search_help(sections, 'где посмотреть прибыли')[0]['id'] == 'guide-finance#pnl'
    assert service.search_help(sections, 'склад') == []
