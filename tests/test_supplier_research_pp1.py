"""PP1 API, CLI, bounded reader and migration contracts using local fixtures."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, update
from sqlalchemy.orm import Session, sessionmaker

from apps.api.ai_job_models import AIJob, IdeaResearchRun
from apps.api.ai_models import AICall, AIRouteConfig
from apps.api.calculation_models import CalculationSourceRow
from apps.api.connectors import codex_cli
from apps.api.connectors.http import TransientError
from apps.api.domains import ai_jobs as jobs_api, discovery as discovery_api
from apps.api.domains.platform_v3 import supplier_research as routes
from apps.api.models import Audit
from apps.api.services import ai_jobs, platform_jobs, supplier_research as workflow
from apps.api.services import supplier_research_provider as provider, supplier_research_reader as reader
from apps.api.services.ai_codex import CodexProvider

from apps.api.workspace_models import Employee, Idea
from test_platform_ops import client as ops_client, offline  # noqa: F401

BRIEFS = '/v3/new-products/ideas/{}/supplier-research/briefs'
ROOT = '/v3/supplier-research'
URL = 'https://factory.example/products'
REGISTRY = 'https://egrul.nalog.gov.ru/search'
FACTORY = 'Ягодная фабрика'
HTML = (Path(__file__).parent / 'fixtures/supplier_research/factory.html').read_text()
BUYER = {'id': 'buyer', 'roles': ['buyer'], 'tenant_id': 'test', 'demo': False}


def idea(identity, tenant='test', stage='committee'):
    return Idea(id=identity, tenant_id=tenant, title='Мармелад без сахара 300 г', concept='Дой-пак. Закрытая рецептура.',
                status=stage, category='Мармелад', price=400, cost=100, fees_pct=40, min_margin_pct=15, components={})


@pytest.fixture
def client(ops_client):
    ops_client.app.include_router(routes.router, prefix='/v3')
    ops_client.app.include_router(jobs_api.router)
    ops_client.app.include_router(discovery_api.router)
    with Session(ops_client.app.state.engine) as db:
        db.add_all([
            idea('berry'), idea('next'), idea('draft', stage='draft'), idea('foreign', 'other'),
            Employee(tenant_id='test', subject='owner', name='Автор', roles=['head']),
            Employee(tenant_id='test', subject='buyer', name='Закупщик', roles=['buyer']),
            AIRouteConfig(tenant_id='test', task_code=workflow.TASK, data_class='public',
                          provider='codex', model='codex', region='foreign', enabled=True, timeout_seconds=300, retries=0),
        ])
        db.commit()
    return ops_client


def request_key():
    return str(uuid4())


def save(client, identity='berry', expected=0, **extra):
    response = client.post(BRIEFS.format(identity), json={
        'idea_version': 1, 'expected_revision': expected, 'request_key': request_key(),
        'public_search_brief': {'product': 'Мармелад', 'format': 'Дой-пак 300 г'}, **extra,
    })
    assert response.status_code == 201, response.text
    return response.json()


def confirm(client, brief):
    response = client.post(f'{ROOT}/briefs/{brief["id"]}/confirm', json={'expected_revision': brief['revision']})
    assert response.status_code == 200, response.text
    return response.json()


def start(client, brief, key=None, **body):
    return client.post(f'{ROOT}/briefs/{brief["id"]}/runs', json={
        'expected_revision': brief['revision'], 'request_key': key or request_key(), **body,
    })


def read(client, run):
    response = client.get(f'{ROOT}/runs/{run["id"]}')
    assert response.status_code == 200, response.text
    return response.json()


def candidates(client, run):
    response = client.get(f'{ROOT}/runs/{run["id"]}/candidates')
    assert response.status_code == 200, response.text
    return response.json()


def execute(client, run):
    sessions = sessionmaker(bind=client.app.state.engine)
    with sessions() as db:
        assert ai_jobs.claim(db) == run['job_id']
    asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, run['job_id']))


def raw_field(key, value, source_id='s1', excerpt=None):
    return {'key': key, 'value': value, 'source_id': source_id, 'excerpt': excerpt or value, 'confidence': 'high'}


def raw_candidate(*fields):
    return {'name': FACTORY, 'fields': [raw_field('name', FACTORY), *fields]}


@pytest.fixture
def stub(monkeypatch):
    """Real reader/TLS URL preparation over MockTransport and a finite CLI replay."""

    def install(*, candidates_out=None, registry=False, fail_second=False, initial_fields=(), empty=False):
        calls = []
        addresses = [{'url': URL, 'title': FACTORY}]
        if registry:
            addresses.append({'url': REGISTRY, 'title': 'ЕГРЮЛ'})
        found = [{'name': FACTORY, 'url': URL, 'fields': list(initial_fields)},
                 {'name': 'Чужой URL', 'url': 'https://unseen.example/'}]
        if registry:
            found.append({'name': FACTORY, 'url': REGISTRY})
        replies = candidates_out if candidates_out is not None else [raw_candidate(
            raw_field('country', 'Россия'), raw_field('kind', 'Контрактное производство СТМ'),
            raw_field('legal_id', 'ИНН 3300000001'), raw_field('moq', 'Минимальная партия: 1 500 шт. для фасовки 300 г'),
            raw_field('price', 'Цена 120–150 ₽ за дой-пак 300 г от 1 500 шт.'),
        )]

        async def cli(prompt, **options):
            calls.append((prompt, options))
            if options['search']:
                return json.dumps({'leads': [] if empty else found}), {'input_tokens': 5}, [] if empty else addresses
            if fail_second:
                raise TransientError('codex_timeout')
            return json.dumps({'candidates': replies}), {'output_tokens': 7}, []

        async def dns(host):
            assert host in {'factory.example', 'egrul.nalog.gov.ru'}
            return '93.184.215.14'

        def handler(request):
            assert request.url.host == '93.184.215.14'
            assert request.extensions['sni_hostname'] == request.headers['host']
            if request.headers['host'] == 'egrul.nalog.gov.ru':
                return httpx.Response(403)
            return httpx.Response(200, stream=httpx.ByteStream(HTML.encode()), headers={'Content-Type': 'text/html; charset=utf-8'})

        real_client = httpx.AsyncClient
        monkeypatch.setattr(codex_cli, 'run', cli)
        monkeypatch.setattr(reader, 'public_ip', dns)
        monkeypatch.setattr(reader.httpx, 'AsyncClient',
                            lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
        return calls

    return install


def test_empty_workspace_rights_and_versioned_prefill(client):
    before = client.get(BRIEFS.format('berry'))
    assert before.status_code == 200
    assert before.headers['cache-control'] == 'no-store'
    assert before.json()['runs'] == before.json()['briefs'] == []
    assert before.json()['suggestion']['geography'] == 'russia'
    assert before.json()['suggestion']['composition'] == 'без сахара'
    assert before.json()['quota']['remaining'] == 3
    assert client.get(BRIEFS.format('absent')).status_code == 404
    assert client.get(BRIEFS.format('foreign')).status_code == 404
    assert client.get(f'{ROOT}/ideas').status_code == 200
    assert {row['id'] for row in client.get(f'{ROOT}/ideas').json()} == {'berry', 'next'}
    for role in ('marketplace_manager', 'designer', 'viewer'):
        client.app.state.user['roles'] = [role]
        assert client.get(BRIEFS.format('berry')).status_code == 403
        assert client.get(f'{ROOT}/ideas').status_code == 403
        assert client.post(BRIEFS.format('berry'), json={}).status_code == 403
    client.app.state.user = None
    assert client.get(BRIEFS.format('berry')).status_code == 401


def test_brief_draft_confirmed_and_stale_versions(client):
    with Session(client.app.state.engine) as db:
        db.add_all([
            IdeaResearchRun(id='valid-market', tenant_id='test', idea_id='berry', idea_version=1,
                            job_id='ir23-valid', requested_by='owner', status='done', finance=True,
                            report={'risks': [{'kind': 'certification', 'text': 'Внутренняя сумма 1234567 ₽'}]}),
            IdeaResearchRun(id='wrong-market', tenant_id='test', idea_id='berry', idea_version=2,
                            job_id='ir23-wrong', requested_by='owner', status='done'),
            CalculationSourceRow(tenant_id='test', import_id='import', sheet='Производители', source_line=2, position=1, issues=[],
                kind='manufacturer', payload={'raw': {'B': 'Завод из листа', 'D': 'Мармелад'}}),
            CalculationSourceRow(tenant_id='test', import_id='import', sheet='Основной', source_line=5, position=2, issues=[],
                kind='candidate', payload={'supplier': 'Компания из таблицы', 'name': 'Мармелад'}),
        ])
        db.commit()
    before = client.get(BRIEFS.format('berry')).json()
    assert before['market_research_ref'] == 'valid-market'
    assert 'маркировке' in before['suggestion']['requirements'] and '1234567' not in str(before)
    assert {hint['name'] for hint in before['hints']} == {'Завод из листа', 'Компания из таблицы'}
    body = {'idea_version': 1, 'expected_revision': 0, 'request_key': request_key(),
            'public_search_brief': {'product': 'Мармелад', 'geography': 'china'}}
    assert client.post(BRIEFS.format('berry'), json=body).status_code == 422
    body['public_search_brief']['geography'] = 'eaeu'
    assert client.post(BRIEFS.format('berry'), json={**body, 'market_research_ref': 'wrong-market'}).status_code == 409
    body['market_research_ref'] = 'valid-market'
    body['internal_rfq_brief'] = {'notes': 'Внутренние условия'}
    draft = client.post(BRIEFS.format('berry'), json=body).json()
    assert client.post(BRIEFS.format('berry'), json=body).json() == draft
    assert start(client, draft).status_code == 422
    client.app.state.user = BUYER.copy()
    assert client.post(f'{ROOT}/briefs/{draft["id"]}/confirm', json={'expected_revision': 1}).status_code == 403
    client.app.state.user = {'id': 'owner', 'roles': ['head'], 'tenant_id': 'test', 'demo': False}
    assert confirm(client, draft)['status'] == 'confirmed'
    client.app.state.user['roles'] = ['product_manager']
    assert client.get(BRIEFS.format('berry')).json()['briefs'][0]['internal_rfq_brief'] is None
    second = confirm(client, save(client, expected=1))
    assert start(client, draft).status_code == 409
    assert start(client, second, expected_revision=1).status_code == 409
    client.app.state.user = BUYER.copy()
    assert client.get(BRIEFS.format('draft')).status_code == 404
    assert client.get(BRIEFS.format('berry')).json()['briefs'][0]['internal_rfq_brief']['notes'] == 'Внутренние условия'
    with Session(client.app.state.engine) as db:
        db.execute(update(Idea).where(Idea.id == 'berry').values(version=2))
        db.commit()
    assert start(client, second).status_code == 409


def test_full_flow_provenance_buyer_selection_and_frozen_publication(client, stub):
    calls = stub()
    brief = confirm(client, save(client, internal_rfq_brief={'notes': 'PRIVATE_INFO_ABC'}))
    key = request_key()
    client.app.state.user = BUYER.copy()
    response = start(client, brief, key)
    assert response.status_code == 202, response.text
    run = response.json()
    assert start(client, brief, key).json() == run
    assert read(client, run)['status'] == 'queued'
    assert candidates(client, run)['items'] == []
    with Session(client.app.state.engine) as db:
        queued, = platform_jobs.queue(db, BUYER)['items']
        assert queued['status'] == 'queued' and 'производителей' in queued['label']
    execute(client, run)
    assert len(calls) == 2 and calls[0][1]['search'] is True and calls[1][1]['search'] is False
    assert all(options['web_only'] for _, options in calls)
    assert all('PRIVATE_INFO_ABC' not in text and 'Закрытая рецептура' not in text and brief['id'] not in text
               for text, _ in calls)
    finished = read(client, run)
    assert finished['status'] == 'done', finished
    assert finished['metrics']['calls'] == 2 and finished['metrics']['openings'] == 1
    collection = candidates(client, run)
    assert [source['url'] for source in collection['sources']] == [URL]
    item, = collection['items']
    assert item['name'] == FACTORY
    assert any('120–150 ₽' in (e['value'] or '') and e['source']['url'] == URL for e in item['evidence'])
    patch = f'{ROOT}/candidates/{item["id"]}'
    body = {'expected_version': item['version'], 'request_key': request_key(),
            'status': 'verified', 'comment': 'Сайт и производство сверены'}
    client.app.state.user = {**BUYER, 'roles': ['product_manager']}
    assert client.patch(patch, json=body).status_code == 403
    assert client.post(f'{ROOT}/shortlists', json={}).status_code == 403
    assert client.patch(f'/v3/new-products/discovery/candidates/{item['id']}',
                        json={'status': 'shortlist', 'version': item['version']}).status_code == 404
    client.app.state.user = BUYER.copy()
    choice = {'run_id': run['id'], 'expected_version': finished['version'], 'request_key': request_key(),
              'entries': [{'candidate_id': item['id'], 'candidate_version': item['version']}]}
    assert client.post(f'{ROOT}/shortlists', json=choice).status_code == 422
    reviewed = client.patch(patch, json=body)
    assert reviewed.status_code == 200, reviewed.text
    assert client.patch(patch, json=body).json() == reviewed.json()
    assert client.post(f'{ROOT}/shortlists', json=choice).status_code == 409
    choice['entries'][0]['candidate_version'] = reviewed.json()['version']
    publication = client.post(f'{ROOT}/shortlists', json=choice)
    assert publication.status_code == 201, publication.text
    assert client.post(f'{ROOT}/shortlists', json=choice).json() == publication.json()
    saved = publication.json()
    reference = saved['shortlist_ref']
    assert reference['idea_id'] == 'berry' and reference['idea_version'] == 1 and reference['brief_version'] == 1
    assert saved['entries'][0]['rationale'] == body['comment']
    body |= {'expected_version': reviewed.json()['version'], 'request_key': request_key(),
             'status': 'clarify', 'comment': 'Появился новый вопрос'}
    assert client.patch(patch, json=body).status_code == 200
    assert client.get(f'{ROOT}/shortlists/{reference["id"]}').json() == saved
    with Session(client.app.state.engine) as db:
        job = db.get(AIJob, run['job_id'])
        queue_item = platform_jobs.queue(db, BUYER)['items'][0]
        assert queue_item['href'] == f'/new-products?kind=idea&selected=berry&supplierRun={run["id"]}'
        assert job.result == {'run_id': run['id'], 'status': 'done'}
        billing = db.get(AICall, job.call_id)
        assert billing.attempts == 1 and billing.tokens == 12 and billing.actual_cost == 0
        actions = {audit.action for audit in db.scalars(select(Audit))}
        assert {f'supplier_research.{name}' for name in (
            'brief_saved', 'brief_confirmed', 'requested', 'job_status', 'candidate_reviewed', 'shortlist_published'
        )} <= actions
    client.app.state.user = {**BUYER, 'tenant_id': 'other'}
    for path in (f'/runs/{run["id"]}', f'/runs/{run["id"]}/candidates', f'/shortlists/{reference["id"]}'):
        assert client.get(ROOT + path).status_code == 404
    assert client.patch(patch, json=body).status_code == 404


def test_quota_idempotency_moscow_boundary_and_manual_refresh(client, stub, monkeypatch):
    monkeypatch.setenv('SUPPLIER_RESEARCH_DAILY_LIMIT', '3')
    monkeypatch.setenv('SUPPLIER_RESEARCH_ACTIVE_LIMIT', '1')
    brief = confirm(client, save(client))
    other = confirm(client, save(client, 'next'))
    calls = stub(empty=True)
    first = start(client, brief).json()
    assert start(client, other).status_code == 429
    run_action = f'{ROOT}/runs/{first["id"]}/actions'
    assert client.post(run_action, json={'action': 'cancel', 'request_key': request_key(),
                                        'expected_version': first['version']}).status_code == 202
    assert read(client, first)['status'] == 'cancelled'
    second = start(client, other).json()
    execute(client, second)
    assert read(client, second)['status'] == 'done' and candidates(client, second)['items'] == []
    assert len(calls) == 1
    done = read(client, second)
    details = {'action': 'refresh', 'request_key': request_key(), 'expected_version': done['version']}
    path = f'{ROOT}/runs/{second["id"]}/actions'
    assert client.post(path, json=details).status_code == 422
    third = client.post(path, json={**details, 'reason': 'Нужен актуальный реестр'})
    assert third.status_code == 202, third.text
    execute(client, third.json())
    limit = start(client, other)
    assert limit.status_code == 429 and int(limit.headers['retry-after']) > 0
    assert client.get(BRIEFS.format('berry')).json()['quota']['remaining'] == 0
    from apps.api.services import idea_market_research
    before_midnight = datetime(2026, 11, 19, 20, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(idea_market_research, 'now', lambda: before_midnight)
    assert workflow.day_start() == datetime(2026, 11, 18, 21, tzinfo=timezone.utc)
    monkeypatch.setattr(idea_market_research, 'now', lambda: before_midnight + timedelta(minutes=1))
    assert workflow.day_start() == datetime(2026, 11, 19, 21, tzinfo=timezone.utc)


def test_pending_version_and_permissions_are_rechecked(client, stub):
    calls = stub()
    brief = confirm(client, save(client))
    run = start(client, brief).json()
    confirm(client, save(client, expected=1))
    execute(client, run)
    assert calls == []
    assert read(client, run)['status'] == 'failed'
    assert 'редакции' in read(client, run)['error']


def test_unavailable_registry_bad_quote_and_correction_are_partial(client, stub):
    early = raw_field('moq', '12 штук')
    early.pop('source_id')
    rows = [raw_candidate(raw_field('country', 'Россия'), raw_field('price', 'Цена 120–150 ₽', excerpt='Цена 120–150 ₽ за дой-пак 300 г от 1 500 шт.'),
                          raw_field('registry_status', 'Действующий', 's2'),
                          raw_field('capacity', 'Мощность 900000 коробок в день')),
            raw_candidate(raw_field('legal_id', 'ИНН 3300000001'), raw_field('price', '999 ₽', 's3'))]
    calls = stub(candidates_out=rows, registry=True, initial_fields=[early])
    run = start(client, confirm(client, save(client))).json()
    execute(client, run)
    result = read(client, run)
    assert result['status'] == 'partial'
    assert len(calls) == 2 and 'Исправь предварительные сведения' in calls[1][0]
    collection = candidates(client, run)
    candidate, = collection['items']
    data = {item['field']: item for item in candidate['evidence']}
    assert data['price']['value'] is None and data['capacity']['value'] is None
    assert data['legal_id']['value'] == 'ИНН 3300000001'
    assert data['registry_status']['source'] is None and 'реестр недоступен' in data['registry_status']['what_to_check']
    assert [(s['status'], s['url']) for s in collection['sources'] if s['kind'] == 'registry'] == [('unavailable', None)]
    assert any('сняты неподтверждённые поля' in note for note in result['notes'])


def test_timeout_keeps_preliminary_and_cache_does_not_open_pages(client, stub):
    early = raw_field('legal_id', 'ИНН 3300000001')
    early.pop('source_id')
    calls = stub(fail_second=True, initial_fields=[early])
    brief = confirm(client, save(client))
    run = start(client, brief).json()
    execute(client, run)
    partial = read(client, run)
    assert partial['status'] == 'partial' and partial['metrics']['openings'] == 1
    assert any(e['value'] == early['value'] for e in candidates(client, run)['items'][0]['evidence'])
    again = start(client, brief).json()
    execute(client, again)
    assert len(calls) == 3 and all(not call[1]['search'] for call in calls[1:])
    assert read(client, again)['metrics']['openings'] == 0


def test_reader_blocks_dns_and_redirects_with_no_extra_opening(monkeypatch):
    async def local_dns(self, *args, **kwargs):
        return [(None, None, None, None, ('127.0.0.1', 443))]
    monkeypatch.setattr(asyncio.BaseEventLoop, 'getaddrinfo', local_dns)
    limited = reader.OpeningBudget(1)
    blocked = asyncio.run(reader.read_page('s1', URL, FACTORY, limited))
    assert blocked.status == 'blocked' and limited.used == 0

    async def dns(host):
        return '93.184.215.14'

    real_client = httpx.AsyncClient
    sent = []

    def redirect(request):
        sent.append(request)
        return httpx.Response(302, headers={'Location': 'https://api-seller.ozon.ru/private'})

    monkeypatch.setattr(reader, 'public_ip', dns)
    monkeypatch.setattr(reader.httpx, 'AsyncClient',
                        lambda **kwargs: real_client(transport=httpx.MockTransport(redirect), **kwargs))
    redirected = asyncio.run(reader.read_page('s1', URL, FACTORY, limited))
    assert redirected.status == 'blocked' and limited.used == 1 and len(sent) == 1


def test_migration_roundtrip_on_sqlite(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "pp1.sqlite"}')
    config = Config('alembic.ini')
    tables = {'supplier_research_briefs', 'supplier_research_runs', 'supplier_research_sources',
              'supplier_candidate_evidence', 'supplier_research_shortlists'}
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, 'ak12a1b2c3d4')
        conn.commit()
        previous = set(inspect(conn).get_table_names())
        command.upgrade(config, 'pp1a1b2c3d4e')
        conn.commit()
        assert set(inspect(conn).get_table_names()) - previous == tables
        assert len(inspect(conn).get_foreign_keys('supplier_candidate_evidence')) == 2
        command.downgrade(config, 'ak12a1b2c3d4')
        conn.commit()
        assert set(inspect(conn).get_table_names()) == previous
        command.upgrade(config, 'head')
        conn.commit()
        assert tables <= set(inspect(conn).get_table_names())
    engine.dispose()


def test_numeric_quote_keeps_sign_range_grouping_and_unit():
    assert provider.numeric_quote('Цена −120 ₽ за упаковку', '−120 ₽ за упаковку')
    assert not provider.numeric_quote('Цена −120 ₽ за упаковку', '120 ₽ за упаковку')
    assert not provider.numeric_quote('Цена 120–150 ₽ за упаковку', '150 ₽ за упаковку')
    assert not provider.numeric_quote('Партия 1 500 шт.', '500 шт.')
    assert provider.numeric_quote('Партия 1 500 шт.', '1 500 шт.')
    assert provider.allowed_country('Республика Беларусь', 'eaeu')
    assert not provider.allowed_country('Республика Беларусь', 'russia')
    assert not provider.allowed_country('Китай', 'eaeu')
