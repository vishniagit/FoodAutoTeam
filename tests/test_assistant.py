import asyncio
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.ai_models import AIBudget, AICall, AIMonthLedger, AIRouteConfig
from apps.api.assistant_models import AssistantConversation, AssistantMessage
from apps.api.connectors import openai_responses
from apps.api.connectors.http import RateLimitError, TransientError
from apps.api.main import app
from apps.api.models import now
from apps.api.services import assistant as service
from apps.api.services.ai_gateway import units, user_key
from test_api import client, login


@pytest.fixture
def ready(client, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('ASSISTANT_INPUT_RUB_PER_MTOK', '100')
    monkeypatch.setenv('ASSISTANT_OUTPUT_RUB_PER_MTOK', '400')
    login(client)
    response = client.post('/v3/team/knowledge', json={'code': 'guide-settings', 'title': 'Настройки', 'owner': 'Администратор',
        'source_ref': 'docs/knowledge/blocks/09-settings.md', 'effective_from': '2026-01-01', 'review_on': '2027-12-31',
        'access_roles': ['admin', 'head'], 'sections': [
            {'key': 'rules', 'title': 'Правила сигналов', 'text': 'Правило включают на экране /settings/rules: выберите режим и порог.'},
            {'key': 'roles', 'title': 'Роли и права', 'text': 'Роль сотруднику назначают в разделе Команда → Люди.'}]})
    assert response.status_code == 201, response.text
    login(client, 'admin')
    configure_assistant()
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


def configure_assistant(limit=Decimal('100')):
    with database() as db:
        db.add(AIRouteConfig(tenant_id='demo', task_code=service.TASK, data_class=service.DATA_CLASS,
                            provider=service.provider(), model=service.model(), region='foreign',
                            timeout_seconds=service.ROUTE_TIMEOUT, enabled=True))
        for scope, key in (('task', service.TASK), ('tenant', '*'), ('user', user_key('demo:admin'))):
            db.add(AIBudget(tenant_id='demo', scope=scope, scope_key=key,
                            monthly_limit=limit, monthly_limit_units=units(limit)))
        db.commit()


def test_head_and_administrator_use_the_assistant(client):
    assert client.get('/assistant/status').status_code == 401
    for role in ('buyer', 'finance', 'viewer'):
        login(client, role)
        assert client.get('/assistant/status').status_code == 403
        assert ask(client).status_code == 403
    login(client, 'head')  # owner decision 17.11.2026
    assert client.get('/assistant/status').status_code == 200
    login(client, 'admin')
    status = client.get('/assistant/status').json()
    assert status['available'] is False and status['retention_days'] == 30


def test_existing_configuration_cannot_run_without_server_key_and_prices(client, monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    login(client, 'admin')
    configure_assistant()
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
    with database() as db:
        budget = db.scalar(select(AIBudget).where(AIBudget.scope == 'task'))
        budget.monthly_limit = Decimal('0.01')
        budget.monthly_limit_units = units(budget.monthly_limit)
        db.commit()
    response = ask(ready)
    assert response.status_code == 409 and 'бюджет' in response.json()['detail']


def test_disabled_assistant_does_not_call_the_model(ready, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(openai_responses, 'create_response', fake)
    with database() as db:
        service.route_row(db, 'demo').enabled = False
        db.commit()
    assert ask(ready).status_code == 409 and fake.requests == []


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


@pytest.fixture
def codex(client, monkeypatch, tmp_path):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setenv('ASSISTANT_PROVIDER', 'codex')
    monkeypatch.setenv('ASSISTANT_CODEX_BIN', '/bin/true')
    monkeypatch.setenv('ASSISTANT_CODEX_TMPDIR', str(tmp_path / 'codex'))
    login(client)
    assert client.post('/v3/team/knowledge', json={'code': 'guide-settings', 'title': 'Настройки', 'owner': 'Администратор',
        'source_ref': 'docs/knowledge/blocks/09-settings.md', 'effective_from': '2026-01-01', 'review_on': '2027-12-31',
        'access_roles': ['admin'], 'sections': [{'key': 'rules', 'title': 'Правила сигналов',
            'text': 'Правило включают на экране /settings/rules: выберите режим и порог.'}]}).status_code == 201
    login(client, 'admin')
    status = client.get('/assistant/status').json()
    assert status['provider'] == 'codex' and status['configurable'] and not status['available']
    configure_assistant(limit=Decimal('1'))
    return client


def test_codex_answers_from_prefetched_help_and_data_without_a_bill(codex, monkeypatch):
    from apps.api.connectors import codex_cli
    prompts = []
    async def complete(prompt, timeout, model):
        prompts.append(prompt)
        return 'Все правила выключены. Включите их на /settings/rules.', {'input_tokens': 900, 'output_tokens': 40}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    response = ask(codex, 'Какие правила сигналов сейчас выключены? Пишите на ivan@example.com')
    assert response.status_code == 200, response.text
    reply = response.json()['message']
    assert reply['text'].startswith('Все правила выключены')
    assert {source['title'] for source in reply['sources']} == {'Настройки → Правила сигналов', 'Правила сигналов и потоки данных',
                                                                'Пороги правил автоматизации'}
    prompt = prompts[0]
    assert 'выберите режим и порог' in prompt and '"rules"' in prompt and 'Не запускай команды' in prompt
    assert 'ivan@example.com' not in prompt and '[EMAIL]' in prompt
    with database() as db:
        row = db.scalar(select(AICall).where(AICall.task_code == 'system_assistant'))
        assert (row.status, row.provider, row.actual_cost, row.tokens) == ('completed', 'codex', Decimal('0'), 940)
        ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.scope == 'task'))
        assert (ledger.spent_units, ledger.reserved_units) == (0, 0)


def test_codex_failure_is_reported_and_releases_reservation(codex, monkeypatch):
    from apps.api.connectors import codex_cli
    from apps.api.connectors.http import TransientError
    async def complete(prompt, timeout, model): raise TransientError('codex_timeout')
    monkeypatch.setattr(codex_cli, 'complete', complete)
    response = ask(codex)
    assert response.status_code == 502 and 'Codex не ответил' in response.json()['detail']
    with database() as db:
        assert db.scalar(select(AICall)).status == 'failed'


def test_switching_provider_needs_the_assistant_enabled_again(codex, monkeypatch):
    monkeypatch.setenv('ASSISTANT_PROVIDER', 'openai')
    assert 'Помощник выключен в настройках.' in codex.get('/assistant/status').json()['problems']


def test_sources_follow_question_words_then_page():
    assert service.pick_sources('Почему упала прибыль?', '/sales') == ['pnl', 'finance_overview', 'sales_overview']
    assert service.pick_sources('Какие права у роли дизайнера?', '/settings') == ['settings_roles', 'team_setup', 'settings_overview']
    assert service.pick_sources('Как пригласить сотрудника', '/settings') == ['settings_roles', 'team_setup', 'settings_overview']
    assert service.pick_sources('Что делать?', '/') == ['my_day']
    assert service.pick_sources('Что делать?', '/finance/pnl/manual') == ['pnl']


def test_codex_cli_runs_read_only_in_its_own_directory(tmp_path, monkeypatch):
    from apps.api.connectors import codex_cli
    fake = tmp_path / 'codex'
    fake.write_text('#!/bin/sh\necho "$@" > "$TMPDIR/../args"; cat > /dev/null\n'
        'echo \'{"type":"thread.started","thread_id":"t"}\'\n'
        'echo \'{"type":"item.completed","item":{"id":"i","type":"agent_message","text":"Ответ"}}\'\n'
        'echo \'{"type":"turn.completed","usage":{"input_tokens":5,"output_tokens":2}}\'\n')
    fake.chmod(0o755)
    monkeypatch.setenv('ASSISTANT_CODEX_BIN', str(fake))
    monkeypatch.setenv('ASSISTANT_CODEX_TMPDIR', str(tmp_path / 'work'))
    assert asyncio.run(codex_cli.complete('вопрос')) == ('Ответ', {'input_tokens': 5, 'output_tokens': 2})
    args = (tmp_path / 'work' / 'args').read_text()
    assert '-s read-only' in args and '--ephemeral' in args and '--ignore-user-config' in args
    assert list((tmp_path / 'work').glob('assistant-*')) == []
    fake.write_text('#!/bin/sh\ncat > /dev/null\necho \'{"type":"turn.failed","error":"no auth"}\'\nexit 1\n')
    with pytest.raises(codex_cli.ConnectorError):
        asyncio.run(codex_cli.complete('вопрос'))


def wait_answer(client, call_id, tries=100):
    import time
    for _ in range(tries):
        state = client.get(f'/assistant/answers/{call_id}').json()
        if state['status'] != 'pending': return state
        time.sleep(0.05)
    return state


def test_background_question_returns_at_once_and_the_answer_is_polled(ready, monkeypatch):
    gate = asyncio.Event()
    async def slow(payload, timeout):
        await gate.wait()
        return {'status': 'completed', 'output': [message('Ответ из фона.')], 'usage': {'input_tokens': 1000, 'output_tokens': 100}}
    monkeypatch.setattr(openai_responses, 'create_response', slow)
    key = str(uuid.uuid4())
    response = ready.post('/assistant/ask', json={'question': 'Как включить правило?', 'idempotency_key': key, 'background': True})
    assert response.status_code == 202 and response.json()['status'] == 'pending'
    call_id = response.json()['call_id']
    assert ready.get(f'/assistant/answers/{call_id}').json() == {'status': 'pending'}
    again = ready.post('/assistant/ask', json={'question': 'Как включить правило?', 'idempotency_key': key, 'background': True})
    assert again.status_code == 202 and again.json()['call_id'] == call_id  # a retry does not ask twice
    ready.portal.call(gate.set)
    state = wait_answer(ready, call_id)
    assert state['status'] == 'done' and state['message']['text'] == 'Ответ из фона.'
    conversation = ready.get(f"/assistant/conversations/{state['conversation_id']}").json()
    assert [m['role'] for m in conversation['messages']] == ['user', 'assistant']
    done = ready.post('/assistant/ask', json={'question': 'Как включить правило?', 'idempotency_key': key, 'background': True})
    assert done.status_code == 200 and done.json()['message']['id'] == state['message']['id']


def test_background_failure_and_a_lost_answer_are_reported_to_the_poll(ready, monkeypatch):
    monkeypatch.setattr(openai_responses, 'create_response', Fake(RateLimitError('openai_rate_limit', 429)))
    response = ask(ready, background=True)
    assert response.status_code == 202
    state = wait_answer(ready, response.json()['call_id'])
    assert state['status'] == 'failed' and 'Лимит' in state['error']
    with database() as db:
        row = db.get(AICall, response.json()['call_id'])
        row.status, row.failure_code, row.created_at = 'reserved', None, now() - timedelta(minutes=11)
        db.commit()
    assert 'перезапускался' in ready.get(f"/assistant/answers/{response.json()['call_id']}").json()['error']
    login(ready, 'head')  # may use the assistant, but another person's answer is not found
    assert ready.get(f"/assistant/answers/{response.json()['call_id']}").status_code == 404
