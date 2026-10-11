from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from apps.api.domains.supplier_directory import router
from apps.api.models import Base
from apps.api.security import actor
from apps.api.workspace_models import Supplier, PurchaseOrder, Receipt
from test_postgres import postgres  # noqa: F401

AT = datetime(2025, 1, 1, tzinfo=timezone.utc)


def seed(engine):
    with Session(engine) as db:
        for i in range(28):
            db.add(Supplier(id=f's{i:03}', tenant_id='one', name='ЁЖ %_ завод' if i == 0 else f'Factory{i:03}',
                country='Россия', language='Русский', lead_days=7, moq=2, pack_size=1, version=3, created_at=AT))
        db.add(Supplier(id='foreign', tenant_id='two', name='PRIVATE', country='RU', language='ru', lead_days=1, moq=1, pack_size=1))
        for identity, supplier, tenant in [('order', 's000', 'one'), ('zero', 's001', 'one'), ('invalid', 's002', 'one'),
                                          ('foreign-order', 's000', 'two'), ('foreign-supplier', 'foreign', 'one')]:
            db.add(PurchaseOrder(id=identity, supplier_id=supplier, tenant_id=tenant, sku_id='sku', quantity=100,
                unit_cost=Decimal('987654321.98'), expected_on=date(2025, 1, 1), note='PRIVATE'))
        for identity, order, tenant, received, defective in [('r1', 'order', 'one', 3, 1), ('r2', 'order', 'one', 6, 0),
            ('rzero', 'zero', 'one', 0, 0), ('rinvalid', 'invalid', 'one', 2, 3),
            ('bad-order', 'foreign-order', 'one', 999, 999), ('bad-receipt', 'order', 'two', 999, 999),
            ('bad-supplier', 'foreign-supplier', 'one', 999, 999)]:
            db.add(Receipt(id=identity, order_id=order, tenant_id=tenant, received=received, defective=defective,
                lot='PRIVATE', note='PRIVATE', expires_on=date(2026, 1, 1), updated_at=AT))
        db.commit()


def application(engine):
    app = FastAPI(); app.state.engine = engine; app.include_router(router)
    user = {'id': 'subject', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    return app, user


@pytest.fixture
def directory(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path/'directory.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine); seed(engine)
    app, user = application(engine)
    with TestClient(app) as client: yield client, engine, user
    engine.dispose()


def test_complete_pages_and_exact_detail_outside_page(directory):
    client, _, _ = directory
    first = client.get('/supplier-directory-page')
    assert first.status_code == 200 and first.headers['cache-control'] == 'no-store'
    page = first.json(); assert len(page['items']) == 25 and page['has_more']
    following = client.get('/supplier-directory-page', params={'cursor': page['next_cursor']}).json()
    ids = [row['id'] for row in page['items']+following['items']]
    assert len(set(ids)) == 28 and ids == sorted(ids, reverse=True) and following['next_cursor'] is None
    exact = client.get('/supplier-directory/s000')
    assert exact.status_code == 200 and exact.headers['cache-control'] == 'no-store'
    assert exact.json()['version'] == 3 and exact.json()['language'] == 'Русский'
    assert client.get('/supplier-directory/foreign').status_code == client.get('/supplier-directory/unknown').status_code == 404


def test_decimal_rates_tenant_parent_chains_and_explicit_unknown_states(directory):
    client, _, _ = directory
    row = client.get('/supplier-directory/s000').json()
    assert (row['received'], row['defective'], row['receipt_count']) == (9, 1, 2)
    assert row['defect_pct'] == '11.11' and row['quality_rating'] == '88.89' and row['rating_state'] == 'available'
    assert row['last_receipt_at'].startswith('2025-01-01')
    for identity, state in [('s001', 'undefined'), ('s002', 'invalid_source'), ('s003', 'no_data')]:
        row = client.get('/supplier-directory/'+identity).json()
        assert row['rating_state'] == state and row['defect_pct'] is row['quality_rating'] is None
    row = client.get('/supplier-directory/s003').json()
    assert row['receipt_count'] == row['received'] == 0 and row['last_receipt_at'] is None


def test_rollup_queries_only_page_ids_and_no_private_columns_or_n_plus_one(directory):
    client, engine, _ = directory
    queries = []
    def capture(_conn, _cursor, sql, parameters, *_): queries.append((sql, parameters))
    event.listen(engine, 'before_cursor_execute', capture)
    try: response = client.get('/supplier-directory-page?limit=2')
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert response.status_code == 200 and 'PRIVATE' not in response.text and '987654321' not in response.text
    selections = [(sql, params) for sql, params in queries if sql.lstrip().startswith('SELECT')]
    assert len(selections) == 2
    rollup, params = selections[1]
    assert 'GROUP BY suppliers.id' in rollup and 'suppliers.id IN' in rollup
    assert 's027' in params and 's026' in params and 's000' not in params
    for forbidden in ('unit_cost', 'sku_id', 'note', 'lot', 'supplier_quotes'):
        assert all(forbidden not in sql for sql, _ in selections)


def test_filters_cursor_scope_and_permission_directory_stricter_than_picker(directory):
    client, _, user = directory
    found = client.get('/supplier-directory-page', params={'q': 'ёж %_'}).json()['items']
    assert [row['id'] for row in found] == ['s000']
    assert len(client.get('/supplier-directory-page?q=россия&limit=100').json()['items']) == 28
    cursor = client.get('/supplier-directory-page?limit=1').json()['next_cursor']
    assert client.get('/supplier-directory-page', params={'cursor': cursor, 'status': 'found'}).status_code == 422
    user['id'] = 'other'
    assert client.get('/supplier-directory-page', params={'cursor': cursor}).status_code == 422
    user['roles'] = ['logistician']
    assert client.get('/supplier-directory-page').status_code == client.get('/supplier-directory/s000').status_code == 403
    user['roles'] = ['product_manager']
    assert client.get('/supplier-directory-page').status_code == 200


@pytest.mark.parametrize('query', ['limit=101', 'q=%20', 'status=unknown', 'cursor=bad'])
def test_invalid_requests_do_not_truncate_silently(directory, query):
    client, _, _ = directory
    assert client.get('/supplier-directory-page?'+query).status_code == 422


def test_postgres_directory_aggregation_decimal_tenant_and_unicode(postgres):
    seed(postgres)
    app, _ = application(postgres)
    with TestClient(app) as client:
        found = client.get('/supplier-directory-page', params={'q': 'ёж %_'}).json()['items']
        assert len(found) == 1 and found[0]['id'] == 's000'
        assert found[0]['received'] == 9 and found[0]['defect_pct'] == '11.11' and found[0]['quality_rating'] == '88.89'
