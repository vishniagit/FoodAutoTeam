"""Current head matches runtime metadata and preserves pre-existing order facts."""
import json
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from apps.api.main import app  # noqa: F401 -- register the full runtime metadata
from apps.api.models import Base
from tests.historical_operating_schema import not_platform_object

HEAD='y1c5e7a9b3d4'
PARENT='x0b4d6f8a2c3'


@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Native TEST_DATABASE_URL not configured')
        schema='purchasing_basis_'+uuid4().hex
        admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'purchasing.db'))
    settings=Config('alembic.ini')
    try:
        with engine.begin() as connection:
            settings.attributes['connection']=connection
            command.upgrade(settings,PARENT)
            connection.execute(text("INSERT INTO purchase_orders(id,tenant_id,created_at,updated_at,supplier_id,sku_id,quantity,unit_cost,expected_on,status,version,approved_by,note) VALUES ('legacy-order','tenant',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'supplier','sku',108,12.34,'2026-11-11','received',7,'historical-owner','Historical terms not restated')"))
            command.upgrade(settings,HEAD)
        yield engine,settings
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('purchasing_basis_') and len(schema)==len('purchasing_basis_')+32
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def preserved(connection):
    row=connection.execute(text("SELECT quantity,status,version,approved_by,note FROM purchase_orders WHERE id='legacy-order'")).one()
    assert tuple(row)==(108,'received',7,'historical-owner','Historical terms not restated')


def test_current_head_has_zero_metadata_drift_and_empty_roundtrip_preserves_order(migrated):
    engine,settings=migrated
    with engine.begin() as connection:
        preserved(connection)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':not_platform_object}),Base.metadata)==[]
        basis=connection.scalar(text("SELECT conditions_basis FROM purchase_orders WHERE id='legacy-order'"))
        assert (json.loads(basis) if isinstance(basis,str) else basis)=={}
        settings.attributes['connection']=connection
        command.downgrade(settings,PARENT)
        assert 'conditions_basis' not in {c['name'] for c in inspect(connection).get_columns('purchase_orders')}
        preserved(connection)
        command.upgrade(settings,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':not_platform_object}),Base.metadata)==[]
        preserved(connection)


def test_populated_basis_refuses_downgrade_before_altering_any_order(migrated):
    engine,settings=migrated
    with engine.begin() as connection:
        connection.execute(text("UPDATE purchase_orders SET conditions_basis=:basis WHERE id='legacy-order'"),{'basis':json.dumps({'fingerprint':'a'*64,'state':'ready'})})
    with pytest.raises(RuntimeError,match='Purchasing condition evidence must be preserved'):
        with engine.begin() as connection:
            settings.attributes['connection']=connection
            command.downgrade(settings,PARENT)
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert 'conditions_basis' in {c['name'] for c in inspect(connection).get_columns('purchase_orders')}
        preserved(connection)
