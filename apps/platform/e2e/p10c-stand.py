"""Owned PostgreSQL/API only; shared stand is a read-only source of one SKU/roles.

All runtime data, credentials and processes belong to /tmp/codex-P10c-work.
No system units, shared schema migrations or marketplace clients are involved.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
WORK = Path('/tmp/codex-P10c-work')
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/factory'))
WORK.mkdir(mode=0o700, exist_ok=True)
WORK.chmod(0o700)
os.environ.update(PYTHONDONTWRITEBYTECODE='1', TMPDIR=str(WORK), DEMO_MODE='false', PLATFORM_MODE='true',
    AUTO_MIGRATE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
    MP_CATALOG_SYNC_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false', COOKIE_SECURE='false',
    PUBLIC_MEDIA_BASE_URL='http://127.0.0.1:13125', WEB_ORIGIN='http://127.0.0.1:13125')
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P10c forbids non-loopback connections')
    return connect(self, address)


socket.socket.connect = local
binary = ROOT / '.tools/postgresql/runtime/usr/lib/postgresql/18/bin'
os.environ['LD_LIBRARY_PATH'] = str(ROOT / '.tools/postgresql/runtime/usr/lib/x86_64-linux-gnu')


def pg(name, *args):
    with (WORK / (name+'.log')).open('a') as output:
        subprocess.run([str(binary / name), *map(str, args)], env=os.environ, stdout=output, stderr=subprocess.STDOUT, check=True)


def runtime():
    value = json.loads((WORK / 'runtime.json').read_text())
    os.environ.update(DATABASE_URL=value['url'], MARKETPLACE_TENANT_ID=value['tenant'])
    return value


if sys.argv[1] == '--prepare':
    assert not (WORK / 'pg').exists(), 'Do not reuse an existing test cluster'
    password = secrets.token_urlsafe(32)
    password_file = WORK / 'pg-password'; password_file.write_text(password); password_file.chmod(0o600)
    pg('initdb', '-D', WORK / 'pg', '-U', 'codex_p10c', '--pwfile', password_file, '--auth-host=scram-sha-256',
       '--auth-local=scram-sha-256', '--no-locale', '--encoding=UTF8', '-L', ROOT / '.tools/postgresql/runtime/usr/share/postgresql/18')
    password_file.unlink()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    pg('pg_ctl', '-D', WORK / 'pg', '-l', WORK / 'pg.log', '-o',
       f"-h 127.0.0.1 -p {port} -k '' -c shared_buffers=16MB -c max_connections=20 -c max_locks_per_transaction=1024 -c jit=off", '-w', 'start')
    os.environ['PGPASSWORD'] = password
    pg('createdb', '-h', '127.0.0.1', '-p', port, '-U', 'codex_p10c', 'codex_p10c')
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session
    from apps.api.main import app  # Register complete metadata, no lifespan.
    from apps.api.database import migrate
    from apps.api.models import SKU
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee
    stand = {}
    for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1); stand[key] = value.strip().strip('"').strip("'")
    source_url = make_url(stand['DATABASE_URL'])
    assert (source_url.host, source_url.port, source_url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
    source = create_engine(source_url, hide_parameters=True)
    def values(row): return {column.name: getattr(row, column.name) for column in row.__table__.columns}
    with source.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        with Session(bind=connection) as db:
            accounts = list(db.scalars(select(LocalAccount).where(LocalAccount.login.in_(['stand-head', 'stand-manager', 'stand-designer']))))
            assert len(accounts) == 3
            tenant = accounts[0].tenant_id
            sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.status == 'active').order_by(SKU.code).limit(1))
            assert sku is not None
            copied_accounts, copied_sku = [values(a) for a in accounts], values(sku)
        connection.rollback()
    source.dispose()
    value = {'url': f'postgresql+psycopg://codex_p10c:{password}@127.0.0.1:{port}/codex_p10c', 'tenant': tenant,
             'sku': copied_sku['id'], 'port': port}
    (WORK / 'runtime.json').write_text(json.dumps(value)); (WORK / 'runtime.json').chmod(0o600)
    runtime()
    engine = create_engine(value['url'], hide_parameters=True)
    migrate(engine)
    from alembic import command
    from alembic.config import Config
    with engine.begin() as connection:
        config = Config(str(ROOT / 'alembic.ini')); config.attributes['connection'] = connection
        command.downgrade(config, 'd6b2a8f4c0e1'); command.upgrade(config, 'head')
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        config.attributes['connection'] = connection; command.check(config); connection.rollback()
    from catalog_fixture import install
    with Session(engine) as db:
        db.add(SKU(**copied_sku))
        for account in copied_accounts:
            db.add(LocalAccount(**account))
            db.add(Employee(tenant_id=tenant, name=account['login'], subject='local:'+account['id'], roles=account['roles'], active=True))
        for provider in ('wb', 'ozon', 'ym'):
            install(db, {'tenant_id': tenant, 'id': 'P10c-local-fixture'}, provider)
        db.commit()
    (WORK / 'product.json').write_text(json.dumps({'id': copied_sku['id'], 'name': copied_sku['name'], 'code': copied_sku['code']}))
    engine.dispose()
    print('Owned PostgreSQL: migration roundtrip + read-only alembic check passed; one SKU and three roles copied read-only')
elif sys.argv[1] == '--serve':
    value = runtime()
    try:
        with socket.create_connection(('127.0.0.1', value['port']), timeout=1): pass
    except OSError:
        pg('pg_ctl', '-D', WORK / 'pg', '-l', WORK / 'pg.log', '-o',
           f"-h 127.0.0.1 -p {value['port']} -k '' -c shared_buffers=16MB -c max_connections=20 -c max_locks_per_transaction=1024 -c jit=off", '-w', 'start')
    os.environ['PLATFORM_DIST'] = str(WORK / 'dist')
    import uvicorn
    import threading
    import time
    stop = WORK / 'stop-api'; stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config('apps.api.platform_main:app', host='127.0.0.1', port=13125,
        access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    try:
        server.run()
    finally:
        pg('pg_ctl', '-D', WORK / 'pg', '-m', 'fast', '-w', 'stop')
elif sys.argv[1] == '--tick':
    runtime()
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from apps.api.mp_action_models import MPAction
    from apps.api.services.mp_action_worker import step
    engine = create_engine(os.environ['DATABASE_URL'])
    def forbidden(*a, **k): raise AssertionError('No marketplace executor')
    with Session(engine) as db:
        for provider in ('wb', 'ozon', 'ym'):
            while db.scalar(select(MPAction.id).where(MPAction.provider == provider, MPAction.status == 'confirmed')):
                assert step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
    engine.dispose()
    print('Own actions: dry_run_ok; external_requests=0')
elif sys.argv[1] == '--check-shared':
    # Reuse the existing helper's read-only check, but never its server/seed modes.
    import runpy
    sys.argv = ['p10a-stand.py', '--alembic-check']
    runpy.run_path(str(ROOT / 'apps/platform/e2e/p10a-stand.py'), run_name='__main__')
elif sys.argv[1] == '--test-native':
    runtime()
    os.environ['TEST_P10C_DATABASE_URL'] = os.environ['DATABASE_URL']
    subprocess.run([sys.executable, '-m', 'pytest', '-q', '--tb=short', '-p', 'no:cacheprovider',
        '--basetemp=/tmp/codex-P10c-native-pytest', 'tests/test_published_media_postgres.py'], cwd=ROOT, check=True)
elif sys.argv[1] == '--reset':
    value = runtime()
    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.engine import make_url
    assert make_url(value['url']).database == 'codex_p10c'
    engine = create_engine(value['url'])
    keep = {'alembic_version', 'sku', 'skus', 'local_accounts', 'employees', 'mp_categories', 'mp_attributes', 'mp_attribute_values'}
    with engine.begin() as connection:
        tables = sorted(set(inspect(connection).get_table_names()) - keep)
        connection.execute(text('TRUNCATE '+', '.join('"'+table+'"' for table in tables)))
    engine.dispose()
    print('Only owned P10c test data reset; copied SKU and role accounts preserved')
elif sys.argv[1] == '--stop':
    (WORK / 'stop-api').touch()
