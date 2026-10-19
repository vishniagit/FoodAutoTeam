"""Copy a prepared SQLite snapshot into an empty PostgreSQL candidate database.

POSTGRES_TARGET_URL is read from the environment, never from command arguments.
The source is read-only. All data inserts and their verification form a single
transaction. Existing destination data is never replaced or truncated.
"""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from psycopg import sql
from sqlalchemy import Boolean, Date, DateTime, Integer, JSON, LargeBinary, Numeric, create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.dialects.sqlite import dialect as sqlite_dialect

from apps.api.database import migrate, require_current_schema
from apps.api.models import Base


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def convert(value, kind):
    if value is None: return None
    if isinstance(kind, Boolean):
        if value not in (0, 1, False, True): raise ValueError('Invalid SQLite boolean')
        return bool(value)
    if isinstance(kind, DateTime):
        value = datetime.fromisoformat(value) if isinstance(value, str) else value
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    if isinstance(kind, Date): return date.fromisoformat(value) if isinstance(value, str) else value
    if isinstance(kind, Numeric):
        # Match the existing application's SQLite Numeric result processor,
        # including its declared decimal scale, rather than float arithmetic.
        processor = kind.result_processor(sqlite_dialect(), None)
        result = processor(value) if processor else Decimal(str(value))
        if not result.is_finite(): raise ValueError('Non-finite decimal')
        return result
    if isinstance(kind, Integer):
        if int(value) != value: raise ValueError('Non-integral integer')
        return int(value)
    if isinstance(kind, JSON):
        json.loads(value)  # Keep original text, including JSON null vs SQL NULL.
        return value
    if isinstance(kind, LargeBinary): return bytes(value)
    return value


def canonical(value, kind):
    if value is None: return None
    if isinstance(kind, JSON): return {'json': json.loads(value)}
    if isinstance(value, datetime): return value.astimezone(timezone.utc).isoformat(timespec='microseconds')
    if isinstance(value, date): return value.isoformat()
    if isinstance(value, Decimal): return str(value)
    if isinstance(value, (bytes, memoryview)): return {'bytes': hashlib.sha256(bytes(value)).hexdigest(), 'length': len(value)}
    return value


def update_digest(digest, row, columns):
    data = json.dumps([canonical(value, column['type']) for value, column in zip(row, columns)],
                      sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()
    digest.update(len(data).to_bytes(8, 'big')); digest.update(data)


def execute(source, cache, target_url, report_path):
    source = Path(source).resolve()
    report_path = Path(report_path).resolve()
    url = make_url(target_url)
    if url.get_backend_name() != 'postgresql' or not (url.database or '').startswith('slimteam_candidate_'):
        raise ValueError('A separately created slimteam_candidate_* PostgreSQL database is required')
    if not source.is_file() or report_path.exists(): raise ValueError('Existing source and new report path required')
    engine = create_engine(url, pool_pre_ping=True)
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'source': str(source),
              'destination': url.database, 'source_modified': False, 'tables': {}, 'verified': False}
    try:
        migrate(engine)
        require_current_schema(engine)
        with engine.connect() as connection:
            drift = compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata)
            if drift: raise RuntimeError('Destination schema differs from current models')
            inspector = inspect(connection)
            tables = sorted(set(inspector.get_table_names()) - {'alembic_version'})
            specs = {name: inspector.get_columns(name) for name in tables}
            keys = {name: inspector.get_pk_constraint(name)['constrained_columns'] for name in tables}
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original:
            original.execute('BEGIN')  # One SQLite read snapshot across all tables.
            if original.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': raise RuntimeError('SQLite integrity failure')
            if original.execute('SELECT version_num FROM alembic_version').fetchone()[0] != _head(engine):
                raise RuntimeError('Prepare/migrate the snapshot first; live sources are never upgraded here')
            source_tables = {row[0] for row in original.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")} - {'alembic_version'}
            if source_tables != set(tables): raise RuntimeError('Source and destination table sets differ')
            cache_connection = sqlite3.connect(Path(cache).resolve().as_uri() + '?mode=ro', uri=True) if cache else None
            if cache_connection: cache_connection.execute('BEGIN')
            try:
                with closing(engine.raw_connection()) as raw:
                    # SQLAlchemy's connection proxy does not commit on context exit.
                    pg = raw.driver_connection
                    with pg.transaction(), pg.cursor() as cursor:
                        cursor.execute('SET LOCAL timezone TO UTC')
                        cursor.execute('SET LOCAL lock_timeout TO \'5s\'')
                        cursor.execute('SET LOCAL statement_timeout TO \'10min\'')
                        cursor.execute('SELECT pg_advisory_xact_lock(174931, 20261019)')
                        for name in tables:
                            cursor.execute(sql.SQL('SELECT EXISTS (SELECT 1 FROM {})').format(sql.Identifier(name)))
                            if cursor.fetchone()[0]: raise RuntimeError('Refusing nonempty destination table: ' + name)
                        for name in tables:
                            columns = specs[name]
                            names = [column['name'] for column in columns]
                            source_columns = [row[1] for row in original.execute('PRAGMA table_info(' + identifier(name) + ')')]
                            if set(source_columns) != set(names) or not keys[name]:
                                raise RuntimeError('Columns or primary key differ: ' + name)
                            reader = original
                            if cache_connection and name in {'marketplace_reports', 'marketplace_report_limits', 'marketplace_product_names'}:
                                if original.execute('SELECT count(*) FROM ' + identifier(name)).fetchone()[0]:
                                    raise RuntimeError('Ambiguous existing report cache: ' + name)
                                reader = cache_connection
                            query = 'SELECT ' + ','.join(map(identifier, names)) + ' FROM ' + identifier(name) + ' ORDER BY ' + ','.join(map(identifier, keys[name]))
                            count = 0; digest = hashlib.sha256()
                            with cursor.copy(sql.SQL('COPY {} ({}) FROM STDIN').format(
                                sql.Identifier(name), sql.SQL(',').join(map(sql.Identifier, names)))) as copy:
                                for values in reader.execute(query):
                                    row = tuple(convert(value, column['type']) for value, column in zip(values, columns))
                                    copy.write_row(row); update_digest(digest, row, columns); count += 1
                            # JSON is read as text to preserve the distinction between SQL
                            # NULL and a JSON value of null. Other types stay native.
                            selectors = [sql.SQL('{}::text').format(sql.Identifier(column['name'])) if isinstance(column['type'], JSON)
                                         else sql.Identifier(column['name']) for column in columns]
                            select = sql.SQL('SELECT {} FROM {} ORDER BY {}').format(sql.SQL(',').join(selectors),
                                sql.Identifier(name), sql.SQL(',').join(map(sql.Identifier, keys[name])))
                            actual = hashlib.sha256(); actual_count = 0
                            with pg.cursor(name='verify_' + name) as verify:
                                verify.execute(select)
                                for row in verify:
                                    update_digest(actual, row, columns); actual_count += 1
                            if count != actual_count or digest.digest() != actual.digest():
                                raise RuntimeError('Full data verification failed: ' + name)
                            report['tables'][name] = {'rows': count, 'sha256': digest.hexdigest()}
                            print(json.dumps({'table': name, 'rows': count, 'verified': True}), flush=True)
                        # Models currently use text UUID keys. Explicitly reject future
                        # sequence-backed tables until their sequence reset is supported.
                        cursor.execute("SELECT count(*) FROM pg_class WHERE relkind='S' AND relnamespace='public'::regnamespace")
                        if cursor.fetchone()[0]: raise RuntimeError('Sequence reset support is required')
                    raw.commit()
            finally:
                if cache_connection: cache_connection.close()
        report.update(verified=True, schema_drift=0, revision=_head(engine),
                      finished_at=datetime.now(timezone.utc).isoformat(), rows=sum(t['rows'] for t in report['tables'].values()))
        descriptor = os.open(report_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, 'w') as stream: json.dump(report, stream, ensure_ascii=False, indent=2)
        return report
    finally:
        engine.dispose()


def _head(engine):
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--report-cache', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = execute(args.source, args.report_cache, os.environ['POSTGRES_TARGET_URL'], args.report)
    except Exception as error:
        # Driver exceptions can contain private row values. Details belong only
        # in a protected diagnostic file, never in cron/systemd output.
        diagnostic = args.report.with_suffix('.error.txt')
        fd = os.open(diagnostic, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        import traceback
        with os.fdopen(fd, 'w') as stream: traceback.print_exc(file=stream)
        print(json.dumps({'verified': False, 'error_type': type(error).__name__, 'diagnostic': str(diagnostic)}))
        raise SystemExit(1)
    print(json.dumps({key: result[key] for key in ('verified', 'schema_drift', 'revision', 'rows')}))
