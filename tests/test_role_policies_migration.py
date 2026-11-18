from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
import pytest
from apps.api.models import Base
from apps.api import role_policy_models


def test_e13_migration_roundtrip_and_current_metadata(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path/'e13.db'))
    cfg = Config('alembic.ini')
    with engine.begin() as conn:
        cfg.attributes['connection'] = conn
        command.upgrade(cfg, 't10a1b2c3d4e')
        command.upgrade(cfg, 'head')
        assert 'role_policies' in inspect(conn).get_table_names()
        differences = compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True}), Base.metadata)
        assert differences == []
        command.check(cfg)
        command.downgrade(cfg, 't10a1b2c3d4e')
        assert 'role_policies' not in inspect(conn).get_table_names()
        command.upgrade(cfg, 'head')
        conn.execute(text("INSERT INTO role_policies(tenant_id,code,label,base_role,grants,denies,archived,version,updated_by,updated_at) VALUES('fixture','custom_role','Роль','head','[]','[]',false,1,'fixture','2026-11-18')"))
        with pytest.raises(RuntimeError, match='Export role policies'):
            command.downgrade(cfg, 't10a1b2c3d4e')
        assert conn.scalar(text('SELECT COUNT(*) FROM role_policies')) == 1
    engine.dispose()
