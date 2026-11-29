"""PA1 HTTP, tenant, version, completeness and OpenAPI regression contracts."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import socket
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, Base, SKU, Task, now
from apps.api.report_models import FactSKUDay, FACT_METRICS, BITS
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as MPFact, MarketplaceJob as Job, MarketplacePage as Page
from apps.api.workspace_models import Employee, Review
from apps.api.mp_action_models import MPAction
from apps.api.security import actor
from apps.api.services import platform_core as core
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

READS = ['/v3/myday', '/v3/tasks', '/v3/tasks/board', '/v3/tasks/calendar?month=2026-11', '/v3/tasks/task',
         '/v3/products', '/v3/products/sku', '/v3/products/sku/timeline',
         '/v3/sales/overview?period=2026-10', '/v3/sales/abc', '/v3/sales/trends', '/v3/sales/geo',
         '/v3/sales/funnel', '/v3/sales/prices', '/v3/sales/ads']


def user(role='head', tenant='pa1', identity='person'):
    return {'id': identity, 'tenant_id': tenant, 'roles': [role], 'demo': False}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **kw): raise AssertionError('PA1 tests must not use network')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(core, 'now', lambda: datetime(2026, 11, 14, 12, tzinfo=timezone.utc))


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'pa1.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine, monkeypatch):
    old = getattr(app.state, 'engine', None)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    app.dependency_overrides[actor] = lambda: user()
    # These tests intentionally replace authentication. Snapshot publication
    # must resolve the same synthetic actor as the HTTP dependency.
    from apps.api.services import platform_snapshots
    monkeypatch.setattr(platform_snapshots, 'current_actor', lambda *_: app.dependency_overrides[actor]())
    class WorkerClient(TestClient):
        def request(self, method, url, *args, **kwargs):
            response = super().request(method, url, *args, **kwargs)
            if response.status_code in (202, 503) and response.headers.get('Retry-After') == '2':
                from apps.api.platform_snapshot_models import PlatformReadSnapshot
                with Session(engine) as db:
                    pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.payload.is_(None)))]
                for key in pending:
                    assert platform_snapshots.refresh(engine, key)
                response = super().request(method, url, *args, **kwargs)
            return response
    yield WorkerClient(app)
    app.dependency_overrides.clear(); app.state.engine = old


@pytest.fixture
def populated(engine):
    with Session(engine) as db:
        for tenant, identity in [('pa1', 'sku'), ('other', 'secret')]:
            db.add(SKU(id=identity, tenant_id=tenant, code=identity, name='Товар '+identity, category='Еда', brand='Slim',
                       stock=3, price=100, cost=20, status='active'))
        db.add(SKU(id='empty', tenant_id='pa1', code='empty', name='Без продаж', category='Еда', stock=0, price=50, cost=0, status='active'))
        db.add(Employee(id='employee', tenant_id='pa1', subject='person', name='Менеджер', roles=['marketplace_manager']))
        for identity, tenant in [('task', 'pa1'), ('other-task', 'other')]:
            db.add(Task(id=identity, tenant_id=tenant, title='Проверить карточку', role='marketplace_manager', source='manual',
                        status='open', assignee_id='employee' if tenant == 'pa1' else None, object_ref='sku', due_at=now()+timedelta(days=1)))
        for provider in ('wb', 'ozon', 'ym'):
            db.add(Account(id=provider, tenant_id='pa1', provider=provider, account_key='one', label=provider, secret_ref='unused'))
            db.add(Offer(id='offer-'+provider, tenant_id='pa1', account_id=provider, external_sku='1', sku_id='sku',
                         unit_factor=1, confirmed_by='person'))
            db.add(Offer(id='empty-'+provider, tenant_id='pa1', account_id=provider, external_sku='2', sku_id='empty',
                         unit_factor=1, confirmed_by='person'))
            for offset in range(70):
                day = date(2026, 11, 13)-timedelta(days=offset)
                for grain, offer, sku in [('provider', '', None), ('offer', '1', 'sku')]:
                    values = {k: Decimal(0) for k in FACT_METRICS}
                    if grain == 'offer': values.update(revenue=Decimal('100.01'), units=2, revenue_operational=Decimal('100.01'),
                        cogs=20, profit_known=70, returns_amount=0)
                    db.add(FactSKUDay(tenant_id='pa1', day=day, provider=provider, account_id=provider,
                        sku_id=sku, offer=offer, grain=grain, complete_mask=sum(BITS.values()), **values))
            db.add(MPFact(tenant_id='pa1', account_id=provider, kind='prices', source_id='price', external_sku='1', day=date(2026,11,13),
                category='price', amount=99, quantity=1, raw={'sizes':[{'price':110}], 'discount':10, 'price':{'price':'99'}}, payload_hash='h', job_id='none'))
        for kind, raw, amount, quantity, category in [
            ('sales', {'countryName':'Россия', 'regionName':'Москва', 'oblastOkrugName':'Центральный федеральный округ'}, 100, 2, 'sale'),
            ('funnel', {'selected':{'openCount':200, 'cartCount':30, 'orderCount':10}, 'past':{'openCount':100, 'cartCount':20, 'orderCount':5}}, 0, 0, 'funnel'),
            ('ads', {'views':500, 'clicks':20, 'name':'Реклама товара', 'sum_price':300}, 25, 2, 'campaign'),
            ('stocks', {}, 0, 3, 'quantity')]:
            db.add(MPFact(tenant_id='pa1',account_id='wb',kind=kind,source_id=kind,external_sku='1',day=date(2026,11,13),
                category=category,amount=amount,quantity=quantity,raw=raw,payload_hash='h',job_id='none'))
        db.add(Job(id='catalog-job',tenant_id='pa1',account_id='wb',stream_id='catalog',kind='catalog',status='done',
                   since=date(2026,11,13),until=date(2026,11,13),next_attempt_at=now()))
        db.add(Page(tenant_id='pa1',job_id='catalog-job',number=1,request_cursor={},next_cursor={},payload_hash='h',
            payload=[{'nmID':1,'title':'Карточка WB','vendorCode':'sku','photos':[],'description':'Краткое описание','characteristics':[]}]))
        db.add(Review(tenant_id='pa1',source_id='r',channel='wb',sku_id='sku',text='Хороший товар',rating=5,safety_flag=False))
        db.add(MPAction(tenant_id='pa1',provider='wb',kind='price_update',subject='1',payload={},preview={},created_by='person'))
        db.commit()


@pytest.mark.parametrize('path', READS)
def test_populated_endpoint(client, populated, path):
    response = client.get(path)
    assert response.status_code == 200, response.text
    assert 'secret' not in response.text and 'other-task' not in response.text


@pytest.mark.parametrize('path', READS)
def test_empty_endpoint(client, path):
    response = client.get(path)
    expected = 404 if path.split('?')[0] in ('/v3/tasks/task', '/v3/products/sku', '/v3/products/sku/timeline') else 200
    assert response.status_code == expected, response.text
    if path.startswith('/v3/sales/overview'):
        assert response.json()['current']['revenue']['value'] is None
        assert response.json()['current']['revenue']['reason']


@pytest.mark.parametrize('path', READS)
def test_endpoint_requires_identity(client, path):
    app.dependency_overrides.pop(actor)
    assert client.get(path).status_code == 401


@pytest.mark.parametrize('path', [p for p in READS if '/sales/' in p])
def test_sales_domain_rights(client, populated, path):
    app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get(path).status_code == 403


@pytest.mark.parametrize('role', ['marketplace_manager', 'designer'])
def test_finance_redaction(client, populated, role):
    app.dependency_overrides[actor] = lambda: user(role)
    paths = ['/v3/myday', '/v3/products', '/v3/products/sku']
    if role == 'marketplace_manager': paths += ['/v3/sales/overview', '/v3/sales/abc', '/v3/sales/ads', '/v3/sales/prices']
    for path in paths:
        response = client.get(path); assert response.status_code == 200, response.text
        def walk(value):
            if isinstance(value, dict):
                if value.get('reason') == core.REDACTED and 'value' in value:
                    assert value['value'] is None and value['known_value'] is None
                for key, item in value.items():
                    protected = {'revenue', 'cost', 'price', 'margin', 'spend', 'unit_cost', 'profit', 'cogs', 'average_price'}
                    if path == '/v3/sales/prices': protected -= {'price', 'average_price'}
                    if key in protected and isinstance(item, dict) and 'value' in item:
                        assert item['value'] is None and item['known_value'] is None, (path, key, item)
                    walk(item)
            elif isinstance(value, list):
                for item in value: walk(item)
        walk(response.json())
    assert client.get('/v3/products?has_cost=true').status_code == 403
    assert client.get('/v3/myday?role=head').status_code == 403


def test_overview_matches_exact_fact_sums(client, populated, engine):
    response = client.get('/v3/sales/overview?period=2026-10').json()
    assert len(response['daily']) == 31*3
    assert Decimal(response['current']['revenue']['value']) == Decimal('100.01')*31*3
    assert Decimal(response['current']['units']['value']) == 2*31*3
    assert all(Decimal(p['current']['revenue']['value']) == Decimal('100.01')*31 for p in response['providers'])
    one = client.get('/v3/sales/overview?period=2026-10&provider=wb&compare=none').json()
    assert len(one['providers']) == 1 and one['previous'] is None
    with Session(engine) as db:
        guard = db.scalar(select(FactSKUDay).where(FactSKUDay.grain == 'provider', FactSKUDay.provider == 'wb', FactSKUDay.day == date(2026,10,1)))
        db.delete(guard); db.commit()
    partial = client.get('/v3/sales/overview?period=2026-10&provider=wb').json()['current']['revenue']
    assert partial['value'] is None and partial['known_value'] is not None and not partial['complete']


@pytest.mark.parametrize('period', ['bad', '2026-13', '0d', '367d', '2026-11-02:2026-11-01'])
def test_bad_period(client, period):
    assert client.get('/v3/sales/overview', params={'period': period}).status_code == 422


def test_products_cursor_filters_abc(client, populated):
    first = client.get('/v3/products?limit=1').json()
    assert first['total'] == 2 and first['next_cursor']
    second = client.get('/v3/products', params={'limit':1, 'cursor': first['next_cursor']}).json()
    assert first['items'][0]['id'] != second['items'][0]['id'] and second['next_cursor'] is None
    assert client.get('/v3/products', params={'q':'a', 'cursor':first['next_cursor']}).status_code == 422
    row = client.get('/v3/products?abc=A').json()['items'][0]
    assert row['id'] == 'sku' and row['abc'] == 'A' and len(row['sparkline']) == 8
    assert client.get('/v3/products?no_sales=true').json()['items'][0]['id'] == 'empty'
    assert client.get('/v3/products?has_cost=true').json()['items'][0]['id'] == 'sku'


def create_body(**kw):
    return {'title': 'Новая задача', 'role':'marketplace_manager', 'due_on': str(now().date()+timedelta(days=2)), **kw}


def test_task_writes_versions_audit_and_comments(client, populated, engine):
    response = client.post('/v3/tasks', json=create_body(sku_id='sku', assignee_id='employee'))
    assert response.status_code == 201, response.text
    identity = response.json()['id']; path = '/v3/tasks/'+identity
    edited = client.patch(path, json={'version':1, 'status':'in_progress',
        'checklist':[{'label':'Проверить фото'}], 'due_on': str(now().date()+timedelta(days=3))})
    assert edited.status_code == 200, edited.text
    data = edited.json(); version = data['version']
    assert data['status'] == 'in_progress' and len(data['checklist']) == 1
    assert client.patch(path, json={'version':1, 'status':'done'}).status_code == 409
    comment = client.post(path+'/comments', json={'version':version, 'text':'Проверено'})
    assert comment.status_code == 201, comment.text
    assert client.get(path).json()['comments'][0]['text'] == 'Проверено'
    assert client.post(path+'/comments', json={'version':version, 'text':'Старая версия'}).status_code == 409
    v = comment.json()['version']
    assigned = client.patch(path, json={'version':v, 'assignee_id':None})
    assert assigned.status_code == 200 and assigned.json()['assignee_id'] is None
    with Session(engine) as db:
        audits = list(db.scalars(select(Audit).where(Audit.detail['id'].as_string() == identity)))
        assert {'task.created','task.checklist_changed','task.due_changed','task.status_changed','task.comment_added','task.assigned'} <= {a.action for a in audits}


def test_role_home_content_decisions_and_read_services(client, populated):
    day = client.get('/v3/myday').json()
    assert day['decisions'][0]['kind'] == 'mp_action'
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    manager = client.get('/v3/myday').json()
    assert manager['unanswered_reviews'] == 1 and manager['reviews_reason'] is None
    assert manager['content_queue'][0]['photos'] == 0
    app.dependency_overrides[actor] = lambda: user()
    funnel = client.get('/v3/sales/funnel').json()
    assert funnel['current']['openCount']['value'] == '200'
    assert funnel['items'][0]['current']['orderCount']['value'] == '10'
    ads = client.get('/v3/sales/ads').json()
    assert Decimal(ads['items'][0]['spend']['value']) == Decimal('25.00')
    assert ads['campaigns'][0]['name'] == 'Кампания campaign · название не загружено'
    detail = client.get('/v3/products/sku').json()
    assert Decimal(detail['product']['price']['value']) == Decimal('99')
    assert 'единицу каталога' in detail['product']['price_basis']
    assert detail['content'][0]['description_length'] == len('Краткое описание')
    assert detail['content'][0]['issues']


def test_task_mutations_empty_and_unauthenticated(client):
    assert client.patch('/v3/tasks/missing',json={'version':1,'status':'done'}).status_code == 404
    assert client.post('/v3/tasks/missing/comments',json={'version':1,'text':'Тест'}).status_code == 404
    response = client.post('/v3/tasks',json=create_body())
    assert response.status_code == 201, response.text
    identity = response.json()['id']
    app.dependency_overrides.pop(actor)
    assert client.post('/v3/tasks',json=create_body()).status_code == 401
    assert client.patch('/v3/tasks/'+identity,json={'version':1,'status':'in_progress'}).status_code == 401
    assert client.post('/v3/tasks/'+identity+'/comments',json={'version':1,'text':'Тест'}).status_code == 401


def test_private_projection_cache_revokes_grants_and_invalidates_audit(engine):
    from hashlib import sha256
    from apps.api.opex_models import CashPayrollGrant
    from apps.api.services import platform_read_cache as cache
    calls = []
    with Session(engine) as db:
        def compute(): calls.append(1); return {'number':len(calls)}
        assert cache.cached(db,user(),'test',compute)['number'] == 1
        assert cache.cached(db,user(),'test',compute)['number'] == 1
        assert cache.cached(db,user(identity='second'),'test',compute)['number'] == 2
        grant = CashPayrollGrant(tenant_id='pa1',subject_hash=sha256(b'person').hexdigest(),source_ref='test')
        db.add(grant); db.commit()
        assert cache.cached(db,user(),'test',compute)['number'] == 3
        db.delete(grant); db.commit()
        assert cache.cached(db,user(),'test',compute)['number'] == 1
        db.add(Audit(tenant_id='pa1',actor='person',action='pnl.saved',detail={})); db.commit()
        assert cache.cached(db,user(),'test',compute)['number'] == 4


@pytest.mark.parametrize('operation', ['create', 'patch', 'comment'])
def test_mutation_rights_and_missing(client, populated, operation):
    def request():
        if operation == 'create': return client.post('/v3/tasks', json=create_body())
        if operation == 'patch': return client.patch('/v3/tasks/task', json={'version':1, 'status':'in_progress'})
        return client.post('/v3/tasks/task/comments', json={'version':1, 'text':'Проверка'})
    app.dependency_overrides[actor] = lambda: user('viewer')
    assert request().status_code == 403
    app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='somebody-else')
    if operation == 'create':
        assert client.post('/v3/tasks', json=create_body(role='head')).status_code == 403
    else: assert request().status_code == 403
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    if operation == 'create': assert client.post('/v3/tasks', json=create_body(sku_id='sku')).status_code == 404
    else: assert request().status_code == 404


def test_task_filters_and_cursor(client, populated, engine):
    with Session(engine) as db:
        for i in range(3): db.add(Task(id='extra'+str(i),tenant_id='pa1', title='Ещё задача', role='designer', source='manual', due_at=now()+timedelta(days=1)))
        db.commit()
    first = client.get('/v3/tasks?limit=2').json()
    second = client.get('/v3/tasks',params={'limit':2,'cursor':first['next_cursor']}).json()
    assert len(first['items']) == len(second['items']) == 2
    assert not {r['id'] for r in first['items']} & {r['id'] for r in second['items']}
    assert client.get('/v3/tasks?scope=mine').json()['total'] == 1
    assert client.get('/v3/tasks?role=designer').json()['total'] == 3
    assert client.get('/v3/tasks?source=automatic').json()['total'] == 0
    board = client.get('/v3/tasks/board').json()
    assert sum(c['total'] for c in board['columns']) == 4
    assert client.get('/v3/tasks/calendar?month=2026-13').status_code == 422


def test_failed_composite_patch_rolls_back(client, populated, engine):
    r = client.patch('/v3/tasks/task', json={'version':1, 'checklist':[{'label':'Тест'}], 'status':'done'})
    assert r.status_code == 422
    with Session(engine) as db:
        task = db.get(Task, 'task')
        assert task.version == 1 and task.checklist == []
        assert not db.scalar(select(Audit).where(Audit.action == 'task.checklist_changed'))


def test_openapi_has_typed_responses_for_all_pa1_routes():
    schema = app.openapi()
    operations = [('/v3/tasks','post'),('/v3/tasks/{identity}','patch'),('/v3/tasks/{identity}/comments','post')]
    for path in READS:
        path = path.split('?')[0].replace('/tasks/task','/tasks/{identity}').replace('/products/sku','/products/{sku}')
        operations.append((path,'get'))
    for path, method in operations:
        op = schema['paths'][path][method]
        assert '$ref' in op['responses']['201' if method == 'post' else '200']['content']['application/json']['schema']
