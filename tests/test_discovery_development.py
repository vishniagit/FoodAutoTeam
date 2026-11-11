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
    response = client.post('/v2/discovery/manual', json=body)
    assert response.status_code == 201, response.text
    return response.json(), body


def setup_search(client, monkeypatch, **values):
    monkeypatch.setenv('YANDEX_DISCOVERY_API_KEY', 'test-secret')
    monkeypatch.setenv('YANDEX_DISCOVERY_FOLDER_ID', 'test-folder')
    monkeypatch.setenv('DISCOVERY_TENANT_ID', 'demo')
    for key in ('SEARCH_RUB', 'INPUT_1K_RUB', 'OUTPUT_1K_RUB'): monkeypatch.setenv('DISCOVERY_' + key, '1')
    body = {'version': 0, 'enabled': True, 'monthly_runs': 2, 'monthly_budget': '20', 'run_reserve': '10', **values}
    response = client.put('/v2/discovery/settings', json=body)
    assert response.status_code == 200, response.text


def test_manual_is_available_without_provider_and_is_idempotent(client):
    login(client)
    row, body = manual(client)
    assert row['sources'][0]['kind'] == 'manual' and not row['candidates'][0]['facts']
    assert client.post('/v2/discovery/manual', json=body).json()['id'] == row['id']
    assert client.post('/v2/discovery/manual', json={**body, 'name': 'Другая фабрика'}).status_code == 409
    assert not client.get('/v2/discovery').json()['settings']['configured']


def test_access_and_tenant_isolation(client):
    assert client.get('/v2/discovery').status_code == 401
    login(client); row, _ = manual(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    assert client.get('/v2/discovery/searches/' + row['id']).status_code == 404
    assert client.patch('/v2/discovery/candidates/' + row['candidates'][0]['id'], json={'version': 1, 'status': 'shortlist'}).status_code == 404
    assert client.get('/v2/discovery').json()['items'] == []
    app.dependency_overrides.clear(); login(client, 'viewer')
    assert client.post('/v2/discovery/manual', json={'request_key': str(uuid4()), 'brief': BRIEF}).status_code == 403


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
    created = client.post('/v2/discovery/searches', json=body)
    assert created.status_code == 201, created.text
    identity = created.json()['id']
    assert client.post('/v2/discovery/searches', json=body).json()['id'] == identity
    assert client.post('/v2/discovery/searches', json={**body, 'request_key': str(uuid4())}).status_code == 409
    assert tick(app.state.engine, Provider)['processed'] == 1
    assert tick(app.state.engine, Provider)['processed'] == 0
    row = client.get('/v2/discovery/searches/' + identity).json()
    assert row['status'] == 'completed' and len(row['candidates']) == 1 and row['estimated_cost'] == '2.0000'


def test_queue_cancellation_releases_reservation(client, monkeypatch):
    login(client); setup_search(client, monkeypatch, monthly_runs=1)
    row = client.post('/v2/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    canceled = client.post('/v2/discovery/searches/' + row['id'] + '/cancel', json={'version': row['version']})
    assert canceled.status_code == 200 and canceled.json()['reserved_cost'] == '0.0000'
    assert tick(app.state.engine, Provider)['processed'] == 0
    assert client.post('/v2/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).status_code == 201


def test_extraction_failure_keeps_sources_and_partial_candidates(client, monkeypatch):
    class Failing(Provider):
        def extract(self, brief, sources): raise ProviderError('invalid_extraction')
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v2/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    tick(app.state.engine, Failing)
    row = client.get('/v2/discovery/searches/' + row['id']).json()
    assert row['status'] == 'partial' and row['sources'] and row['candidates']
    assert row['candidates'][0]['facts'] == [] and 'не прошёл' in row['error']


def test_stale_worker_is_failed_without_repeating_paid_search(client, monkeypatch):
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v2/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    with Session(app.state.engine) as db:
        item = db.get(DiscoverySearch, row['id']); item.status = 'running'; item.started_at = now() - timedelta(minutes=10); db.commit()
    assert tick(app.state.engine, Provider)['processed'] == 0
    assert client.get('/v2/discovery/searches/' + row['id']).json()['status'] == 'failed'


def promote(client):
    row, _ = manual(client); candidate = row['candidates'][0]
    body = {'version': candidate['version'], 'name': 'Фабрика ' + uuid4().hex[:8], 'country': 'Россия', 'lead_days': 21,
            'moq': 100, 'pack_size': 10, 'conditions_source': 'Условия подтверждены письмом производителя'}
    path = '/v2/discovery/candidates/' + candidate['id'] + '/promote'
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    assert client.post(path, json=body).json() == response.json()
    return candidate, response.json()['supplier_id']


def test_promotion_and_manufacturer_profile_cas(client):
    login(client); candidate, supplier = promote(client)
    path = '/v2/discovery/manufacturers/' + supplier
    profile = client.get(path).json()
    assert profile['details']['discovery_source'] == candidate['source_url']
    body = {'version': profile['version'], 'country': 'Россия', 'legal_id': '1234567890', 'legal_name': 'ООО Фабрика',
            'source_note': 'Реквизиты предоставлены производителем', 'capabilities': 'Дой-пак, гранола'}
    assert client.put(path, json=body).status_code == 200
    assert client.put(path, json=body).status_code == 409


def dossier(client):
    candidate, supplier = promote(client)
    product = sku(client)
    fields = {'title': 'Запуск гранолы', 'owner': 'Продакт', 'supplier_id': supplier, 'sku_id': product['id'],
              'specification': 'Гранола в дой-паке, критерии качества по утверждённому образцу', 'economics': []}
    response = client.post('/v2/development', json={**fields, 'request_key': str(uuid4()), 'candidate_id': candidate['id']})
    assert response.status_code == 201, response.text
    return response.json(), fields


def test_development_uses_existing_samples_and_invalidates_approval(client):
    login(client); row, fields = dossier(client)
    path = '/v2/development/' + row['id']
    assert client.post(path + '/actions', json={'version': row['version'], 'action': 'advance', 'note': 'Бриф проверен'}).status_code == 200
    row = client.get(path).json()
    assert row['stage'] == 'manufacturer'
    assert client.post(path + '/actions', json={'version': row['version'], 'action': 'advance', 'note': 'Производитель выбран'}).status_code == 200
    row = client.get(path).json()
    assert row['stage'] == 'samples' and 'принятый образец' in row['blocker']
    assert client.post(path + '/actions', json={'version': row['version'], 'action': 'advance', 'note': 'Попытка без образца'}).status_code == 422
    changed = client.put(path, json={**fields, 'version': row['version'], 'specification': 'Новое ТЗ на другую упаковку с изменёнными критериями качества'})
    assert changed.status_code == 200, changed.text
    assert changed.json()['revision'] == 2 and changed.json()['stage'] == 'brief' and changed.json()['decisions'] == {}
    assert changed.json()['history'][0]['snapshot']['specification'] == fields['specification']
    assert changed.json()['history'][-1]['snapshot']['specification'].startswith('Новое ТЗ')
    with Session(app.state.engine) as db:
        tasks = list(db.scalars(select(Task).where(Task.object_ref == row['id'])))
        assert any(t.source == 'development_samples' and t.status == 'cancelled' for t in tasks)


def test_dossier_creation_key_is_bound_to_original_payload(client):
    login(client)
    body = {'title': 'Новая линейка', 'owner': 'Продакт', 'request_key': str(uuid4())}
    first = client.post('/v2/development', json=body)
    assert first.status_code == 201, first.text
    assert client.post('/v2/development', json=body).json()['id'] == first.json()['id']
    assert client.post('/v2/development', json={**body, 'title': 'Другой продукт'}).status_code == 409


def test_channel_economics_includes_logistics_ads_returns_and_tax():
    from apps.api.services.development import economics
    row = {'channel': 'WB', 'price': '1000', 'cost': '300', 'fees_pct': '20', 'logistics': '50', 'ad_pct': '10',
           'returns_unit': '20', 'tax_unit': '30', 'min_margin_pct': '20', 'source_note': 'План запуска'}
    result = economics([row])[0]
    assert result['profit'] == '300.00' and result['margin_pct'] == '30.00' and result['margin_ok']


def test_full_dossier_to_first_batch_and_review_tasks(client):
    from apps.api.models import SKU
    from apps.api.sample_models import SupplierSample
    from apps.api.workspace_models import Quote, PurchaseOrder, Receipt, QualityDocument, ContentCard
    from apps.api.food_models import FoodSpecification
    login(client); row, fields = dossier(client)
    path = '/v2/development/' + row['id']
    with Session(app.state.engine) as db:
        product = db.get(SKU, row['sku_id']); product.status = 'active'
        db.add(SupplierSample(tenant_id='demo', supplier_id=row['supplier_id'], sku_id=row['sku_id'], request_key=str(uuid4()), request_hash='sample',
            quantity=1, due_on=now().date(), criteria=['Вкус'], status='accepted', evaluation={'Вкус': True}, decision_reason='Образец принят'))
        db.add(Quote(tenant_id='demo', supplier_id=row['supplier_id'], sku_id=row['sku_id'], quantity=100, unit_price=50, shipping=0, duties=0, tax=0,
            certification=0, currency='RUB', exchange_rate=1, rate_date=now().date(), source='КП производителя'))
        order = PurchaseOrder(tenant_id='demo', supplier_id=row['supplier_id'], sku_id=row['sku_id'], quantity=100, unit_cost=50,
            expected_on=now().date(), status='approved', note='Первая партия')
        db.add(order); db.flush()
        db.add(Receipt(tenant_id='demo', order_id=order.id, received=100, defective=0, remaining=100, lot='STM-1',
            expires_on=now().date()+timedelta(days=180), note='Принято по качеству'))
        db.add(FoodSpecification(tenant_id='demo', sku_id=row['sku_id'], facts_confirmed=True))
        db.add(QualityDocument(tenant_id='demo', sku_id=row['sku_id'], number='STM-DOC', kind='declaration',
            valid_from=now().date()-timedelta(days=1), valid_until=now().date()+timedelta(days=365), file_ref='https://factory.example/doc.pdf'))
        db.add(ContentCard(tenant_id='demo', sku_id=row['sku_id'], channel='WB', title='Гранола', description='Согласованные материалы', facts={}, status='approved'))
        db.commit(); order_id = order.id
    channel = {'channel': 'WB', 'price': '200', 'cost': '50', 'fees_pct': '20', 'logistics': '10', 'ad_pct': '5',
        'returns_unit': '2', 'tax_unit': '5', 'min_margin_pct': '20', 'source_note': 'Согласованный расчёт запуска'}
    row = client.put(path, json={**fields, 'version': row['version'], 'economics': [channel], 'order_id': order_id}).json()
    for target in ('manufacturer', 'samples', 'economics', 'approval', 'production'):
        if target == 'production':
            for kind in ('contract', 'packaging'):
                ground = {'version': row['version'], 'context_hash': row['context_hash'], 'request_key': str(uuid4()),
                    'kind': kind, 'mode': 'manual', 'source_note': 'Проверен документ текущей версии',
                    'document_ref': 'Внешний документ запуска ' + kind, 'document_version': '1', 'decided_by': 'Уполномоченный сотрудник',
                    'observed_on': now().date().isoformat(), 'confirmed': True}
                result = client.post(path+'/production-basis', json=ground)
                assert result.status_code == 200, result.text
                row = result.json()
        response = client.post(path+'/actions', json={'version': row['version'], 'action': 'advance', 'note': 'Основания проверены'})
        assert response.status_code == 200, response.text
        row = response.json(); assert row['stage'] == target
    assert row['approval_current'] and 'дату производства' in row['blocker']
    for kind in ('schedule', 'batch'):
        response = client.post(path+'/milestones', json={'version': row['version'], 'kind': kind, 'source_note': 'Письмо производителя', 'scheduled_on': now().date().isoformat()})
        assert response.status_code == 200, response.text
        row = response.json()
    for target in ('receipt', 'launched'):
        response = client.post(path+'/actions', json={'version': row['version'], 'action': 'advance', 'note': 'Основания проверены'})
        assert response.status_code == 200, response.text
        row = response.json(); assert row['stage'] == target
    assert row['outcomes']['state'] == 'no_data' and row['outcomes']['profit'] is None
    with Session(app.state.engine) as db:
        tasks = list(db.scalars(select(Task).where(Task.object_ref == row['id'], Task.source.like('development_review_%'))))
        assert len(tasks) == 3 and {t.source for t in tasks} == {'development_review_30','development_review_60','development_review_90'}
        assert db.scalar(select(Receipt.remaining).where(Receipt.order_id == order_id)) == 100
    assert client.post(path+'/reviews', json={'version': row['version'], 'days': 30, 'decision': 'scale', 'note': 'Период ещё не завершён'}).status_code == 422


def test_policy_disable_prevents_queued_provider_calls(client, monkeypatch):
    class Never(Provider):
        def search(self, brief): raise AssertionError('Disabled searches must never call the provider')
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v2/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()
    settings = client.get('/v2/discovery').json()['settings']
    assert client.put('/v2/discovery/settings', json={k:settings[k] for k in ('version','monthly_runs','monthly_budget','run_reserve')} | {'enabled':False}).status_code == 200
    assert tick(app.state.engine, Never)['failed'] == 1
    assert 'выключен' in client.get('/v2/discovery/searches/'+row['id']).json()['error']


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
    response = client.post('/v2/discovery/saved', json={'request_key':str(uuid4()),'title':'Производители гранолы','brief':BRIEF,'weekly':True})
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
    assert client.get('/v2/discovery').status_code == 403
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
    assert client.get('/v2/discovery').json()['settings']['usage']['runs'] == 1


def test_food_changes_make_production_approval_stale(client):
    from apps.api.food_models import FoodSpecification
    from apps.api.services.development import evidence
    login(client); row, _ = dossier(client)
    with Session(app.state.engine) as db:
        current = db.get(DevelopmentDossier, row['id']); current.stage = 'production'
        db.add(FoodSpecification(tenant_id='demo', sku_id=row['sku_id'], facts_confirmed=True)); db.flush()
        current.decisions = {'revision': current.revision, 'source_hash': evidence(db, current)[-1]}; db.commit()
    assert client.get('/v2/development/'+row['id']).json()['approval_current']
    with Session(app.state.engine) as db:
        food = db.scalar(select(FoodSpecification).where(FoodSpecification.sku_id==row['sku_id'])); food.version += 1; food.ingredients = 'Изменённый состав'; db.commit()
    current = client.get('/v2/development/'+row['id']).json()
    assert not current['approval_current'] and 'Основания согласования изменились' in current['blocker']
    response = client.post('/v2/development/'+row['id']+'/milestones', json={'version':current['version'],'kind':'packaging','source_note':'Упаковка согласована'})
    assert response.status_code == 409


def test_budget_change_creates_a_new_revision_and_clears_approval(client):
    login(client); row, fields = dossier(client)
    with Session(app.state.engine) as db:
        current = db.get(DevelopmentDossier, row['id']); current.stage = 'production'; current.decisions = {'source_hash':'approved'}; db.commit()
    response = client.put('/v2/development/'+row['id'], json={**fields,'version':row['version'],'budget':'50000'})
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed['stage'] == 'brief' and changed['revision'] == 2 and not changed['decisions']
    assert changed['history'][-1]['snapshot']['budget'] == '50000'


def test_two_manufacturers_on_one_catalogue_are_not_merged(client, monkeypatch):
    class Directory(Provider):
        def search(self, brief):
            return [{'url':'https://directory.example/'+suffix, 'title':name, 'excerpt':name+' выпускает гранолу под СТМ.', 'kind':'search_snippet'}
                for suffix,name in [('north','Северная фабрика'),('south','Южная фабрика')]]
        def extract(self, brief, sources):
            return [{'name':s['title'],'source_url':s['url'],'summary':'Кандидат из каталога','facts':[],'unknowns':['Цена']} for s in sources]
    login(client); setup_search(client, monkeypatch)
    row = client.post('/v2/discovery/searches', json={'brief':BRIEF,'request_key':str(uuid4())}).json()
    tick(app.state.engine, Directory)
    candidates = client.get('/v2/discovery/searches/'+row['id']).json()['candidates']
    assert {c['name'] for c in candidates} == {'Северная фабрика','Южная фабрика'}


def test_codex_search_keeps_only_pages_the_search_returned(client, monkeypatch):
    import json as js
    from apps.api.connectors import codex_cli
    from apps.api.services import discovery
    from apps.api.services.discovery_provider import CodexDiscoveryProvider
    monkeypatch.setenv('DISCOVERY_PROVIDER', 'codex'); monkeypatch.setenv('DISCOVERY_TENANT_ID', 'demo')
    monkeypatch.setattr(codex_cli, 'binary', lambda: '/bin/true')
    login(client)
    assert client.put('/v2/discovery/settings', json={'version': 0, 'enabled': True, 'monthly_runs': 5, 'monthly_budget': '20', 'run_reserve': '1'}).status_code == 200
    assert client.get('/v2/discovery').json()['settings']['configured']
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
    identity = client.post('/v2/discovery/searches', json={'brief': BRIEF, 'request_key': str(uuid4())}).json()['id']
    assert discovery.worker_tick(app.state.engine)['runner'] == 'ai'  # the main worker leaves it to the AI runner
    assert tick(app.state.engine)['processed'] == 1
    row = client.get('/v2/discovery/searches/' + identity).json()
    assert row['status'] == 'completed' and row['estimated_cost'] == '0.0000'
    assert [s['url'] for s in row['sources']] == ['https://factory.example/'] and row['sources'][0]['kind'] == 'ai_web_search'
    assert [c['name'] for c in row['candidates']] == ['Фабрика гранолы']
    assert [f['field'] for f in row['candidates'][0]['facts']] == ['stm'] and 'Цена' in row['candidates'][0]['unknowns']
    prompt, search, limited = calls[0]
    assert search and not limited and BRIEF['query'] in prompt
    with pytest.raises(ProviderError):
        provider = CodexDiscoveryProvider('demo', Decimal(1)); provider.answer = 'не JSON'; provider.extract(BRIEF, [])
