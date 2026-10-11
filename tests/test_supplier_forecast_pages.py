from datetime import datetime, timezone
from decimal import Decimal
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.orm import Session

from apps.api.domains import supplier_options, forecast_history, forecast_decisions
from apps.api.forecast_models import ForecastDecision
from apps.api.models import Base, SKU
from apps.api.security import actor
from apps.api.services.forecast_history import present_page
from apps.api.workspace_models import Supplier
from test_postgres import postgres  # noqa: F401

AT = datetime(2025, 1, 1, tzinfo=timezone.utc)


def seed(engine):
    with Session(engine) as db:
        db.add(SKU(id='sku', tenant_id='one', code='SKU', name='Product', category='food', stock=1, price=Decimal('1'), cost=Decimal('999.99')))
        for i in range(28):
            db.add(Supplier(id=f's{i:03}', tenant_id='one', name=f'Поставщик {i:03}' if i != 0 else 'ТЕСТ %_ ЁЖ', country='RU',
                language='ru', status='blocked' if i == 1 else 'found', lead_days=7, moq=3, pack_size=2, version=2, created_at=AT))
        db.add(Supplier(id='foreign', tenant_id='two', name='FOREIGN PRIVATE', country='RU', language='ru', lead_days=1, moq=1, pack_size=1))
        for i in range(28):
            result = {'as_of': '2025-01-01', 'forecast': {'daily': '1234567890.000001', 'reliable': True, 'observed_days': 56},
                'recommendation': {'quantity': 12, 'blocked': False, 'reason': 'MOQ/pack'},
                'seasonal_source': {'raw': [['PRIVATE-ACCOUNT-LABEL', 'x' * 50000]]}, 'history': [{'private': 'HISTORY PRIVATE'}]}
            db.add(ForecastDecision(id=f'f{i:03}', tenant_id='one', sku_id='sku', supplier_id='s000', title=f'Прогноз {i:03}' if i != 0 else 'ЁЖ %_ сценарий',
                algorithm_version='seasonal-calendar56-v1', input_snapshot={'sku': {'id': 'sku', 'code': 'SKU', 'name': 'Saved SKU', 'cost': '999.99'},
                    'supplier': {'id': 's000', 'name': 'Saved supplier'}}, result_snapshot=result,
                status='approved' if i == 1 else 'draft', selected_quantity=12 if i == 1 else None, version=3, created_at=AT))
        db.add(ForecastDecision(id='foreign', tenant_id='two', sku_id='foreign', title='FOREIGN PRIVATE', input_snapshot={'sku': {'cost': 'SECRET'}}, result_snapshot={}))
        db.commit()


def application(engine):
    app = FastAPI(); app.state.engine = engine
    app.include_router(supplier_options.router); app.include_router(forecast_history.router); app.include_router(forecast_decisions.router)
    user = {'id': 'subject', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    return app, user


@pytest.fixture
def pages(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'pages.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    seed(engine)
    app, user = application(engine)
    with TestClient(app) as client: yield client, engine, user
    engine.dispose()


@pytest.mark.parametrize('path', ['/supplier-options', '/forecast-decisions-page'])
def test_pages_default_bound_order_ties_and_no_duplicates_or_foreign(pages, path):
    client, _, _ = pages
    first = client.get(path)
    assert first.status_code == 200 and first.headers['cache-control'] == 'no-store'
    page = first.json()
    assert len(page['items']) == 25 and page['has_more']
    assert page['consistency'] == 'created_at_upper_bound_current_rows_not_snapshot'
    second = client.get(path, params={'cursor': page['next_cursor']}).json()
    assert len(second['items']) == 3 and second['next_cursor'] is None
    ids = [row['id'] for row in page['items'] + second['items']]
    assert len(set(ids)) == 28 and ids == sorted(ids, reverse=True) and 'foreign' not in ids


def test_supplier_minimal_exact_outside_page_no_orders_or_receipts_query(pages):
    client, engine, _ = pages
    statements = []
    def capture(_conn, _cursor, sql, *_): statements.append(sql)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        first = client.get('/supplier-options?limit=1').json()
        result = client.get('/supplier-options/s000')
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert first['items'][0]['id'] != 's000'
    assert result.json() == {'id': 's000', 'name': 'ТЕСТ %_ ЁЖ', 'status': 'found', 'version': 2, 'lead_days': 7, 'moq': 3, 'pack_size': 2}
    assert result.headers['cache-control'] == 'no-store'
    assert client.get('/supplier-options/foreign').status_code == 404
    assert client.get('/supplier-options/missing').status_code == 404
    assert all('purchase_orders' not in sql and 'receipts' not in sql and 'supplier_quotes' not in sql for sql in statements)
    assert all('suppliers.country' not in sql and 'suppliers.language' not in sql for sql in statements)


@pytest.mark.parametrize('path,term,expected', [('/supplier-options', 'тест %_', 's000'),
                                             ('/supplier-options', 'ёж', 's000'),
                                             ('/forecast-decisions-page', 'ёж %_', 'f000')])
def test_search_literal_cyrillic_and_wildcards(pages, path, term, expected):
    client, _, _ = pages
    result = client.get(path, params={'q': term})
    assert result.status_code == 200 and [row['id'] for row in result.json()['items']] == [expected]
    assert client.get(path, params={'q': ' '}).status_code == 422


@pytest.mark.parametrize('path,filter_name,value', [('/supplier-options', 'status', 'blocked'),
                                                 ('/forecast-decisions-page', 'status', 'approved')])
def test_cursor_filters_actor_and_current_permissions_bound(pages, path, filter_name, value):
    client, _, user = pages
    cursor = client.get(path+'?limit=1').json()['next_cursor']
    assert client.get(path, params={'cursor': cursor, filter_name: value}).status_code == 422
    filtered = client.get(path, params={filter_name: value}).json()['items']
    assert len(filtered) == 1 and filtered[0]['status'] == value
    user['id'] = 'different-subject'
    assert client.get(path, params={'cursor': cursor}).status_code == 422
    user['roles'] = ['logistician']
    assert client.get(path, params={'cursor': cursor}).status_code == 422


def test_supplier_operational_or_directory_permission_and_forecast_acl(pages):
    client, _, user = pages
    user['roles'] = ['logistician']  # Procurement access, not full supplier directory.
    assert client.get('/supplier-options').status_code == 200
    assert client.get('/supplier-options/s000').status_code == 200
    assert client.get('/forecast-decisions-page').status_code == 200
    user['roles'] = ['product_manager']  # Supplier access, not procurement history.
    assert client.get('/supplier-options/s000').status_code == 200
    assert client.get('/forecast-decisions-page').status_code == 403
    assert client.get('/forecast-decisions/f000').status_code == 403
    user['roles'] = ['viewer']
    assert client.get('/supplier-options').status_code == client.get('/supplier-options/s000').status_code == 403


def test_metadata_never_selects_or_returns_raw_saved_source_and_detail_is_exact(pages):
    client, engine, user = pages
    statements = []
    def capture(_conn, _cursor, sql, *_): statements.append(sql)
    event.listen(engine, 'before_cursor_execute', capture)
    try: result = client.get('/forecast-decisions-page?limit=2')
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert result.status_code == 200 and len(result.content) < 4000
    row = result.json()['items'][0]
    assert row['forecast_daily'] == '1234567890.000001' and row['reliable'] is True
    assert row['observed_days'] == 56 and row['recommendation_quantity'] == 12
    assert row['sku_name'] == 'Saved SKU' and row['supplier_name'] == 'Saved supplier'
    assert 'saved_forecast' in row['source_basis']
    for private in ('PRIVATE-ACCOUNT-LABEL', 'HISTORY PRIVATE', '999.99', 'input_snapshot', 'result_snapshot', 'history'):
        assert private not in result.text
    selections = [sql for sql in statements if sql.lstrip().startswith('SELECT') and 'FROM forecast_decisions' in sql]
    assert len(selections) == 2
    assert 'forecast_decisions.result_snapshot,' not in selections[0] and 'forecast_decisions.input_snapshot,' not in selections[0]
    assert 'JSON_EXTRACT' in selections[1]
    user['roles'] = ['logistician']
    detail = client.get('/forecast-decisions/f000')
    assert detail.status_code == 200 and detail.headers['cache-control'] == 'no-store'
    assert 'cost' not in detail.json()['input_snapshot']['sku']
    assert 'PRIVATE-ACCOUNT-LABEL' in detail.text  # Explicit full source detail, never list metadata.
    assert detail.json()['version'] == 3
    user['roles'] = ['buyer']
    assert client.get('/forecast-decisions/f000').json()['input_snapshot']['sku']['cost'] == '999.99'
    assert client.get('/forecast-decisions/foreign').status_code == 404
    assert client.get('/forecast-decisions/missing').status_code == 404


def test_forecast_metadata_missing_source_fields_are_unknown_not_fake_zero(pages):
    client, engine, _ = pages
    with Session(engine) as db:
        db.add(ForecastDecision(id='old', tenant_id='one', sku_id='sku', title='Partial legacy record', input_snapshot={'sku': {}}, result_snapshot={}, created_at=AT))
        db.commit()
    row = client.get('/forecast-decisions-page', params={'q': 'Partial legacy'}).json()['items'][0]
    assert row['forecast_daily'] is row['recommendation_quantity'] is row['reliable'] is row['as_of'] is None
    assert client.get('/forecast-decisions-page?sku_id=unknown').json()['items'] == []


def test_metadata_bookmark_handles_row_deleted_before_headline_projection(pages):
    _, engine, user = pages
    with Session(engine) as db:
        record = db.scalar(select(ForecastDecision).where(ForecastDecision.id == 'f000'))
        db.execute(delete(ForecastDecision).where(ForecastDecision.id == 'f000').execution_options(synchronize_session=False))
        # Pages explicitly promise current rows, not an immutable database snapshot.
        assert present_page(db, user, [record]) == []


@pytest.mark.parametrize('path', ['/supplier-options', '/forecast-decisions-page'])
def test_bounds_no_implicit_truncation_or_invalid_cursor(pages, path):
    client, _, _ = pages
    assert client.get(path+'?limit=101').status_code == 422
    assert client.get(path+'?cursor=garbage').status_code == 422
    assert client.get(path+'?status=unknown').status_code == 422


def test_postgres_supplier_search_and_forecast_json_scalar_privacy(postgres):
    seed(postgres)
    app, user = application(postgres)
    user['roles'] = ['logistician']
    with TestClient(app) as client:
        response = client.get('/supplier-options', params={'q': 'тест %_ ёж'})
        assert response.status_code == 200 and [row['id'] for row in response.json()['items']] == ['s000']
        page = client.get('/forecast-decisions-page?limit=1')
        assert page.status_code == 200
        row = page.json()['items'][0]
        assert row['forecast_daily'] == '1234567890.000001' and row['reliable'] is True
        assert row['observed_days'] == 56 and row['recommendation_blocked'] is False
        assert '999.99' not in page.text and 'PRIVATE-ACCOUNT-LABEL' not in page.text
        detail = client.get('/forecast-decisions/'+row['id'])
        assert detail.status_code == 200 and 'cost' not in detail.json()['input_snapshot']['sku']
