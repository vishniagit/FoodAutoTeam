"""One report store per configured database; SQLite remains usable in tests."""
import os
from functools import lru_cache
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from ..marketplace_report_models import reports, limits, names


@lru_cache(maxsize=8)
def engine_for(url):
    engine = create_engine(url, poolclass=NullPool, pool_pre_ping=True)
    # Preserve the historical stand-alone SQLite report cache. PostgreSQL
    # schemas are managed exclusively by Alembic, never by a request.
    if engine.dialect.name == 'sqlite':
        reports.metadata.create_all(engine, tables=[reports, limits, names])
    return engine


def connection():
    explicit = os.getenv('MARKETPLACE_REPORTS_DATABASE_URL')
    legacy_path = os.getenv('MARKETPLACE_REPORTS_DB')
    application = os.getenv('DATABASE_URL', '')
    if explicit:
        url = explicit
    elif legacy_path:
        path = Path(legacy_path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists(): path.touch(mode=0o600)
        url = 'sqlite:///' + path.as_posix()
    elif application.startswith('postgresql'):
        url = application
    else:
        path = Path('marketplace-reports.sqlite3').resolve()
        if not path.exists(): path.touch(mode=0o600)
        url = 'sqlite:///' + path.as_posix()
    return engine_for(url).connect()


def upsert(db, table, values):
    if not values: return
    insert = pg_insert if db.dialect.name == 'postgresql' else sqlite_insert
    statement = insert(table)
    keys = list(table.primary_key.columns)
    statement = statement.on_conflict_do_update(
        index_elements=keys,
        set_={column.name: statement.excluded[column.name] for column in table.columns if not column.primary_key},
    )
    db.execute(statement, values)
