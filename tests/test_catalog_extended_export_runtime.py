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
