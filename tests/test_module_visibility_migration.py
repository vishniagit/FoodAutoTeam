from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
import pytest
from sqlalchemy.orm import Session
from apps.api.module_visibility_models import ModuleVisibility


def test_module_settings_upgrade_roundtrip_and_saved_data_guard(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'm8be264917cd')
        assert 'module_visibility' not in inspect(connection).get_table_names()
        command.upgrade(config, 'head')
        assert 'module_visibility' in inspect(connection).get_table_names()
        command.downgrade(config, 'm8be264917cd')
        assert 'module_visibility' not in inspect(connection).get_table_names()
        command.upgrade(config, 'head')
    with Session(engine) as db:
        db.add(ModuleVisibility(tenant_id='one', hidden_modules=['workspace:finance']))
        db.commit()
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        with pytest.raises(RuntimeError, match='Saved module settings'):
            command.downgrade(config, 'm8be264917cd')
    engine.dispose()
