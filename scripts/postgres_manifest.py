"""Stream a consistent, type-aware manifest for PostgreSQL restore checks."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
from psycopg import sql
from sqlalchemy import JSON, create_engine, inspect
from scripts.migrate_sqlite_to_postgres import update_digest, _head


def manifest(url, snapshot_id=None):
    engine = create_engine(url)
    try:
        with engine.connect() as db:
            inspector = inspect(db)
            tables = sorted(set(inspector.get_table_names()) - {'alembic_version'})
            columns = {name: inspector.get_columns(name) for name in tables}
            keys = {name: inspector.get_pk_constraint(name)['constrained_columns'] for name in tables}
        result = {'revision': _head(engine), 'tables': {}, 'checked_at': datetime.now(timezone.utc).isoformat()}
        with closing(engine.raw_connection()) as raw:
            pg = raw.driver_connection
            with pg.transaction():
                pg.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                if snapshot_id is not None:
                    pg.execute(sql.SQL('SET TRANSACTION SNAPSHOT {}').format(sql.Literal(snapshot_id)))
                pg.execute('SET LOCAL timezone TO UTC')
                for name in tables:
                    if not keys[name]: raise RuntimeError('Manifest requires a primary key: ' + name)
                    selectors = [sql.SQL('{}::text').format(sql.Identifier(column['name'])) if isinstance(column['type'], JSON)
                                 else sql.Identifier(column['name']) for column in columns[name]]
                    query = sql.SQL('SELECT {} FROM {} ORDER BY {}').format(sql.SQL(',').join(selectors),
                        sql.Identifier(name), sql.SQL(',').join(map(sql.Identifier, keys[name])))
                    digest = hashlib.sha256(); count = 0
                    with pg.cursor(name='manifest_' + name) as cursor:
                        cursor.execute(query)
                        for row in cursor:
                            update_digest(digest, row, columns[name]); count += 1
                    result['tables'][name] = {'rows': count, 'sha256': digest.hexdigest()}
            raw.commit()
        return result
    finally: engine.dispose()


def compare(expected, actual):
    if expected['revision'] != actual['revision'] or expected['tables'] != actual['tables']:
        raise RuntimeError('Restored database differs from the verified manifest')
    return {'verified': True, 'revision': actual['revision'], 'tables': len(actual['tables']),
            'rows': sum(table['rows'] for table in actual['tables'].values())}
