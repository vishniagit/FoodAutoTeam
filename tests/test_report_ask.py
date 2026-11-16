"""AI8 nl_report_query: question → validated Query proposal. Mock provider only."""
import asyncio
from datetime import date
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from apps.api.main import app
from apps.api.models import Base
from apps.api.workspace_models import Employee
from apps.api import report_schemas
from apps.api.security import actor
from apps.api.services import ai_jobs, report_ask
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.connectors import codex_cli

TODAY = date(2026, 11, 16)


def user(role='head', identity='person'):
    return {'id': identity, 'tenant_id': 'p9', 'roles': [role], 'demo': False}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    import httpx
    async def forbidden(*a, **kw): raise AssertionError('network forbidden')
    monkeypatch.setattr(httpx.AsyncClient, 'send', forbidden)
    monkeypatch.setattr(codex_cli, 'complete', forbidden)
    monkeypatch.setattr(report_schemas, 'moscow_today', lambda: TODAY)
    monkeypatch.setattr(report_ask, 'moscow_today', lambda: TODAY)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'ai8.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    from apps.api.ai_models import AIRouteConfig
    with Session(engine) as db:
        for subject, roles in (('person', ['head']), ('manager', ['marketplace_manager']), ('other', ['head'])):
            db.add(Employee(tenant_id='p9', name=subject, subject=subject, roles=roles))
        db.add(AIRouteConfig(tenant_id='p9', task_code='nl_report_query', data_class='internal', provider='mock', model='mock', enabled=True))
        db.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    old = getattr(app.state, 'engine', None)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    app.dependency_overrides[actor] = lambda: user()
    yield TestClient(app)
    app.dependency_overrides.clear(); app.state.engine = old


def run_with(engine, identity, payload, seen=None):
    from apps.api.services.ai_gateway import ProviderResult
    class Mock:
        name = 'mock'; region = 'local'
        async def invoke(self, request, model):
            if seen is not None: seen.append(request.input_text)
            return ProviderResult(payload=payload, cost=Decimal(0), tokens=1)
    factory = sessionmaker(engine)
    with factory() as db: assert ai_jobs.claim(db) == identity
    asyncio.run(ai_jobs.run(factory, {'mock': Mock()}, identity))


GOOD = {'title': 'Выручка по площадкам за прошлый месяц', 'metrics': ['revenue'], 'dimensions': ['provider'], 'filters': {},
        'period_rule': 'previous_month', 'since': None, 'until': None, 'compare': 'previous_period', 'sort_key': 'revenue',
        'sort_direction': 'desc', 'limit': 20, 'kind': 'bar', 'explanation': 'Сумма выручки по каждой площадке.',
        'assumptions': [], 'unanswerable': None}


def ask(client, text='Какая выручка по площадкам за прошлый месяц?'):
    r = client.post('/v3/reports/ask', json={'question': text, 'request_key': str(uuid4())})
    assert r.status_code == 202, r.text
    return r.json()


def test_question_becomes_validated_query(client, engine):
    queued = ask(client)
    assert queued['job']['status'] == 'queued' and queued['query'] is None
    seen = []
    run_with(engine, queued['job']['id'], GOOD, seen)
    assert 'Какая выручка по площадкам' in seen[0] and '"revenue"' in seen[0] and '2026-10-01' in seen[0]
    done = client.get('/v3/reports/ask/' + queued['job']['id']).json()
    assert done['problem'] is None, done
    assert done['query']['period'] == {'since': '2026-10-01', 'until': '2026-10-31', 'relative': 'previous_month'}
    assert done['query']['metrics'] == ['revenue'] and done['kind'] == 'bar'


def test_explicit_month_and_unanswerable(client, engine):
    queued = ask(client, 'Сколько штук продали в сентябре на WB?')
    run_with(engine, queued['job']['id'], {**GOOD, 'metrics': ['units'], 'dimensions': [], 'filters': {'provider': ['wb']},
                                           'period_rule': None, 'since': '2026-09-01', 'until': '2026-09-30',
                                           'compare': None, 'sort_key': None, 'kind': 'kpi'})
    done = client.get('/v3/reports/ask/' + queued['job']['id']).json()
    assert done['query']['filters'] == {'provider': ['wb']} and done['query']['period']['since'] == '2026-09-01'
    queued = ask(client, 'Какой NPS у покупателей?')
    run_with(engine, queued['job']['id'], {**GOOD, 'unanswerable': 'В каталоге нет метрики NPS.'})
    done = client.get('/v3/reports/ask/' + queued['job']['id']).json()
    assert done['query'] is None and 'NPS' in done['problem']


def test_unknown_metric_is_rejected_for_viewer(client, engine):
    queued = ask(client)
    run_with(engine, queued['job']['id'], {**GOOD, 'metrics': ['made_up_metric'], 'sort_key': None})
    done = client.get('/v3/reports/ask/' + queued['job']['id']).json()
    assert done['query'] is None and done['problem']


def test_bad_shape_fails_job(client, engine):
    queued = ask(client)
    run_with(engine, queued['job']['id'], {**GOOD, 'period_rule': None, 'since': None, 'until': None})
    done = client.get('/v3/reports/ask/' + queued['job']['id']).json()
    assert done['job']['status'] == 'failed' and done['query'] is None


def test_finance_metric_hidden_from_manager(client, engine):
    app.dependency_overrides[actor] = lambda: user('marketplace_manager', 'manager')
    r = client.post('/v3/reports/ask', json={'question': 'Выручка за неделю', 'request_key': str(uuid4())})
    if r.status_code == 403: return  # role without reports.read
    identity = r.json()['job']['id']
    seen = []
    run_with(engine, identity, GOOD, seen)
    assert '"revenue"' not in seen[0]  # finance metrics are not offered to the model
    done = client.get('/v3/reports/ask/' + identity).json()
    assert done['query'] is None and done['problem']


def test_questions_are_private_and_idempotent(client, engine):
    key = str(uuid4())
    first = client.post('/v3/reports/ask', json={'question': 'Выручка за неделю', 'request_key': key}).json()
    again = client.post('/v3/reports/ask', json={'question': 'Выручка за неделю', 'request_key': key}).json()
    assert first['job']['id'] == again['job']['id']
    assert client.post('/v3/reports/ask', json={'question': 'Другое', 'request_key': key}).status_code == 409
    app.dependency_overrides[actor] = lambda: user('head', 'other')
    assert client.get('/v3/reports/ask/' + first['job']['id']).status_code == 404


def test_disabled_route_is_explained(client, engine):
    from apps.api.ai_models import AIRouteConfig
    with Session(engine) as db:
        db.query(AIRouteConfig).update({'enabled': False}); db.commit()
    r = client.post('/v3/reports/ask', json={'question': 'Выручка за неделю', 'request_key': str(uuid4())})
    assert r.status_code == 409 and 'выключена' in r.json()['detail']
