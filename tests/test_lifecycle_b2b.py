"""Cross-domain automation, bounded recovery, permissions and B2B outcomes."""
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from test_workspace import sku, supplier
from apps.api.main import app
from apps.api.models import now, Task
from apps.api.security import actor
from apps.api.workspace_models import Employee, PurchaseOrder, Receipt, Deal, Customer, CRMActivity, QualityDocument
from apps.api.lifecycle_models import LifecyclePolicy, LifecycleCase, B2BTrack
from apps.api.services.lifecycle import defaults, tick
from apps.api.services.task_transitions import change_status
from test_postgres import postgres


def owner():
    with Session(app.state.engine) as db:
        employee = db.scalar(select(Employee).where(Employee.tenant_id == 'demo', Employee.subject == 'demo:head'))
        if not employee: db.add(Employee(tenant_id='demo', subject='demo:head', name='Владелец правил', roles=['head'], active=True))
        db.commit()


def policy(client, active='orders', version=0, **overrides):
    rules = defaults()
    for key in rules: rules[key]['mode'] = 'active' if key == active else 'disabled'
    rules.update(overrides)
    response = client.put('/v2/lifecycle/policy', json={'version': version, 'rules': rules})
    assert response.status_code == 200, response.text
    return response.json()


def order(client):
    product, vendor = sku(client), supplier(client)
    with Session(app.state.engine) as db:
        row = PurchaseOrder(tenant_id='demo', supplier_id=vendor, sku_id=product['id'], quantity=100,
            unit_cost=10, expected_on=now().date()-timedelta(days=2), status='approved', approved_by='demo:head')
        db.add(row); db.commit(); return row.id


def track_data(client):
    product = sku(client)
    with Session(app.state.engine) as db:
        customer = Customer(tenant_id='demo', name='Сеть кофеен'); db.add(customer); db.flush()
        deal = Deal(tenant_id='demo', customer_id=customer.id, title='Листинг гранолы', amount=1000,
            owner_role='marketplace_manager', expected_on=now().date()-timedelta(days=1)); db.add(deal); db.commit()
        return {'request_key': str(uuid4()), 'deal_id': deal.id, 'sku_id': product['id'], 'due_on': str(now().date()), 'next_step': 'Отправить образец на дегустацию'}


def test_centre_tenant_permissions_and_empty_sources(client):
    assert client.get('/v2/lifecycle').status_code == 401
    login(client, 'viewer'); data = client.get('/v2/lifecycle').json()
    assert not data['policy']['can_configure']
    assert not {r['code'] for r in data['groups']} & {'orders', 'payments', 'crm', 'knowledge', 'development'}
    login(client); order(client)
    app.dependency_overrides[actor] = lambda: {'id': 'foreign', 'roles': ['head'], 'tenant_id': 'other'}
    response = client.get('/v2/lifecycle'); assert response.status_code == 200, response.text
    assert response.json()['total'] == 0 and all(g['source_count'] == 0 for g in response.json()['groups'])
    assert client.get('/v2/lifecycle?rule=unknown').status_code == 422


def test_policy_cas_no_implicit_mutations_and_missing_owner(client):
    login(client); identity = order(client)
    assert client.get('/v2/lifecycle?rule=orders').json()['items'][0]['id'] == identity
    assert client.post('/v2/lifecycle/check').status_code == 422
    assert policy(client)['version'] == 1
    assert client.put('/v2/lifecycle/policy', json={'version': 0, 'rules': defaults()}).status_code == 409
    result = client.post('/v2/lifecycle/check').json()
    assert result['blocked'] == 'authority_revoked'
    with Session(app.state.engine) as db:
        assert not db.scalar(select(Task.id).where(Task.source == 'lifecycle_orders'))


def test_active_task_once_manual_close_suppression_resolution_and_recurrence(client):
    login(client); identity = order(client); owner(); policy(client)
    first = client.post('/v2/lifecycle/check'); assert first.status_code == 200, first.text
    assert first.json()['created'] == 1
    assert client.post('/v2/lifecycle/check').json()['created'] == 0
    with Session(app.state.engine) as db:
        task = db.scalar(select(Task).where(Task.source == 'lifecycle_orders', Task.object_ref == identity))
        change_status(db, task, task.version, 'done', mode='manual', source_kind='test.manual'); db.commit()
    assert client.post('/v2/lifecycle/check').json()['created'] == 0
    with Session(app.state.engine) as db:
        row = db.get(PurchaseOrder, identity); row.expected_on = now().date()+timedelta(days=2); db.commit()
    client.post('/v2/lifecycle/check')
    with Session(app.state.engine) as db:
        assert not db.scalar(select(LifecycleCase).where(LifecycleCase.object_id == identity)).active
        db.get(PurchaseOrder, identity).expected_on = now().date()-timedelta(days=2); db.commit()
    assert client.post('/v2/lifecycle/check').json()['created'] == 1
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.source == 'lifecycle_orders', Task.object_ref == identity)) == 2


def test_observe_no_task_changes_then_active_resolves_and_deleted_source_cancels(client):
    login(client); identity = order(client); owner(); policy(client)
    client.post('/v2/lifecycle/check')
    policy(client, active=None, version=1, orders={'mode': 'observe', 'days': 0})
    with Session(app.state.engine) as db:
        db.get(PurchaseOrder, identity).status = 'received'; db.commit()
    assert client.post('/v2/lifecycle/check').json()['closed'] == 0
    policy(client, version=2)
    assert client.post('/v2/lifecycle/check').json()['closed'] == 1
    with Session(app.state.engine) as db:
        db.get(PurchaseOrder, identity).status = 'approved'; db.commit()
    client.post('/v2/lifecycle/check')
    with Session(app.state.engine) as db: db.delete(db.get(PurchaseOrder, identity)); db.commit()
    assert client.post('/v2/lifecycle/check').json()['closed'] == 1
    with Session(app.state.engine) as db:
        assert db.scalar(select(Task).where(Task.source == 'lifecycle_orders', Task.status == 'cancelled'))


def test_worker_authority_revocation_and_separate_config_version(client):
    login(client); order(client); owner(); policy(client)
    assert tick(app.state.engine)['runs'] == 1
    assert tick(app.state.engine)['runs'] == 0
    with Session(app.state.engine) as db:
        p = db.scalar(select(LifecyclePolicy)); assert p.version == 1
        employee = db.scalar(select(Employee).where(Employee.subject == 'demo:head')); employee.active = False; db.commit()
    tick(app.state.engine, now()+timedelta(minutes=6))
    with Session(app.state.engine) as db:
        assert db.scalar(select(LifecyclePolicy)).last_result['blocked'] == 'authority_revoked'


def test_worker_rolls_back_failed_tenant_and_continues_without_leaking_payload(client, monkeypatch):
    from apps.api.services import lifecycle
    login(client); order(client); owner(); policy(client)
    with Session(app.state.engine) as db:
        source = db.scalar(select(LifecyclePolicy)); rules = source.rules
        db.add(Employee(tenant_id='second', subject='owner2', name='Владелец', roles=['head'], active=True))
        db.add(LifecyclePolicy(tenant_id='second', creator='owner2', actor_roles=['head'], rules=rules))
        db.add(PurchaseOrder(tenant_id='second', supplier_id='supplier', sku_id='sku', quantity=10,
            unit_cost=2, expected_on=now().date()-timedelta(days=2), status='approved')); db.commit()
    original = lifecycle.exception_task
    def broken(db, tenant, *args, **kwargs):
        task = original(db, tenant, *args, **kwargs)
        if tenant == 'demo': raise RuntimeError('private source secret=do-not-log')
        return task
    monkeypatch.setattr(lifecycle, 'exception_task', broken)
    result = tick(app.state.engine)
    assert result == {'runs': 1, 'failed': 1}
    with Session(app.state.engine) as db:
        assert not db.scalar(select(Task.id).where(Task.source == 'lifecycle_orders', Task.tenant_id == 'demo'))
        assert db.scalar(select(Task.id).where(Task.source == 'lifecycle_orders', Task.tenant_id == 'second'))
        assert 'secret' not in str(db.scalar(select(LifecyclePolicy).where(LifecyclePolicy.tenant_id == 'demo')).last_result)


def test_bounded_cursor_reaches_second_page_without_closing_unobserved_cases(client):
    login(client); product = sku(client); owner(); policy(client)
    with Session(app.state.engine) as db:
        for number in range(105):
            db.add(PurchaseOrder(id=f'bounded-{number:03}', tenant_id='demo', supplier_id='vendor', sku_id=product['id'],
                quantity=10, unit_cost=2, expected_on=now().date()-timedelta(days=1), status='approved'))
        db.commit()
    assert client.post('/v2/lifecycle/check').json()['created'] == 100
    assert client.post('/v2/lifecycle/check').json()['created'] == 5
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.source == 'lifecycle_orders', Task.status == 'open')) == 105


def test_lots_and_replaced_quality_document(client):
    login(client); product = sku(client); identity = order(client)
    with Session(app.state.engine) as db:
        db.add(Receipt(tenant_id='demo', order_id=identity, received=100, remaining=100, defective=0,
            quarantined=True, expires_on=now().date()+timedelta(days=100), lot='Карантин', note=''))
        db.add(QualityDocument(tenant_id='demo', sku_id=product['id'], kind='declaration', number='old',
            valid_from=now().date()-timedelta(days=100), valid_until=now().date()-timedelta(days=1), file_ref='old.pdf'))
        db.add(QualityDocument(tenant_id='demo', sku_id=product['id'], kind='declaration', number='new',
            valid_from=now().date()-timedelta(days=1), valid_until=now().date()+timedelta(days=100), file_ref='new.pdf')); db.commit()
    assert client.get('/v2/lifecycle?rule=lots').json()['page_total'] == 1
    assert client.get('/v2/lifecycle?rule=documents').json()['page_total'] == 0


def test_existing_domain_tasks_are_reused_without_taking_over_their_lifecycle(client):
    login(client); identity = order(client); owner(); policy(client)
    with Session(app.state.engine) as db:
        task = Task(tenant_id='demo', source='supply_delayed', object_ref=identity, title='Уточнить перенос поставки',
            role='buyer', due_at=now()); db.add(task); db.commit(); task_id = task.id
    assert client.post('/v2/lifecycle/check').json()['created'] == 0
    with Session(app.state.engine) as db:
        assert db.scalar(select(LifecycleCase).where(LifecycleCase.object_id == identity)).task_id == task_id
        db.get(PurchaseOrder, identity).expected_on = now().date()+timedelta(days=3); db.commit()
    assert client.post('/v2/lifecycle/check').json()['closed'] == 0
    with Session(app.state.engine) as db: assert db.get(Task, task_id).status == 'open'


def test_document_and_expiry_checks_delegate_existing_rules_while_quarantine_has_own_task(client):
    login(client); identity = order(client); owner(); policy(client, active='lots')
    with Session(app.state.engine) as db:
        lot = Receipt(tenant_id='demo', order_id=identity, remaining=10, received=10, defective=0, lot='Проверка', note='',
            quarantined=True, expires_on=now().date()+timedelta(days=5)); db.add(lot); db.flush()
        db.add(Task(tenant_id='demo', source='lot_expiring', object_ref=lot.id, title='Решить срок партии', role='logistician', due_at=now()))
        db.commit(); lot_id = lot.id
    data = client.get('/v2/lifecycle').json()
    assert {g['code']: g['mode'] for g in data['groups']}['documents'] == 'domain'
    assert {g['code']: g['mode'] for g in data['groups']}['expiry'] == 'domain'
    assert not set(data['policy']['rules']) & {'documents', 'expiry'}
    assert client.post('/v2/lifecycle/check').json()['created'] == 1
    with Session(app.state.engine) as db:
        task = db.scalar(select(Task).where(Task.source == 'lifecycle_lots')); assert 'карантине' in task.title
        db.get(Receipt, lot_id).quarantined = False; db.commit()
    assert client.post('/v2/lifecycle/check').json()['closed'] == 1
    with Session(app.state.engine) as db:
        assert db.scalar(select(Task).where(Task.source == 'lot_expiring', Task.object_ref == lot_id)).status == 'open'


def test_crm_existing_followup_is_detected_through_activity_not_deal_ref(client):
    login(client); body = track_data(client)
    with Session(app.state.engine) as db:
        task = Task(tenant_id='demo', title='Звонок', role='marketplace_manager', source='crm_followup', object_ref='activity', due_at=now()+timedelta(days=1)); db.add(task); db.flush()
        db.add(CRMActivity(tenant_id='demo', deal_id=body['deal_id'], task_id=task.id, kind='call', text='Связаться', actor='demo:head')); db.commit()
    items = client.get('/v2/lifecycle?rule=crm').json()['items']
    assert body['deal_id'] not in [item['id'] for item in items]


def test_b2b_idempotent_creation_strict_evidence_cas_and_complete_path(client):
    login(client); body = track_data(client)
    response = client.post('/v2/b2b', json=body); assert response.status_code == 201, response.text
    row = response.json()
    assert client.post('/v2/b2b', json=body).json()['id'] == row['id']
    assert client.post('/v2/b2b', json={**body, 'next_step': 'Другой шаг'}).status_code == 409
    assert client.post('/v2/b2b', json={**body, 'request_key': str(uuid4())}).status_code == 409
    url = '/v2/b2b/' + row['id'] + '/decisions'
    decision = {'request_key': str(uuid4()), 'version': 1, 'action': 'advance', 'source_ref': 'Протокол 12', 'note': 'Образец принят клиентом',
        'due_on': body['due_on'], 'next_step': 'Согласовать условия'}
    assert client.post(url, json={**decision, 'note': ''}).status_code == 422
    result = client.post(url, json=decision); assert result.status_code == 200, result.text
    assert result.json()['stage'] == 'terms'
    assert client.post(url, json=decision).json()['version'] == 2
    assert client.post(url, json={**decision, 'request_key': str(uuid4())}).status_code == 409
    for version, stage in enumerate(['listing', 'first_order', 'repeat', 'complete'], 2):
        result = client.post(url, json={**decision, 'request_key': str(uuid4()), 'version': version})
        assert result.status_code == 200, result.text
        assert result.json()['stage'] == stage
    assert len(client.get('/v2/b2b/'+row['id']+'/evidence').json()['items']) == 6
    assert client.post(url, json={**decision, 'request_key': str(uuid4()), 'version': 6}).status_code == 422


def test_b2b_tenant_owner_and_lost_deal_guards(client):
    login(client); body = track_data(client); row = client.post('/v2/b2b', json=body).json()
    login(client, 'product_manager')
    assert client.post('/v2/b2b', json={**body, 'request_key': str(uuid4())}).status_code == 403
    login(client)
    with Session(app.state.engine) as db:
        db.get(Deal, body['deal_id']).stage = 'lost'; db.commit()
    decision = {'request_key': str(uuid4()), 'version': 1, 'action': 'advance', 'source_ref': 'Протокол', 'note': 'Подтверждён этап', 'due_on': body['due_on'], 'next_step': 'Следующий шаг'}
    assert client.post('/v2/b2b/'+row['id']+'/decisions', json=decision).status_code == 422
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    assert client.get('/v2/b2b/'+row['id']+'/evidence').status_code == 404
    assert client.get('/v2/b2b').json()['items'] == []


def test_payment_signal_uses_partial_recorded_payments_and_exact_order_link(client):
    from test_supplier_payments_v2 import approved_order, act, screen
    login(client); identity = approved_order(client)
    row = next(r for r in screen(client)['items'] if r['order_id'] == identity)
    past = str(now().date()-timedelta(days=2))
    act(client, identity+'/terms', {'version': 0, 'order_version': row['order_version'],
        'stages': [{'stage_id': 's1', 'label': 'Предоплата', 'due_on': past, 'amount': '1000.00'}]})
    assert client.get('/v2/lifecycle?rule=payments').json()['page_total'] == 0
    act(client, identity+'/confirm', {'version': 1, 'order_version': row['order_version']})
    result = client.get('/v2/lifecycle?rule=payments'); assert result.status_code == 200, result.text
    assert result.json()['items'][0]['href'] == '/finance/cashflow?order='+identity
    act(client, identity+'/payments', {'version': 2, 'order_version': row['order_version'], 'stage_id': 's1', 'amount': '300.00', 'paid_on': str(now().date())})
    assert client.get('/v2/lifecycle?rule=payments').json()['page_total'] == 1
    act(client, identity+'/payments', {'version': 3, 'order_version': row['order_version'], 'stage_id': 's1', 'amount': '700.00', 'paid_on': str(now().date())})
    assert client.get('/v2/lifecycle?rule=payments').json()['page_total'] == 0


def test_payment_paging_and_exact_lookup_are_not_limited_to_first_300(client):
    login(client); product = sku(client)
    with Session(app.state.engine) as db:
        db.add_all([PurchaseOrder(id=f'page-{n:03}', tenant_id='demo', supplier_id='supplier', sku_id=product['id'], quantity=10,
            unit_cost=2, expected_on=now().date()+timedelta(days=n), status='approved') for n in range(305)])
        db.commit()
    page = client.get('/v2/finance/supplier-payments?offset=300&limit=25').json()
    assert len(page['items']) == 5 and page['pagination']['total'] == 305
    assert page['summary_scope'] == 'current_page'
    exact = client.get('/v2/finance/supplier-payments?order_id=page-000').json()
    assert [r['order_id'] for r in exact['items']] == ['page-000']
    assert not client.get('/v2/finance/supplier-payments?order_id=foreign').json()['items']


def test_b2b_evidence_immutable_in_sqlite(client):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    login(client); body = track_data(client); client.post('/v2/b2b', json=body)
    with app.state.engine.begin() as connection:
        with pytest.raises(DBAPIError, match='append-only'):
            connection.execute(text("UPDATE b2b_product_evidence SET note='changed'"))


def test_upgrade_rehearsal_preserves_source_and_existing_records(client, tmp_path):
    import hashlib
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from scripts.prepare_lifecycle_release import prepare
    login(client)
    config = Config('alembic.ini')
    with app.state.engine.begin() as connection:
        config.attributes['connection'] = connection
        command.downgrade(config, 'c7a3e5d9b1f2')
    source = Path(app.state.engine.url.database)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    target = tmp_path/'verified.db'
    result = prepare(source, target)
    from alembic.script import ScriptDirectory
    assert result['source_revision'] == 'c7a3e5d9b1f2' and result['target_revision'] == ScriptDirectory.from_config(config).get_current_head()
    assert result['schema_drift'] == 0 and 'b2b_product_evidence' in result['new_tables']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert result['preserved_table_counts']['skus'] > 0
    with pytest.raises(FileExistsError): prepare(source, target)


def assert_early_schema_repair(engine):
    from alembic import command
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text, inspect
    from apps.api.database import migrate
    from apps.api.discovery_models import DiscoverySearch, DiscoveryCandidate, SavedDiscovery
    config = Config('alembic.ini')
    with engine.connect() as connection:
        config.attributes['connection'] = connection; command.downgrade(config, 'd8b4a6c2e1f0')
    with Session(engine) as db:
        search = DiscoverySearch(tenant_id='demo', creator='demo:head', actor_roles=['head'], request_key='legacy-request', request_hash='f'*64, brief={}); db.add(search); db.flush()
        db.add_all([DiscoveryCandidate(tenant_id='demo', search_id=search.id, identity_key=str(n), name='Фабрика' if n < 2 else 'Другая фабрика', source_url='https://directory.example/'+str(n)) for n in range(3)])
        db.add(SavedDiscovery(tenant_id='demo', creator='demo:head', creator_roles=['head'], title='Мониторинг', brief={}, request_key='legacy-saved', weekly=True, next_run_at=now()))
        db.commit()
    with engine.begin() as connection:
        operations = Operations(MigrationContext.configure(connection))
        convention = {'uq': 'uq_%(table_name)s_%(column_0_name)s_%(column_1_name)s_%(column_2_name)s'}
        with operations.batch_alter_table('discovery_candidates', naming_convention=convention) as batch:
            constraint = next(c for c in inspect(connection).get_unique_constraints('discovery_candidates') if c['column_names'] == ['tenant_id', 'search_id', 'identity_key'])
            batch.drop_constraint(constraint['name'] or 'uq_discovery_candidates_tenant_id_search_id_identity_key', type_='unique')
            batch.drop_column('identity_key')
            batch.create_unique_constraint('uq_legacy_candidate_url', ['tenant_id', 'search_id', 'source_url'])
        with operations.batch_alter_table('discovery_searches') as batch: batch.drop_column('actor_roles')
        with operations.batch_alter_table('saved_discoveries') as batch:
            batch.drop_column('creator_roles'); batch.drop_column('last_error')
    migrate(engine)
    with Session(engine) as db:
        rows = db.scalars(select(DiscoveryCandidate)).all()
        assert len(rows) == 3 and len({row.identity_key for row in rows}) == 3
        assert db.scalar(select(DiscoverySearch)).actor_roles == []
        saved = db.scalar(select(SavedDiscovery)); assert not saved.weekly and saved.creator_roles == []
        assert saved.title == 'Мониторинг'


def test_early_discovery_schema_repairs_without_merging_or_granting_authority(client):
    assert_early_schema_repair(app.state.engine)


def test_native_postgres_early_schema_repair(postgres):
    assert_early_schema_repair(postgres)


def test_native_postgres_migration_concurrent_claim_and_evidence_guards(postgres):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from apps.api.models import Base
    from apps.api.lifecycle_models import B2BEvidence
    with postgres.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
    with Session(postgres) as db:
        db.add(Employee(tenant_id='native', subject='owner', name='Владелец', roles=['head'], active=True))
        rules = defaults()
        for key in rules: rules[key]['mode'] = 'active' if key == 'orders' else 'disabled'
        db.add(LifecyclePolicy(tenant_id='native', creator='owner', actor_roles=['head'], rules=rules))
        db.add(PurchaseOrder(tenant_id='native', supplier_id='s', sku_id='sku', quantity=10, unit_cost=2, expected_on=now().date()-timedelta(days=2), status='approved'))
        db.add(B2BEvidence(tenant_id='native', track_id='track', request_key='key', request_hash='f'*64, action='created', source_ref='', note='', actor='owner', snapshot={}))
        db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: tick(postgres), range(2)))
    with Session(postgres) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.source == 'lifecycle_orders')) == 1
    with postgres.begin() as connection:
        with pytest.raises(DBAPIError, match='append-only'):
            connection.execute(text("DELETE FROM b2b_product_evidence"))
