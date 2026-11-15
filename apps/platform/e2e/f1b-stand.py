"""Read-only stand snapshot -> private transaction for F1b acceptance.

Stop with /tmp/codex-F1b-work/stop-api; the entire schema rolls back.
"""
from contextlib import asynccontextmanager
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import sys
from threading import Lock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
WORK = Path('/tmp/codex-F1b-work')
WORK.mkdir(exist_ok=True)
EVIDENCE = ROOT/'docs/platform/reports/F1b-evidence'
EVIDENCE.mkdir(exist_ok=True)
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
os.environ.update(AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true', COOKIE_SECURE='false',
    WEB_ORIGIN='http://127.0.0.1:13160', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
    MP_CATALOG_SYNC_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false')
for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_REPORT_CHAT_IDS'):
    os.environ.pop(key, None)
connect = socket.socket.connect
def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('F1b prohibits external networks')
    return connect(self, address)
socket.socket.connect = local

from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from sqlalchemy import create_engine, text, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api import pnl_validation_models  # noqa: F401 -- register before private create_all
from apps.api.main import app
from apps.api.models import Base
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.security import db_session
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services import fulfillment

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
engine = create_engine(url)
connection = engine.connect()
transaction = connection.begin()
schema = 'codex_f1b_' + uuid4().hex
original_schema = engine.dialect.default_schema_name
fixture_path = WORK/'fixture.json'
try:
    connection.execute(text('SET TRANSACTION READ ONLY'))
    revision = connection.scalar(text('SELECT version_num FROM public.alembic_version'))
    public_check = Config(str(ROOT/'alembic.ini')); public_check.attributes['connection'] = connection
    try:
        command.check(public_check)
        check_result = 'no new upgrade operations'
    except CommandError as error:
        if str(error) != 'Target database is not up to date.':
            raise
        check_result = 'Target database is not up to date: pending F1/F1b migrations; not applied'
    (EVIDENCE/'stand-readonly.json').write_text(json.dumps({'read_only': True, 'revision': revision, 'check': check_result}))
    snapshot = dict(connection.execute(text('SELECT * FROM public.warehouse_stock_snapshots ORDER BY as_of DESC, created_at DESC LIMIT 1')).mappings().one())
    tenant = snapshot['tenant_id']
    copies = {}
    for table in ('skus', 'product_links', 'bundle_components', 'workspace_product_details'):
        copies[table] = [dict(r) for r in connection.execute(text(f'SELECT * FROM public.{table} WHERE tenant_id=:tenant'), {'tenant': tenant}).mappings()]
    stock_rows = [dict(r) for r in connection.execute(text('SELECT * FROM public.warehouse_stock_rows WHERE tenant_id=:tenant AND snapshot_id=:snapshot'), {'tenant': tenant, 'snapshot': snapshot['id']}).mappings()]
    transaction.rollback()
    transaction = connection.begin()
    connection.execute(text(f'CREATE SCHEMA {schema}'))
    connection.execute(text(f'SET LOCAL search_path TO {schema}'))
    engine.dialect.default_schema_name = schema
    Base.metadata.create_all(connection)
    connection.execute(text('DROP TABLE fulfillment_decisions'))
    connection.execute(text('ALTER TABLE skus DROP COLUMN is_component'))
    settings = Config(str(ROOT/'alembic.ini')); settings.attributes['connection'] = connection
    command.stamp(settings, 'f1c1526a1120')
    command.upgrade(settings, 'head'); command.check(settings)
    command.downgrade(settings, 'f1c1526a1120')
    command.upgrade(settings, 'head'); command.check(settings)
    (EVIDENCE/'migration.json').write_text(json.dumps({'postgres_roundtrip': True, 'alembic_check': 'no new upgrade operations', 'public_revision': revision, 'public_changed': False}))
    for table, values in copies.items():
        known = Base.metadata.tables[table]
        for row in values:
            connection.execute(known.insert().values(**{k: v for k, v in row.items() if k in known.c}))
    connection.execute(Base.metadata.tables['warehouse_stock_snapshots'].insert().values(**snapshot))
    connection.execute(Base.metadata.tables['warehouse_stock_rows'].insert(), stock_rows)
    fixture = {'tenant': tenant, 'accounts': {}}
    with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
        doc = json.loads((ROOT/'docs/platform/data/ff-mapping-2026-11-15.json').read_text())
        preview = fulfillment.apply_file(db, tenant, doc)
        (EVIDENCE/'mapping-dry-run.json').write_text(json.dumps(preview, ensure_ascii=False, indent=2))
        applied = fulfillment.apply_file(db, tenant, doc, apply=True)
        replay = fulfillment.apply_file(db, tenant, doc, apply=True)
        assert all(r['operation'] == 'unchanged' for r in replay['items'])
        data = fulfillment.listing(db, tenant)
        kit = next(r for r in data['items'] if r['code'] == '1206010228')
        assert kit['can_assemble'] == 11646//4, kit
        (EVIDENCE/'mapping-applied.json').write_text(json.dumps({'result': applied, 'replay_unchanged': True, 'passionfruit_kit': kit, 'pending': data['pending']}, ensure_ascii=False, indent=2))
        for label, roles in [('head', ['head']), ('manager', ['marketplace_manager']), ('designer', ['designer']), ('buyer', ['buyer'])]:
            password = secrets.token_urlsafe(24)
            account = LocalAccount(tenant_id=tenant, login='f1b-'+label, roles=roles, password_hash=hash_password(password), active=True)
            db.add(account); db.flush()
            db.add(Employee(tenant_id=tenant, name='Тест F1b · '+label, subject='local:'+account.id, roles=roles, active=True))
            fixture['accounts'][label] = {'login': account.login, 'password': password}
        db.commit()
    fixture_path.write_text(json.dumps(fixture)); fixture_path.chmod(0o600)
    mutex = Lock()
    def session():
        with mutex:
            with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
                yield db
    app.dependency_overrides[db_session] = session
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    @event.listens_for(engine, 'begin')
    def read_only(other):
        other.exec_driver_sql('SET TRANSACTION READ ONLY')
    stop = WORK/'stop-api'; stop.unlink(missing_ok=True)
    async def watch():
        while not stop.exists():
            await asyncio.sleep(.2)
        server.should_exit = True
    @asynccontextmanager
    async def lifespan(_):
        watcher = asyncio.create_task(watch())
        try:
            yield
        finally:
            watcher.cancel()
    app.router.lifespan_context = lifespan
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13161, access_log=False, timeout_graceful_shutdown=3))
    server.run()
finally:
    app.dependency_overrides.pop(db_session, None)
    transaction.rollback(); connection.close()
    engine.dialect.default_schema_name = original_schema
    fixture_path.unlink(missing_ok=True)
    with engine.connect() as check:
        assert not check.scalar(text('SELECT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname=:schema)'), {'schema': schema})
        assert check.scalar(text('SELECT version_num FROM public.alembic_version')) == revision
    (EVIDENCE/'cleanup.json').write_text(json.dumps({'rolled_back': True, 'schema_absent': True, 'public_revision_unchanged': True}))
    engine.dispose()
