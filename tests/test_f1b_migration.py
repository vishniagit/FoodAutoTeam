"""New migration, real upgrade/downgrade and preservation of historical data."""
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from apps.api.main import app  # noqa: F401
from apps.api.models import Base
from tests.historical_operating_schema import not_platform_object


def test_roundtrip_metadata_and_guard(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'f1b.db'))
    config = Config('alembic.ini')
    try:
        with engine.begin() as db:
            config.attributes['connection'] = db
            command.upgrade(config, 'f1c1526a1120')
            db.execute(text("INSERT INTO skus (id,tenant_id,created_at,updated_at,code,name,category,stock,price,cost,channels) VALUES ('old','f1b',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'OLD','Существующий товар','Еда',7,10,5,'[]')"))
            command.upgrade(config, 'head')
            assert db.scalar(text("SELECT is_component FROM skus WHERE id='old'")) == 0
            assert compare_metadata(MigrationContext.configure(db, opts={'compare_type': True, 'include_object': not_platform_object}), Base.metadata) == []
            command.downgrade(config, 'f1c1526a1120')
            assert 'is_component' not in {c['name'] for c in inspect(db).get_columns('skus')}
            command.upgrade(config, 'head')
            assert db.scalar(text("SELECT stock FROM skus WHERE id='old'")) == 7
            db.execute(text("UPDATE skus SET is_component=true WHERE id='old'"))
        with pytest.raises(RuntimeError, match='Cannot discard fulfillment'):
            with engine.begin() as db:
                config.attributes['connection'] = db
                command.downgrade(config, 'f1c1526a1120')
    finally:
        engine.dispose()
