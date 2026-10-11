from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from apps.api.domains.catalog_extended_export import router
from apps.api.food_models import FoodSpecification
from apps.api.models import Base, SKU
from apps.api.security import actor
from apps.api.workspace_models import BundleComponent, ProductLink
from test_postgres import postgres  # noqa: F401


@pytest.fixture
def source(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'source.db'), connect_args={'check_same_thread': False})
    with engine.connect() as conn:
        conn.exec_driver_sql('PRAGMA journal_mode=WAL')
    Base.metadata.create_all(engine, tables=[SKU.__table__, ProductLink.__table__, BundleComponent.__table__, FoodSpecification.__table__])
    with Session(engine) as db:
        for identity, tenant in [('a', 'one'), ('b', 'one'), ('foreign', 'two')]:
            db.add(SKU(id=identity, tenant_id=tenant, code=identity, name='=SUM(1,2)', category='Еда',
                       brand='Бренд', stock=0, price=Decimal('123.45'), cost=Decimal('67.89'), version=2))
        db.add(ProductLink(id='link', tenant_id='one', sku_id='a', system='wb', account='ручной кабинет',
                           external_id='0001', status='confirmed', confirmed_by='PRIVATE-ACTOR'))
        db.add(BundleComponent(id='bom', tenant_id='one', bundle_id='a', component_id='b', quantity=3))
        db.add(FoodSpecification(id='food', tenant_id='one', sku_id='a', version=4, ingredients='состав & <текст>',
                                allergens=['молоко'], energy_kcal=Decimal('0.01'), facts_confirmed=False,
                                source_note='Ручные сведения'))
        db.commit()
    app = FastAPI()
    app.state.engine = engine
    app.include_router(router)
    user = {'id': 'person', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client:
        yield client, engine, user
    engine.dispose()


def body(**extras):
    return {'items': [{'sku_id': 'a', 'version': 2}], **extras}


def preview(client, **extras):
    result = client.post('/catalog-export/extended/preview', json=body(**extras))
    assert result.status_code == 200, result.text
    return result.json()


def test_full_literal_file_minimal_preview_no_mutations(source):
    client, engine, _ = source
    value = preview(client)
    assert value['counts'] == {'products': 1, 'links': 1, 'direct_components': 1, 'food': 1, 'total': 4}
    assert value['component_versions'] == [{'sku_id': 'b', 'version': 2}]
    assert value['food_versions'] == [{'sku_id': 'a', 'version': 4}]
    assert 'products' not in value and 'cost' not in value
    result = client.post('/catalog-export/extended/xlsx', json=body(preview_hash=value['preview_hash']))
    assert result.status_code == 200, result.text
    assert result.headers['cache-control'] == 'no-store'
    assert result.headers['x-content-type-options'] == 'nosniff'
    with ZipFile(BytesIO(result.content)) as archive:
        text = '\n'.join(archive.read(name).decode() for name in archive.namelist())
        assert '=SUM(1,2)' in text and '<f>' not in text
        assert 'состав &amp; &lt;текст&gt;' in text
        assert '67.89' not in text and 'PRIVATE-ACTOR' not in text
        assert '0.01' in text and len([name for name in archive.namelist() if name.startswith('xl/worksheets/')]) == 5
    with Session(engine) as db:
        assert db.get(SKU, 'a').version == 2
        assert db.get(FoodSpecification, 'food').version == 4


def test_include_cost_requires_finance_not_catalog_write_and_rechecked_at_download(source):
    client, _, user = source
    user['roles'] = ['product_manager']
    assert client.post('/catalog-export/extended/preview', json=body(include_cost=True)).status_code == 403
    value = preview(client)
    user['roles'] = ['head']
    finance = preview(client, include_cost=True)
    assert finance['source_hash'] != value['source_hash']
    user['roles'] = ['viewer']
    assert client.post('/catalog-export/extended/xlsx', json=body(include_cost=True, preview_hash=finance['preview_hash'])).status_code == 403


def test_nonfinance_sql_projection_and_hash_exclude_hidden_cost(source):
    client, engine, user = source
    user['roles'] = ['viewer']
    sql = []
    def capture(_conn, _cursor, statement, *_):
        if statement.lstrip().lower().startswith('select'):
            sql.append(statement.lower())
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        first = preview(client)
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    assert not any('skus.cost' in statement or 'confirmed_by' in statement for statement in sql)
    with Session(engine) as db:
        db.get(SKU, 'a').cost = Decimal('999.99')  # isolate permitted projections, hold version constant
        db.commit()
    assert preview(client)['source_hash'] == first['source_hash']


@pytest.mark.parametrize('change', ['link', 'component', 'food', 'sku', 'child'])
def test_download_rejects_all_exported_source_changes(source, change):
    client, engine, _ = source
    value = preview(client)
    with Session(engine) as db:
        if change == 'link': db.get(ProductLink, 'link').external_id = 'new'
        elif change == 'component': db.get(BundleComponent, 'bom').quantity = 4
        elif change == 'food': db.get(FoodSpecification, 'food').ingredients = 'changed'
        elif change == 'sku': db.get(SKU, 'a').version = 3
        elif change == 'child': db.get(SKU, 'b').name = 'changed'
        db.commit()
    assert client.post('/catalog-export/extended/xlsx', json=body(preview_hash=value['preview_hash'])).status_code == 409


def test_tenant_parent_and_broken_component_fail_closed(source):
    client, engine, _ = source
    request = {'items': [{'sku_id': 'foreign', 'version': 2}]}
    assert client.post('/catalog-export/extended/preview', json=request).status_code == 404
    with Session(engine) as db:
        db.get(BundleComponent, 'bom').component_id = 'foreign'
        db.commit()
    result = client.post('/catalog-export/extended/preview', json=body())
    assert result.status_code == 409 and 'foreign' not in result.text


def test_foreign_children_not_leaked_or_hashed(source):
    client, engine, _ = source
    first = preview(client)
    with Session(engine) as db:
        db.add(ProductLink(tenant_id='two', sku_id='a', system='ozon', account='PRIVATE', external_id='PRIVATE'))
        db.add(FoodSpecification(tenant_id='two', sku_id='a', ingredients='PRIVATE'))
        db.commit()
    assert preview(client)['source_hash'] == first['source_hash']


def test_sqlite_explicit_read_transaction_holds_coherent_snapshot(source):
    client, engine, _ = source
    first = preview(client)
    fired = []
    def writer(_conn, _cursor, statement, *_):
        if 'FROM product_links' in statement and not fired:
            fired.append(True)
            with Session(engine) as independent:
                independent.get(ProductLink, 'link').external_id = 'updated-between-reads'
                independent.get(FoodSpecification, 'food').version = 5
                independent.commit()
    event.listen(engine, 'before_cursor_execute', writer)
    try:
        coherent = preview(client)
    finally:
        event.remove(engine, 'before_cursor_execute', writer)
    assert fired and coherent['source_hash'] == first['source_hash']
    assert coherent['food_versions'] == [{'sku_id': 'a', 'version': 4}]
    assert preview(client)['source_hash'] != first['source_hash']
    assert client.post('/catalog-export/extended/xlsx', json=body(preview_hash=coherent['preview_hash'])).status_code == 409


def test_global_count_cap_rejects_without_partial_file(source, monkeypatch):
    from apps.api.services import catalog_export_runtime
    client, _, _ = source
    monkeypatch.setattr(catalog_export_runtime, 'MAX_ROWS', 3)
    result = client.post('/catalog-export/extended/preview', json=body())
    assert result.status_code == 422 and 'counts' not in result.json()


def test_source_bytes_bounded_before_pure_writer(source, monkeypatch):
    from apps.api.services import catalog_export_runtime
    client, _, _ = source
    monkeypatch.setattr(catalog_export_runtime, 'MAX_BYTES', 17000)
    monkeypatch.setattr(catalog_export_runtime, 'workbook', lambda *_args, **_kwargs: pytest.fail('Must stop before workbook'))
    assert client.post('/catalog-export/extended/preview', json=body()).status_code == 422


@pytest.mark.parametrize('extra', [{'include_cost': 1}, {'items': [{'sku_id': 'a', 'version': True}]},
                                  {'items': [{'sku_id': 'a', 'version': 2}, {'sku_id': 'a', 'version': 2}]},
                                  {'unexpected': 'value'}])
def test_strict_request_validation(source, extra):
    client, _, _ = source
    assert client.post('/catalog-export/extended/preview', json=body(**extra)).status_code == 422


def test_asof_changes_do_not_invalidate_source_hash(source, monkeypatch):
    from datetime import datetime, timezone
    from apps.api.services import catalog_export_runtime
    client, _, _ = source
    first = preview(client)
    monkeypatch.setattr(catalog_export_runtime, 'now', lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))
    second = preview(client)
    assert first['as_of'] != second['as_of'] and first['preview_hash'] == second['preview_hash']
    assert client.post('/catalog-export/extended/xlsx', json=body(preview_hash=first['preview_hash'])).status_code == 200


def test_postgres_repeatable_read_frozen_across_independent_committed_writer(postgres):
    from apps.api.domains.catalog_extended_export import ExportInput
    from apps.api.services.catalog_export_runtime import read_sources
    user = {'id': 'pg-export', 'tenant_id': 'pg-export', 'roles': ['head']}
    with Session(postgres) as db:
        db.add(SKU(id='pg-export', tenant_id='pg-export', code='PG', name='Product', category='food',
                   stock=0, price=Decimal('1'), cost=Decimal('2'), version=1))
        db.add(ProductLink(id='pg-export-link', tenant_id='pg-export', sku_id='pg-export',
                           system='wb', account='manual', external_id='original'))
        db.add(FoodSpecification(id='pg-export-food', tenant_id='pg-export', sku_id='pg-export', version=1))
        db.commit()
    request = ExportInput(items=[{'sku_id': 'pg-export', 'version': 1}])
    first, _ = read_sources(postgres, user, request)
    fired = []
    def writer(_conn, _cursor, statement, *_):
        if 'FROM product_links' in statement and not fired:
            fired.append(True)
            with Session(postgres) as independent:
                independent.get(ProductLink, 'pg-export-link').external_id = 'new'
                independent.get(FoodSpecification, 'pg-export-food').version = 2
                independent.commit()
    event.listen(postgres, 'before_cursor_execute', writer)
    try:
        coherent, _ = read_sources(postgres, user, request)
    finally:
        event.remove(postgres, 'before_cursor_execute', writer)
    assert fired and coherent['source_hash'] == first['source_hash']
    assert coherent['food_versions'] == [{'sku_id': 'pg-export', 'version': 1}]
    assert read_sources(postgres, user, request)[0]['source_hash'] != first['source_hash']
