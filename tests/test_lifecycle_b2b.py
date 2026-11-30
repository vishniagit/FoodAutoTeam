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


def test_payment_paging_and_exact_lookup_are_not_limited_to_first_300(client):
    login(client); product = sku(client)
    with Session(app.state.engine) as db:
        db.add_all([PurchaseOrder(id=f'page-{n:03}', tenant_id='demo', supplier_id='supplier', sku_id=product['id'], quantity=10,
            unit_cost=2, expected_on=now().date()+timedelta(days=n), status='approved') for n in range(305)])
        db.commit()
    page = client.get('/v3/finance/advanced/supplier-payments?offset=300&limit=25').json()
    assert len(page['items']) == 5 and page['pagination']['total'] == 305
    assert page['summary_scope'] == 'current_page'
    exact = client.get('/v3/finance/advanced/supplier-payments?order_id=page-000').json()
    assert [r['order_id'] for r in exact['items']] == ['page-000']
    assert not client.get('/v3/finance/advanced/supplier-payments?order_id=foreign').json()['items']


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
