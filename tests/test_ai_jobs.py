"""Queued AI drafts: settings, rights, tenant isolation, validation and decisions."""
import asyncio
import json
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from apps.api.main import app
from apps.api.models import SKU
from apps.api.ai_job_models import AIJob
from apps.api.connectors import codex_cli
from apps.api.services import ai_jobs
from apps.api.services.ai_codex import CodexProvider
from test_api import client, login

GOOD = {'title': 'Гранола с миндалём, хрустящий завтрак', 'description': 'Хрустящая гранола с миндалём для завтрака. ' * 4,
        'highlights': ['Хрустящая', 'С миндалём', 'Для завтрака'], 'missing': ['Состав', 'Масса нетто']}


@pytest.fixture
def codex(monkeypatch):
    state = {'reply': GOOD, 'prompts': []}
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    async def complete(prompt, *, timeout=150.0, model=None):
        state['prompts'].append(prompt)
        return json.dumps(state['reply'], ensure_ascii=False), {'input_tokens': 10, 'output_tokens': 5}
    monkeypatch.setattr(codex_cli, 'complete', complete)
    return state


def sku_id(code='ST-001'):
    with Session(app.state.engine) as db: return db.scalar(select(SKU.id).where(SKU.tenant_id == 'demo', SKU.code == code))


def enable(client):
    login(client, 'admin')
    assert client.put('/v2/ai/tasks/content_draft', json={'enabled': True, 'version': 0}).status_code == 200


def request(client, subject, key='draft-key-0001'):
    return client.post('/v2/ai/jobs', json={'task_code': 'content_draft', 'subject_id': subject, 'idempotency_key': key})


def drain():
    sessions = sessionmaker(bind=app.state.engine)
    while True:
        with sessions() as db: job = ai_jobs.claim(db)
        if job is None: return
        asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job))


def test_only_the_admin_turns_a_task_on_and_a_disabled_task_queues_nothing(client, codex):
    login(client, 'head')
    assert client.put('/v2/ai/tasks/content_draft', json={'enabled': True, 'version': 0}).status_code == 403
    assert request(client, sku_id()).status_code == 409
    enable(client)
    status = client.get('/v2/ai/status').json()
    draft = next(t for t in status['tasks'] if t['code'] == 'content_draft')
    assert status['provider_ready'] and draft['enabled'] and draft['version'] == 1
    assert client.put('/v2/ai/tasks/content_draft', json={'enabled': False, 'version': 0}).status_code == 409


def test_draft_is_queued_once_runs_through_the_gateway_and_waits_for_a_person(client, codex):
    enable(client); login(client, 'product_manager')
    first = request(client, sku_id()); assert first.status_code == 202 and first.json()['status'] == 'queued'
    assert request(client, sku_id(), 'draft-key-0002').json()['id'] == first.json()['id']  # one pending job per product
    drain()
    job = client.get('/v2/ai/jobs/' + first.json()['id']).json()
    assert job['status'] == 'done' and job['result']['title'] == GOOD['title'] and job['decision'] is None
    assert 'Гранола с миндалём' in codex['prompts'][0] and 'ST-001' in codex['prompts'][0]
    assert client.get('/v2/ai/jobs/latest', params={'task_code': 'content_draft', 'subject_id': sku_id()}).json()['job']['id'] == job['id']
    assert client.post(f"/v2/ai/jobs/{job['id']}/decision", json={'decision': 'accepted', 'rating': 1}).status_code == 200
    assert client.post(f"/v2/ai/jobs/{job['id']}/decision", json={'decision': 'rejected'}).status_code == 409
    with Session(app.state.engine) as db:
        stored = db.get(AIJob, job['id'])
        assert stored.call_id and stored.attempts == 1 and stored.decision == 'accepted'


def test_invented_numbers_and_medical_claims_are_rejected(client, codex):
    enable(client); login(client, 'product_manager')
    codex['reply'] = {**GOOD, 'title': 'Гранола с миндалём, 500 г — хрустящий завтрак'}
    job = request(client, sku_id()).json(); drain()
    failed = client.get('/v2/ai/jobs/' + job['id']).json()
    assert failed['status'] == 'failed' and 'числа' in failed['error'] and failed['result'] is None
    codex['reply'] = {**GOOD, 'description': GOOD['description'] + ' Лечит усталость.'}
    job = request(client, sku_id(), 'draft-key-0003').json(); drain()
    assert 'лечит' in client.get('/v2/ai/jobs/' + job['id']).json()['error']


def test_rights_and_tenant_isolation(client, codex):
    enable(client)
    login(client, 'viewer')
    assert request(client, sku_id()).status_code == 403
    login(client, 'product_manager')
    with Session(app.state.engine) as db:
        db.add(SKU(tenant_id='other', code='X-1', name='Чужой товар', category='Снеки', stock=0, price=1, cost=1, channels=[], status='active')); db.commit()
        foreign = db.scalar(select(SKU.id).where(SKU.tenant_id == 'other'))
    assert request(client, foreign).status_code == 404
    with Session(app.state.engine) as db: assert db.scalar(select(AIJob.id)) is None


def test_daily_limit(client, codex, monkeypatch):
    enable(client); login(client, 'product_manager'); monkeypatch.setenv('AI_JOBS_DAILY_LIMIT', '1')
    assert request(client, sku_id()).status_code == 202
    assert request(client, sku_id('ST-002'), 'draft-key-0004').status_code == 429


def test_day_summary_is_personal_and_only_for_today(client, codex):
    from apps.api.services.marketplace_reports import today
    from apps.api.workspace_models import Employee
    with Session(app.state.engine) as db:
        for role in ('head', 'finance'):
            db.add(Employee(tenant_id='demo', subject='demo:'+role, name='Личный вход '+role, roles=[role], active=True))
        db.commit()
    login(client, 'admin')
    assert client.put('/v2/ai/tasks/day_summary', json={'enabled': True, 'version': 0}).status_code == 200
    login(client, 'head')
    ask = lambda subject, key: client.post('/v2/ai/jobs', json={'task_code': 'day_summary', 'subject_id': subject, 'idempotency_key': key})
    assert ask('2020-01-01', 'summary-key-01').status_code == 422
    codex['reply'] = {'headline': 'Вчера продажи шли как обычно', 'points': ['Ozon без изменений', 'Проверьте остатки', 'Следите за полнотой загрузки'], 'first_step': 'Откройте сигналы продаж'}
    job = ask(str(today()), 'summary-key-02').json(); drain()
    done = client.get('/v2/ai/jobs/' + job['id']).json()
    assert done['status'] == 'done' and done['result']['first_step'] == 'Откройте сигналы продаж'
    assert 'Дата сводки' in codex['prompts'][-1]
    login(client, 'finance')  # another person: neither the job nor «latest» leaks the head's summary
    assert client.get('/v2/ai/jobs/' + job['id']).status_code == 404
    assert client.get('/v2/ai/jobs/latest', params={'task_code': 'day_summary', 'subject_id': str(today())}).json()['job'] is None
    assert ask(str(today()), 'summary-key-03').json()['id'] != job['id']


def test_journal_counts_runs_and_decisions_for_the_admin_only(client, codex):
    enable(client); login(client, 'product_manager')
    first = request(client, sku_id()).json(); drain()
    client.post(f"/v2/ai/jobs/{first['id']}/decision", json={'decision': 'rejected', 'rating': -1})
    codex['reply'] = {**GOOD, 'title': 'Гранола 999 г'}  # a number not in the source fails the check
    request(client, sku_id('ST-002'), 'draft-key-0003'); drain()
    assert client.get('/v2/ai/journal').status_code == 403
    login(client, 'admin')
    journal = client.get('/v2/ai/journal').json()
    content = next(task for task in journal['tasks'] if task['code'] == 'content_draft')
    assert (content['total'], content['done'], content['failed'], content['rejected'], content['accepted']) == (2, 1, 1, 1, 0)
    assert content['median_seconds'] is not None
    assert [row['status'] for row in journal['recent']] == ['failed', 'done']
    assert 'result' not in journal['recent'][1] and journal['recent'][0]['error']


def test_runner_takes_codex_research_one_at_a_time(client, monkeypatch):
    from apps.worker import ai_jobs as runner
    from apps.api.services import discovery
    seen = []
    monkeypatch.setattr(discovery, 'provider_kind', lambda: 'codex')
    monkeypatch.setattr(discovery, 'tick', lambda engine: seen.append(engine) or {'processed': 0})
    sessions = sessionmaker(bind=app.state.engine)
    async def main():
        stop = asyncio.Event()
        async def later(): await asyncio.sleep(0.05); stop.set()
        await asyncio.gather(runner.loop(sessions, {}, idle=0.01, stop=stop, research_every=10), later())
    asyncio.run(main())
    assert seen == [app.state.engine]  # once per interval, in a thread, with the runner's engine
