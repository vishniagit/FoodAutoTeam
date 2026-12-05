import json
from pathlib import Path
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from . import model_registry  # noqa: F401 -- register models and transactional listeners

ROOT = Path(__file__).resolve().parents[2]

def install_audit_triggers(conn):
    if conn.dialect.name == 'sqlite':
        for verb in ('UPDATE', 'DELETE'):
            conn.execute(text(f"CREATE TRIGGER IF NOT EXISTS audit_no_{verb.lower()} BEFORE {verb} ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END"))
    else:
        conn.execute(text("CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit is append-only'; END $$"))
        conn.execute(text('CREATE OR REPLACE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit FOR EACH ROW EXECUTE FUNCTION reject_audit_mutation()'))

def migrate(engine):
    config = Config(str(ROOT / 'alembic.ini'))
    with engine.connect() as connection:
        config.attributes['connection'] = connection
        tables = set(inspect(connection).get_table_names())
        if tables and 'alembic_version' not in tables:
            baseline = json.loads((ROOT / 'apps/api/migrations/baseline.json').read_text())
            if tables != set(baseline):
                raise RuntimeError('Неизвестная исходная схема. Требуется ручное сопоставление перед миграцией.')
            for table, columns in baseline.items():
                actual = {column['name'] for column in inspect(connection).get_columns(table)}
                if actual != set(columns):
                    raise RuntimeError(f'Исходная таблица {table} отличается от проверенной первой версии')
            connection.commit()
            command.stamp(config, '0001')
        # Alembic must own its transaction for CONCURRENTLY/autocommit blocks.
        connection.commit()
        command.upgrade(config, 'head')
        connection.commit()

def require_current_schema(engine):
    config = Config(str(ROOT / 'alembic.ini'))
    head = ScriptDirectory.from_config(config).get_current_head()
    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    if current != head:
        raise RuntimeError('Сначала выполните python -m alembic upgrade head')
