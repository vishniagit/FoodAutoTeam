"""F1 migration roundtrip and evidence-preserving downgrade guards."""
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from apps.api.main import app  # noqa: F401
from apps.api.models import Base
from tests.historical_operating_schema import not_platform_object

HEAD = 'f1c1526a1120'
PARENT = 'f3c4d5e6a7b8'


def at_f1_object(obj, name, kind, reflected, compare_to):
    """F1 pins its historical head; F1b checks the current metadata separately."""
    table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
    return table != 'fulfillment_decisions' and not (kind == 'column' and table == 'skus' and name == 'is_component') and not_platform_object(obj, name, kind, reflected, compare_to)


@pytest.fixture(params=['sqlite', 'postgresql'])
def migrated(request, tmp_path):
    admin = schema = None
    if request.param == 'postgresql':
        url = os.getenv('TEST_DATABASE_URL')
        if not url:
            pytest.skip('TEST_DATABASE_URL not configured')
        schema = 'f1_migration_' + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine('sqlite:///' + str(tmp_path/'f1.db'))
    config = Config('alembic.ini')
    try:
        with engine.begin() as conn:
            config.attributes['connection'] = conn
            command.upgrade(config, PARENT)
            conn.execute(text("INSERT INTO product_links (id,tenant_id,created_at,updated_at,sku_id,system,account,external_id,status) VALUES ('legacy','f1',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'sku','onec','1c','article','confirmed')"))
            command.upgrade(config, HEAD)
        yield engine, config
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('f1_migration_')
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def test_roundtrip_and_metadata_match(migrated):
    engine, config = migrated
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT unit_factor FROM product_links WHERE id='legacy'")) == 1
        assert compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True, 'include_object': at_f1_object}), Base.metadata) == []
        config.attributes['connection'] = conn
        command.downgrade(config, PARENT)
        assert 'unit_factor' not in {c['name'] for c in inspect(conn).get_columns('product_links')}
        command.upgrade(config, HEAD)
        assert conn.scalar(text("SELECT sku_id FROM product_links WHERE id='legacy'")) == 'sku'
        assert compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True, 'include_object': at_f1_object}), Base.metadata) == []


def test_downgrade_preserves_nondefault_factor(migrated):
    engine, config = migrated
    with engine.begin() as conn:
        conn.execute(text("UPDATE product_links SET unit_factor=0.5 WHERE id='legacy'"))
    with pytest.raises(RuntimeError, match='confirmed 1C factors'):
        with engine.begin() as conn:
            config.attributes['connection'] = conn
            command.downgrade(config, PARENT)
    with engine.connect() as conn:
        assert conn.scalar(text('SELECT version_num FROM alembic_version')) == HEAD
