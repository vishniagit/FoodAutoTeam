"""Research evidence, admission, recovery, promotion and launch invariants."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from test_workspace import sku
from apps.api.main import app
from apps.api.security import actor
from apps.api.models import now, Task
from apps.api.discovery_models import DiscoverySearch, DiscoveryCandidate, DevelopmentDossier
from apps.api.services.discovery import tick
from apps.api.services.discovery_provider import checked_extraction, ProviderError
from apps.api.services.discovery_contracts import public_url

BRIEF = {'query': 'Гранола под СТМ в дой-паке', 'category': 'Бакалея', 'geography': 'Россия и ЕАЭС', 'requirements': ['СТМ']}


def manual(client, **overrides):
    body = {'request_key': str(uuid4()), 'brief': BRIEF, 'name': 'Фабрика гранолы', 'url': 'https://factory.example/catalog',
            'excerpt': 'Фабрика гранолы производит продукты под СТМ и предлагает фасовку в дой-пак.'}
    body.update(overrides)
    response = client.post('/v3/new-products/discovery/manual', json=body)
    assert response.status_code == 201, response.text
    return response.json(), body


def setup_search(client, monkeypatch, **values):
    monkeypatch.setenv('YANDEX_DISCOVERY_API_KEY', 'test-secret')
    monkeypatch.setenv('YANDEX_DISCOVERY_FOLDER_ID', 'test-folder')
    monkeypatch.setenv('DISCOVERY_TENANT_ID', 'demo')
    for key in ('SEARCH_RUB', 'INPUT_1K_RUB', 'OUTPUT_1K_RUB'): monkeypatch.setenv('DISCOVERY_' + key, '1')
    body = {'version': 0, 'enabled': True, 'monthly_runs': 2, 'monthly_budget': '20', 'run_reserve': '10', **values}
    response = client.put('/v3/new-products/discovery/settings', json=body)
    assert response.status_code == 200, response.text


def test_manual_is_available_without_provider_and_is_idempotent(client):
    login(client)
    row, body = manual(client)
    assert row['sources'][0]['kind'] == 'manual' and not row['candidates'][0]['facts']
    assert client.post('/v3/new-products/discovery/manual', json=body).json()['id'] == row['id']
    assert client.post('/v3/new-products/discovery/manual', json={**body, 'name': 'Другая фабрика'}).status_code == 409
    assert not client.get('/v3/new-products/discovery').json()['settings']['configured']


def test_access_and_tenant_isolation(client):
    assert client.get('/v3/new-products/discovery').status_code == 401
    login(client); row, _ = manual(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    assert client.get(f'/v3/new-products/discovery/searches/{row['id']}').status_code == 404
    assert client.patch(f'/v3/new-products/discovery/candidates/{row['candidates'][0]['id']}', json={'version': 1, 'status': 'shortlist'}).status_code == 404
    assert client.get('/v3/new-products/discovery').json()['items'] == []
    app.dependency_overrides.clear(); login(client, 'viewer')
    assert client.post('/v3/new-products/discovery/manual', json={'request_key': str(uuid4()), 'brief': BRIEF}).status_code == 403


@pytest.mark.parametrize('url', ['http://factory.example', 'https://127.0.0.1', 'https://169.254.169.254/latest', 'https://localhost',
    'https://10.0.0.1', 'https://factory.internal', 'https://u:p@factory.example', 'https://factory.example:8443/', 'https://factory.example\\@127.0.0.1/'])
def test_source_urls_reject_internal_and_credential_urls(url):
    with pytest.raises(ValueError): public_url(url)


def test_only_retrieved_verbatim_facts_are_kept():
    source = {'url': 'https://factory.example/', 'title': 'Фабрика гранолы', 'excerpt': 'Минимальная партия 500 кг. Работаем под СТМ.'}
    candidate = {'name': 'Фабрика гранолы', 'source_url': source['url'], 'facts': [
        {'field': 'moq', 'value': '500 кг', 'source_url': source['url'], 'excerpt': 'Минимальная партия 500 кг.'},
        {'field': 'price', 'value': '100 рублей', 'source_url': source['url'], 'excerpt': 'Цена 100 рублей.'},
        {'field': 'stm', 'value': 'СТМ', 'source_url': 'https://invented.example/', 'excerpt': 'Работаем под СТМ.'}]}
    result = checked_extraction({'candidates': [candidate]}, [source])
    assert [x['field'] for x in result[0]['facts']] == ['moq']
    assert 'Цена' in result[0]['unknowns']
    assert checked_extraction({'candidates': [{**candidate, 'name': 'Несуществующая фабрика'}]}, [source]) == []


class Provider:
    def __init__(self, tenant, reserve): self.estimated_cost = Decimal('2')
    def search(self, brief): return [{'url': 'https://factory.example/', 'title': 'Фабрика гранолы', 'excerpt': 'Работаем под СТМ.', 'kind': 'search_snippet'}]
    def extract(self, brief, sources): return [{'name': 'Фабрика гранолы', 'source_url': sources[0]['url'], 'summary': 'Кандидат на проверку', 'facts': [], 'unknowns': ['Цена']}]
    def close(self): pass


def test_worker_quota_and_no_duplicate_calls(client, monkeypatch):
    login(client); setup_search(client, monkeypatch, monthly_runs=1)
    body = {'brief': BRIEF, 'request_key': str(uuid4())}
    created = client.post('/v3/new-products/discovery/searches', json=body)
    assert created.status_code == 201, created.text
    identity = created.json()['id']
    assert client.post('/v3/new-products/discovery/searches', json=body).json()['id'] == identity
    assert client.post('/v3/new-products/discovery/searches', json={**body, 'request_key': str(uuid4())}).status_code == 409
    assert tick(app.state.engine, Provider)['processed'] == 1
    assert tick(app.state.engine, Provider)['processed'] == 0
    row = client.get(f'/v3/new-products/discovery/searches/{identity}').json()
    assert row['status'] == 'completed' and len(row['candidates']) == 1 and row['estimated_cost'] == '2.0000'


def test_queue_cancellation_releases_reservation(client, monkeypatch):
    login(client); setup_search(client, monkeypatch, monthly_runs=1)
    row = client.post('/v3/new-products/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    canceled = client.post(f'/v3/new-products/discovery/searches/{row['id']}/cancel', json={'version': row['version']})
    assert canceled.status_code == 200 and canceled.json()['reserved_cost'] == '0.0000'
    assert tick(app.state.engine, Provider)['processed'] == 0
    assert client.post('/v3/new-products/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).status_code == 201


def test_extraction_failure_keeps_sources_and_partial_candidates(client, monkeypatch):
    class Failing(Provider):
        def extract(self, brief, sources): raise ProviderError('invalid_extraction')
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v3/new-products/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    tick(app.state.engine, Failing)
    row = client.get(f'/v3/new-products/discovery/searches/{row['id']}').json()
    assert row['status'] == 'partial' and row['sources'] and row['candidates']
    assert row['candidates'][0]['facts'] == [] and 'не прошёл' in row['error']


def test_stale_worker_is_failed_without_repeating_paid_search(client, monkeypatch):
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v3/new-products/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    with Session(app.state.engine) as db:
        item = db.get(DiscoverySearch, row['id']); item.status = 'running'; item.started_at = now() - timedelta(minutes=10); db.commit()
    assert tick(app.state.engine, Provider)['processed'] == 0
    assert client.get(f'/v3/new-products/discovery/searches/{row['id']}').json()['status'] == 'failed'


def test_manufacturer_creation_retains_confirmed_source(client):
    from apps.api.discovery_models import DiscoveryCandidate, ManufacturerProfile
    from apps.api.services.discovery import create_manufacturer

    login(client)
    row, _ = manual(client)
    with Session(app.state.engine) as db:
        candidate = db.get(DiscoveryCandidate, row['candidates'][0]['id'])
        supplier = create_manufacturer(
            db, {'tenant_id': 'demo', 'id': 'synthetic'}, candidate, name='Фабрика',
            country='Россия', lead_days=21, moq=100, pack_size=10,
            conditions_source='Условия подтверждены письмом производителя',
            legal_id='1234567890', confirmed=True,
        )
        db.commit()
        profile = db.scalar(select(ManufacturerProfile).where(ManufacturerProfile.supplier_id == supplier.id))
        assert profile.details['discovery_source'] == candidate.source_url
        assert profile.details['verified'] and profile.legal_key
        assert profile.history[0]['source'] == candidate.source_url


def test_channel_economics_includes_logistics_ads_returns_and_tax():
    from apps.api.services.development import economics
    row = {'channel': 'WB', 'price': '1000', 'cost': '300', 'fees_pct': '20', 'logistics': '50', 'ad_pct': '10',
           'returns_unit': '20', 'tax_unit': '30', 'min_margin_pct': '20', 'source_note': 'План запуска'}
    result = economics([row])[0]
    assert result['profit'] == '300.00' and result['margin_pct'] == '30.00' and result['margin_ok']


def test_policy_disable_prevents_queued_provider_calls(client, monkeypatch):
    class Never(Provider):
        def search(self, brief): raise AssertionError('Disabled searches must never call the provider')
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v3/new-products/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    settings = client.get('/v3/new-products/discovery').json()['settings']
    assert client.put('/v3/new-products/discovery/settings', json={k:settings[k] for k in ('version','monthly_runs','monthly_budget','run_reserve')} | {'enabled':False}).status_code == 200
    assert tick(app.state.engine, Never)['failed'] == 1
    assert 'выключен' in client.get(f'/v3/new-products/discovery/searches/{row['id']}').json()['error']


def test_migration_matches_metadata_and_refuses_populated_downgrade(client):
    from sqlalchemy import inspect
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic import command
    from alembic.config import Config
    from apps.api.models import Base
    with app.state.engine.connect() as connection:
        inspector = inspect(connection)
        for name in ('discovery_searches','discovery_candidates','discovery_policies','saved_discoveries','manufacturer_profiles','development_dossiers'):
            assert {c['name'] for c in inspector.get_columns(name)} == set(Base.metadata.tables[name].columns.keys())
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
    login(client); manual(client)
    config = Config('alembic.ini')
    with app.state.engine.begin() as connection:
        config.attributes['connection'] = connection
        with pytest.raises(RuntimeError, match='Экспортируйте'): command.downgrade(config, 'c7a3e5d9b1f2')


def test_provider_contract_uses_fixed_hosts_and_validates_raw_search(monkeypatch):
    import base64
    import httpx
    from apps.api.services.discovery_provider import YandexDiscoveryProvider
    monkeypatch.setenv('DEMO_MODE', 'true'); monkeypatch.setenv('YANDEX_DISCOVERY_API_KEY', 'provider-test')
    monkeypatch.setenv('YANDEX_DISCOVERY_FOLDER_ID', 'folder')
    for key in ('SEARCH_RUB','INPUT_1K_RUB','OUTPUT_1K_RUB'): monkeypatch.setenv('DISCOVERY_'+key, '0.1')
    xml = '<yandexsearch><response><results><grouping><group><doc><url>https://factory.example/</url><title>Фабрика гранолы</title><passages><passage>Выпускаем гранолу под СТМ.</passage></passages></doc></group></grouping></results></response></yandexsearch>'
    urls = []
    def handler(request):
        urls.append(request.url.host)
        if request.url.host.startswith('searchapi'):
            return httpx.Response(200, json={'rawData': base64.b64encode(xml.encode()).decode()})
        return httpx.Response(200, json={'result': {'alternatives': [{'status':'ALTERNATIVE_STATUS_FINAL','message': {'text':'{"candidates":[{"name":"Фабрика гранолы","source_url":"https://factory.example/","facts":[],"unknowns":[]}]}'}}], 'usage': {'inputTextTokens':'100','completionTokens':'100'}}})
    provider = YandexDiscoveryProvider('demo', Decimal(10)); provider.client.close()
    provider.client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        sources = provider.search(BRIEF | {'mode': 'manufacturers'})
        assert provider.extract(BRIEF, sources)[0]['name'] == 'Фабрика гранолы'
    finally: provider.close()
    assert urls == ['searchapi.api.cloud.yandex.net','llm.api.cloud.yandex.net']


def test_weekly_search_checks_active_employee_and_does_not_repeat_a_window(client, monkeypatch):
    from apps.api.workspace_models import Employee
    from apps.api.discovery_models import SavedDiscovery
    login(client); setup_search(client, monkeypatch)
    with Session(app.state.engine) as db:
        employee = db.scalar(select(Employee).where(Employee.tenant_id == 'demo', Employee.subject == 'demo:head'))
        if not employee: db.add(Employee(tenant_id='demo', subject='demo:head', name='Руководитель', roles=['head'], active=True))
        db.commit()
    response = client.post('/v3/new-products/discovery/saved', json={'request_key':str(uuid4()),'title':'Производители гранолы','brief':BRIEF,'weekly':True})
    assert response.status_code == 201, response.text
    identity = response.json()['id']
    with Session(app.state.engine) as db:
        saved = db.get(SavedDiscovery, identity); saved.next_run_at = now()-timedelta(minutes=1); db.commit()
    result = tick(app.state.engine, Provider)
    assert result['scheduled'] == 1 and result['processed'] == 1
    assert tick(app.state.engine, Provider)['scheduled'] == 0
    with Session(app.state.engine) as db:
        saved = db.get(SavedDiscovery, identity); saved.next_run_at = now()-timedelta(minutes=1)
        employee = db.scalar(select(Employee).where(Employee.subject == 'demo:head')); employee.active = False; db.commit()
    result = tick(app.state.engine, Provider)
    assert result['scheduled'] == 0 and result['processed'] == 0
    assert client.get('/v3/new-products/discovery').status_code == 403
    with Session(app.state.engine) as db:
        assert 'активным сотрудником' in db.get(SavedDiscovery, identity).last_error


def test_simultaneous_submission_reserves_once(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from apps.api.services.discovery import enqueue
    login(client); setup_search(client, monkeypatch, monthly_runs=1)
    key = str(uuid4()); user = {'id':'demo:head','tenant_id':'demo','roles':['head']}
    def send():
        with Session(app.state.engine) as db:
            row = enqueue(db, user, BRIEF, key); db.commit(); return row.id
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _:send(), range(2)))
    assert len(set(ids)) == 1
    assert client.get('/v3/new-products/discovery').json()['settings']['usage']['runs'] == 1


def test_two_manufacturers_on_one_catalogue_are_not_merged(client, monkeypatch):
    class Directory(Provider):
        def search(self, brief):
            return [{'url':'https://directory.example/'+suffix, 'title':name, 'excerpt':name+' выпускает гранолу под СТМ.', 'kind':'search_snippet'}
                for suffix,name in [('north','Северная фабрика'),('south','Южная фабрика')]]
        def extract(self, brief, sources):
            return [{'name':s['title'],'source_url':s['url'],'summary':'Кандидат из каталога','facts':[],'unknowns':['Цена']} for s in sources]
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v3/new-products/discovery/searches', json={'brief':BRIEF,'request_key':str(uuid4())}).json()
    tick(app.state.engine, Directory)
    candidates = client.get(f'/v3/new-products/discovery/searches/{row['id']}').json()['candidates']
    assert {c['name'] for c in candidates} == {'Северная фабрика','Южная фабрика'}


def test_codex_search_keeps_only_pages_the_search_returned(client, monkeypatch):
    import json as js
    from apps.api.connectors import codex_cli
    from apps.api.services import discovery
    from apps.api.services.discovery_provider import CodexDiscoveryProvider
    monkeypatch.setenv('DISCOVERY_PROVIDER', 'codex'); monkeypatch.setenv('DISCOVERY_TENANT_ID', 'demo')
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    login(client)
    assert client.put('/v3/new-products/discovery/settings', json={'version': 0, 'enabled': True, 'monthly_runs': 5, 'monthly_budget': '20', 'run_reserve': '1'}).status_code == 200
    assert client.get('/v3/new-products/discovery').json()['settings']['configured']
    answer = {'candidates': [
        {'name': 'Фабрика гранолы', 'source_url': 'https://factory.example/', 'summary': 'СТМ', 'unknowns': [],
         'facts': [{'field': 'stm', 'value': 'СТМ', 'source_url': 'https://factory.example/', 'excerpt': 'Работаем под СТМ'},
                   {'field': 'price', 'value': '100 ₽', 'source_url': 'https://invented.example/', 'excerpt': 'Цена 100 ₽'}]},
        {'name': 'Выдуманный завод', 'source_url': 'https://invented.example/', 'summary': '', 'facts': [], 'unknowns': []}]}
    calls = []
    async def run(prompt, *, timeout, search, limited):
        calls.append((prompt, search, limited))
        return js.dumps(answer, ensure_ascii=False), {}, [{'url': 'https://factory.example', 'title': 'Фабрика гранолы'}, {'url': 'http://plain.example/', 'title': 'x'}]
    monkeypatch.setattr(codex_cli, 'run', run)
    identity = client.post('/v3/new-products/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()['id']
    assert discovery.worker_tick(app.state.engine)['runner'] == 'ai'  # the main worker leaves it to the AI runner
    assert tick(app.state.engine)['processed'] == 1
    row = client.get(f'/v3/new-products/discovery/searches/{identity}').json()
    assert row['status'] == 'completed' and row['estimated_cost'] == '0.0000'
    assert [s['url'] for s in row['sources']] == ['https://factory.example/'] and row['sources'][0]['kind'] == 'ai_web_search'
    assert [c['name'] for c in row['candidates']] == ['Фабрика гранолы']
    assert [f['field'] for f in row['candidates'][0]['facts']] == ['stm'] and 'Цена' in row['candidates'][0]['unknowns']
    prompt, search, limited = calls[0]
    assert search and not limited and BRIEF['query'] in prompt
    with pytest.raises(ProviderError):
        provider = CodexDiscoveryProvider('demo', Decimal(1)); provider.answer = 'не JSON'; provider.extract(BRIEF, [])
