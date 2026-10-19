"""Rehearse schema upgrades on a new SQLite backup; never upgrade the source.

The resulting file is a verification artifact, not a replacement for a live
database: concurrent source writes after the snapshot are deliberately excluded.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from sqlalchemy import create_engine, URL
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from apps.api.database import migrate, require_current_schema
from apps.api.models import Base


def counts(connection):
    names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='alembic_version'")]
    return {name: connection.execute('SELECT count(*) FROM "'+name.replace('"', '""')+'"').fetchone()[0] for name in sorted(names)}


def version(connection): return connection.execute('SELECT version_num FROM alembic_version').fetchone()[0]


def prepare(source: Path, destination: Path):
    source, destination = source.resolve(), destination.resolve()
    if not source.is_file() or source == destination: raise ValueError('Укажите существующий источник и новый отдельный файл')
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600); os.close(descriptor)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as original:
        with closing(sqlite3.connect(destination)) as copy:
            original.backup(copy)
            if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': raise RuntimeError('Резервная копия повреждена')
            before, previous = counts(copy), version(copy)
    engine = create_engine(URL.create('sqlite', database=str(destination)))
    try:
        migrate(engine); require_current_schema(engine)
        with engine.connect() as connection:
            drift = compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata)
            if drift: raise RuntimeError('Схема копии отличается от текущих моделей')
    finally: engine.dispose()
    with closing(sqlite3.connect(destination)) as copy:
        after, current = counts(copy), version(copy)
        if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': raise RuntimeError('Проверка после миграции не прошла')
    changed = [name for name, count in before.items() if after.get(name) != count]
    if changed: raise RuntimeError('Изменилось число существующих записей: '+', '.join(changed))
    fingerprint = hashlib.sha256()
    with destination.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''): fingerprint.update(chunk)
    report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'source_modified': False, 'production_replacement': False,
        'source_revision': previous, 'target_revision': current, 'schema_drift': 0, 'integrity': 'ok',
        'preserved_table_counts': before, 'new_tables': sorted(set(after)-set(before)), 'backup_sha256': fingerprint.hexdigest(),
        'limitation': 'Snapshot rehearsal only; production cutover and PostgreSQL data transfer are separate operations.'}
    destination.with_suffix(destination.suffix+'.report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.source, args.destination)
    print(json.dumps({key: result[key] for key in ('source_revision', 'target_revision', 'schema_drift', 'integrity', 'source_modified', 'production_replacement')}, ensure_ascii=False))
