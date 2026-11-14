"""Restore a local backup into the fixed stand DB. Never restore into source."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from .backup_postgres import ROOT, backup

TARGET = 'slimteam_stand'
PG_BIN = ROOT / '.tools/postgresql/runtime/usr/lib/postgresql/18/bin'


def connection_env(url):
    env = {key: value for key, value in os.environ.items() if not key.startswith('PG')}
    env.update(PGHOST=url.host or url.query.get('host', '127.0.0.1'), PGPORT=str(url.port or 5432),
               PGDATABASE=url.database, PGUSER=url.username or '', PGPASSWORD=url.password or '', PGCONNECT_TIMEOUT='10',
               LD_LIBRARY_PATH=str(ROOT / '.tools/postgresql/runtime/usr/lib/x86_64-linux-gnu'))
    return env


def target_url(raw):
    source = make_url(raw)
    if source.get_backend_name() != 'postgresql' or source.database in (None, TARGET, 'postgres', 'template0', 'template1'):
        raise ValueError('Use the source PostgreSQL DATABASE_URL; stand is always a separate slimteam_stand database')
    if source.query.get('service') or source.query.get('dbname'):
        raise ValueError('Database service/name query overrides are not supported')
    return source.set(database=TARGET)


def latest_dump(directory):
    candidates = sorted(Path(directory).glob('*.dump'), reverse=True)
    for path in candidates:
        manifest = path.with_suffix('.dump.json')
        if manifest.is_file():
            return path
    raise ValueError('No completed PostgreSQL dump with a manifest found')


def verify_dump(path):
    manifest = json.loads(path.with_suffix('.dump.json').read_text())
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    if path.stat().st_size != manifest['bytes'] or digest.hexdigest() != manifest['sha256']:
        raise ValueError('Backup size/checksum does not match its manifest')


def sanitize(connection):
    # Only the new stand DB reaches this function. Retain business facts, but
    # remove every reusable login and stop copied queues from doing work.
    if connection.scalar(text('SELECT current_database()')) != TARGET:
        raise ValueError('Sanitization is restricted to slimteam_stand')
    for table in ('oidc_sessions', 'demo_sessions', 'login_states', 'platform_login_attempts'):
        connection.execute(text(f'DELETE FROM {table}'))
    connection.execute(text('UPDATE local_accounts SET password_hash=NULL, setup_token_hash=NULL, setup_expires_at=NULL, version=version+1'))
    connection.execute(text('UPDATE marketplace_sync_streams SET enabled=false'))
    connection.execute(text("UPDATE marketplace_sync_jobs SET status='failed', lease_until=NULL, error='Stand refresh: copied job disabled' WHERE status IN ('queued','running','retry')"))
    connection.execute(text("UPDATE ai_jobs SET status='failed', lease_until=NULL, error='Stand refresh: copied job disabled' WHERE status IN ('queued','running')"))
    connection.execute(text('UPDATE rules SET enabled=false'))
    # A restored human confirmation never authorizes a write from a stand.
    from apps.api.mp_action_models import MPAction, MPActionLane
    from apps.api.services.mp_actions import transition
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    with Session(bind=connection) as db:
        for row in db.scalars(select(MPAction).where(MPAction.status.in_(('confirmed', 'running')))):
            transition(db, row, 'cancelled', 'system:stand-refresh', error='Копия базы: выполнение в кабинете отключено')
        for lane in db.scalars(select(MPActionLane)):
            lane.next_at, lane.catalog_at, lane.catalog_cursor = None, None, {}
        db.flush()
    # An audit row is part of the same stand-only transaction.
    from sqlalchemy.orm import Session
    from apps.api.services.audit import log
    with Session(bind=connection) as db:
        log(db, {'id': 'system:stand-refresh', 'tenant_id': '__system__'}, 'platform.stand.sanitized', {'database': TARGET})
        db.flush()


def refresh(raw, dump, *, replace=False):
    target = target_url(raw)
    verify_dump(dump)
    env = connection_env(target)
    binary = Path(os.getenv('PG_BIN', str(PG_BIN)))
    subprocess.run([str(binary / 'pg_restore'), '--list', str(dump)], env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    control = create_engine(target.set(database='postgres'), isolation_level='AUTOCOMMIT')
    try:
        with control.connect() as conn:
            if not conn.scalar(text('SELECT rolsuper FROM pg_roles WHERE rolname=current_user')):
                raise ValueError('Stand refresh requires a local PostgreSQL superuser to isolate restore connections')
            conn.execute(text("SELECT pg_advisory_lock(hashtext('slimteam-stand-refresh'))"))
            exists = conn.scalar(text('SELECT 1 FROM pg_database WHERE datname=:name'), {'name': TARGET})
            if exists:
                if not replace:
                    raise ValueError('Stand already exists. Stop its API and pass --replace explicitly')
                # Do not terminate somebody else's running stand sessions.
                active = conn.scalar(text('SELECT count(*) FROM pg_stat_activity WHERE datname=:name'), {'name': TARGET})
                if active:
                    raise ValueError('Stand has active connections; stop its API before refresh')
                conn.execute(text('DROP DATABASE slimteam_stand'))
            conn.execute(text('CREATE DATABASE slimteam_stand TEMPLATE template0'))
            # Block ordinary clients until restore, migrations and sanitization
            # finish. Operators need a PostgreSQL superuser for this procedure.
            conn.execute(text('ALTER DATABASE slimteam_stand CONNECTION LIMIT 0'))
            subprocess.run([str(binary / 'pg_restore'), '--dbname', TARGET, '--no-owner', '--no-acl', '--exit-on-error',
                            '--single-transaction', str(dump)], env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
            engine = create_engine(target)
            try:
                from apps.api.database import migrate
                migrate(engine)
                with engine.begin() as connection:
                    sanitize(connection)
            finally:
                engine.dispose()
            conn.execute(text('ALTER DATABASE slimteam_stand CONNECTION LIMIT -1'))
            return {'database': TARGET, 'restored': True, 'sanitized': True, 'source_modified': False}
    finally:
        control.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path)
    parser.add_argument('--backup-dir', type=Path, default=ROOT / 'artifacts/backups/postgresql')
    parser.add_argument('--new-backup', action='store_true')
    parser.add_argument('--replace', action='store_true')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        raw = os.environ['DATABASE_URL']
        target_url(raw)
        if not args.apply:
            print(json.dumps({'apply': False, 'target': TARGET, 'replace': args.replace}))
            return
        if args.new_backup:
            dump = ROOT / backup()['backup']
        else:
            dump = args.dump or latest_dump(args.backup_dir)
        print(json.dumps(refresh(raw, dump.resolve(), replace=args.replace)))
    except Exception as error:
        # Driver/subprocess exceptions can include connection secrets.
        print(json.dumps({'ok': False, 'error_type': type(error).__name__, 'detail': 'Stand refresh failed; DB remains unavailable if restore was incomplete'}))
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
