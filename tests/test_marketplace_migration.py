"""Additive migration, rollback guards and source evidence integrity."""
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text, inspect
from apps.api.database import ROOT, migrate
from apps.api.models import Base


def config(engine,connection):
    value=Config(str(ROOT/'alembic.ini'));value.attributes['connection']=connection
    return value


def test_operating_migrations_roundtrip_preserves_existing_catalog(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    with engine.begin() as connection:
        cfg=config(engine,connection);command.upgrade(cfg,'c961369bfcf1')
        connection.execute(text("INSERT INTO skus (id,tenant_id,created_at,updated_at,code,name,category,stock,price,cost,channels,brand,status,version) VALUES ('fixture','tenant',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'fixture','Synthetic product','Synthetic',1,1,1,'[]','','draft',1)"))
        command.upgrade(cfg,'head')
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata)==[]
        assert connection.scalar(text("SELECT name FROM skus WHERE id='fixture'"))=='Synthetic product'
        assert 'marketplace_facts' in inspect(connection).get_table_names()
        command.downgrade(cfg,'c961369bfcf1');command.upgrade(cfg,'head')
        assert connection.scalar(text('SELECT COUNT(*) FROM skus'))==1
    engine.dispose()


def test_saved_source_pages_cannot_be_removed_and_downgrade_is_blocked(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'protected.db'));migrate(engine)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO marketplace_sync_pages (id,tenant_id,created_at,updated_at,job_id,number,request_cursor,next_cursor,payload,payload_hash) VALUES (:id,'tenant',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'job',1,'{}','{}','[]',:hash)"),{'id':str(uuid4()),'hash':'0'*64})
    with engine.begin() as connection:
        with pytest.raises(Exception):connection.execute(text('DELETE FROM marketplace_sync_pages'))
    with pytest.raises(RuntimeError):
        with engine.begin() as connection:
            command.downgrade(config(engine,connection),'c961369bfcf1')
    # A failed downgrade must not silently remove the operating tables.
    assert 'marketplace_sync_pages' in inspect(engine).get_table_names()
    with engine.begin() as connection:
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==ScriptDirectory.from_config(config(engine,connection)).get_current_head()
        with pytest.raises(Exception):connection.execute(text('DELETE FROM marketplace_sync_pages'))
    engine.dispose()
