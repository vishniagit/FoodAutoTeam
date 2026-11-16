from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from apps.api.main import app
from apps.api.database import migrate
from apps.api.models import Base


def test_unit_migration_roundtrip_and_metadata(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'unit-schema.db'))
    migrate(engine)
    config = Config('alembic.ini')
    with engine.begin() as connection:
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
        config.attributes['connection'] = connection; command.downgrade(config, 'f5a6b7c8d9e0')
    migrate(engine)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
    engine.dispose()
