from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from apps.api.domains.supplier_quotes_page import router
from apps.api.domains import supply
from apps.api.models import Base, SKU
from apps.api.security import actor
from apps.api.workspace_models import Quote, Supplier
from test_postgres import postgres  # noqa: F401


def test_postgres_accepted_quote_maxima_keep_exact_tco_in_both_lists(postgres):
    seed(postgres)
    app, user = application(postgres)
    user['roles'] = ['buyer']
    with TestClient(app) as client:
        response = client.post('/supplier-quotes', json={
            'supplier_id': 's', 'sku_id': 'sku', 'quantity': 10000000,
            'unit_price': '9999999999999999.99', 'currency': 'CNY',
            'exchange_rate': '999999999999.999999', 'rate_date': '2025-01-01',
            'shipping': '0', 'duties': '0', 'tax': '0', 'certification': '0',
            'source': 'Synthetic maximum precision test; not a real quote',
        })
        assert response.status_code == 201
        identity = response.json()['id']
        for path in ('/supplier-quotes', '/supplier-quotes-page?limit=100'):
            result = client.get(path)
            assert result.status_code == 200
            rows = result.json()['items'] if 'page' in path else result.json()
            record = next(row for row in rows if row['id'] == identity)
            assert record['tco_rub'] == '99999999999999999800000000000000000.10'
            assert record['unit_tco'] == '9999999999999999980000000000.00'

AT = datetime(2025, 1, 1, tzinfo=timezone.utc)


def seed(engine):
    with Session(engine) as db:
        for identity, tenant, name in [('s', 'one', 'ЁЖ %_ завод'), ('foreign', 'two', 'PRIVATE SUPPLIER')]:
            db.add(Supplier(id=identity, tenant_id=tenant, name=name, country='RU', language='ru', lead_days=1, moq=1, pack_size=1))
        for identity, tenant, name in [('sku', 'one', 'Товар %_ ЁЖ'), ('foreign', 'two', 'PRIVATE PRODUCT')]:
            db.add(SKU(id=identity, tenant_id=tenant, code='CODE', name=name, category='food', stock=1, price=Decimal('1'), cost=Decimal('987654321.98')))
        for i in range(28):
            db.add(Quote(id=f'q{i:03}', tenant_id='one', supplier_id='s', sku_id='sku', quantity=3,
                unit_price=Decimal('1.01'), shipping=Decimal('0.02'), duties=Decimal('0.01'), tax=Decimal('0'),
                certification=Decimal('0'), currency='CNY', exchange_rate=Decimal('1.234567'), rate_date=date(2025, 1, 1), source='Manual quote', created_at=AT))
        for identity, tenant, supplier, sku in [('foreign', 'two', 's', 'sku'), ('broken-supplier', 'one', 'foreign', 'sku'),
            ('broken-sku', 'one', 's', 'foreign'), ('orphan', 'one', 'unknown', 'unknown')]:
            db.add(Quote(id=identity, tenant_id=tenant, supplier_id=supplier, sku_id=sku, quantity=1,
                unit_price=Decimal('1'), shipping=Decimal('0'), duties=Decimal('0'), tax=Decimal('0'), certification=Decimal('0'),
                currency='RUB', exchange_rate=Decimal('1'), rate_date=date(2025, 1, 1), source='Manual source', created_at=AT))
        db.commit()


def application(engine):
    app = FastAPI(); app.state.engine = engine; app.include_router(router); app.include_router(supply.router)
    user = {'id': 'subject', 'tenant_id': 'one', 'roles': ['product_manager'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    return app, user


@pytest.fixture
def quotes(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path/'quotes.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine); seed(engine)
    app, user = application(engine)
    with TestClient(app) as client: yield client, engine, user
    engine.dispose()


def test_all_pages_ties_and_filters_no_foreign(quotes):
    client, _, _ = quotes
    first = client.get('/supplier-quotes-page')
    assert first.status_code == 200 and first.headers['cache-control'] == 'no-store'
    page = first.json(); assert len(page['items']) == 25 and page['has_more']
    other = client.get('/supplier-quotes-page', params={'cursor': page['next_cursor']}).json()
    ids = [row['id'] for row in page['items']+other['items']]
    assert len(set(ids)) == 31 and ids == sorted(ids, reverse=True) and 'foreign' not in ids
    assert other['next_cursor'] is None
    result = client.get('/supplier-quotes-page?supplier_id=s&sku_id=sku&limit=100').json()['items']
    assert len(result) == 28
    assert client.get('/supplier-quotes-page?sku_id=missing').json()['items'] == []


def test_legacy_tco_exact_decimals_and_original_suppliers_money_permission(quotes):
    client, _, user = quotes
    rows = client.get('/supplier-quotes-page?supplier_id=s&sku_id=sku&limit=1').json()['items']
    row = rows[0]
    assert row['unit_price'] == '1.01' and row['exchange_rate'] == '1.234567'
    assert row['tco_rub'] == '3.77' and row['unit_tco'] == '1.26'
    legacy = next(item for item in client.get('/supplier-quotes').json() if item['id'] == row['id'])
    assert all(row[key] == value for key, value in legacy.items())
    assert row['parent_links_complete'] and row['sku_name'] == 'Товар %_ ЁЖ' and row['supplier_name'] == 'ЁЖ %_ завод'
    user['roles'] = ['logistician']
    assert client.get('/supplier-quotes-page').status_code == 403
    user['roles'] = ['viewer']
    assert client.get('/supplier-quotes-page').status_code == 403


def test_foreign_and_missing_parent_labels_unknown_and_never_private(quotes):
    client, _, _ = quotes
    data = client.get('/supplier-quotes-page?limit=100')
    assert 'PRIVATE' not in data.text and '987654321.98' not in data.text
    rows = {row['id']: row for row in data.json()['items']}
    assert rows['broken-supplier']['supplier_name'] is None and rows['broken-supplier']['sku_name'] is not None
    assert rows['broken-sku']['sku_name'] is rows['broken-sku']['sku_code'] is None
    assert rows['orphan']['supplier_name'] is rows['orphan']['sku_name'] is None
    assert all(not rows[key]['parent_links_complete'] for key in ('broken-supplier', 'broken-sku', 'orphan'))


def test_literal_unicode_search_and_cursor_scope(quotes):
    client, _, user = quotes
    result = client.get('/supplier-quotes-page', params={'q': 'ёж %_ завод', 'limit': 100})
    assert result.status_code == 200 and len(result.json()['items']) == 29
    assert len(client.get('/supplier-quotes-page?q=code&supplier_id=s&limit=100').json()['items']) == 28
    cursor = client.get('/supplier-quotes-page?limit=1').json()['next_cursor']
    assert client.get('/supplier-quotes-page', params={'cursor': cursor, 'supplier_id': 's'}).status_code == 422
    user['id'] = 'different'
    assert client.get('/supplier-quotes-page', params={'cursor': cursor}).status_code == 422


def test_sql_scalar_labels_bounded_no_directory_rollup_or_full_catalog(quotes):
    client, engine, _ = quotes
    sqls = []
    def capture(_conn, _cursor, sql, *_): sqls.append(sql)
    event.listen(engine, 'before_cursor_execute', capture)
    try: response = client.get('/supplier-quotes-page?q=ёж&limit=2')
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert response.status_code == 200
    selections = [sql for sql in sqls if sql.lstrip().startswith('SELECT')]
    assert len(selections) == 2
    assert all('skus.cost' not in sql and 'suppliers.country' not in sql and 'receipts' not in sql and 'purchase_orders' not in sql for sql in selections)
    assert 'supplier_quotes.id IN' in selections[1]


@pytest.mark.parametrize('query', ['limit=101', 'cursor=bad', 'q=%20', 'supplier_id=', 'sku_id='])
def test_invalid_inputs(quotes, query):
    client, _, _ = quotes
    assert client.get('/supplier-quotes-page?'+query).status_code == 422


def test_postgres_quote_labels_privacy_decimal_and_unicode(postgres):
    seed(postgres)
    app, _ = application(postgres)
    with TestClient(app) as client:
        result = client.get('/supplier-quotes-page', params={'q': 'ёж %_ завод', 'supplier_id': 's', 'sku_id': 'sku', 'limit': 1})
        assert result.status_code == 200
        row = result.json()['items'][0]
        assert row['tco_rub'] == '3.77' and row['exchange_rate'] == '1.234567' and row['parent_links_complete']
        assert 'PRIVATE' not in result.text and '987654321.98' not in result.text
