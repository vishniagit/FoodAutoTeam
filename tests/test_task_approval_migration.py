"""T1 schema roundtrip and Alembic drift check on a disposable SQLite database."""
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
import pytest


def test_t1_roundtrip_and_single_head(tmp_path):
    config = Config('alembic.ini')
    scripts = ScriptDirectory.from_config(config)
    assert 't1a2b3c4d5e6' in {r.revision for r in scripts.iterate_revisions(scripts.get_heads()[0], 'base')}
    engine = create_engine('sqlite:///' + str(tmp_path/'roundtrip.db'))
    try:
        with engine.connect() as connection:
            config.attributes['connection'] = connection
            command.upgrade(config, 'w5b0merge0002'); connection.commit()
            connection.execute(text("INSERT INTO tasks(id,tenant_id,title,role,source,status,priority,version,created_at,updated_at) VALUES('t1','t1','Без срока','head','manual','open','normal',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)")); connection.commit()
            command.upgrade(config, 'head'); connection.commit()
            assert connection.scalar(text("SELECT approval_state FROM tasks WHERE id='t1'")) == 'none'
            command.check(config); connection.commit()
            command.downgrade(config, 'w5b0merge0002'); connection.commit()
            assert connection.scalar(text("SELECT title FROM tasks WHERE id='t1'")) == 'Без срока'
            command.upgrade(config, 'head'); connection.commit()
            command.check(config); connection.commit()
    finally:
        engine.dispose()
