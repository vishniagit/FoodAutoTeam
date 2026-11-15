"""P27 acceptance on local PostgreSQL, in a private schema rolled back on exit.

No public tables are mutated or locked by migrations. No worker or transport
runs. Login passwords exist only in the protected temporary fixture file.
"""
from contextlib import asynccontextmanager
from datetime import timedelta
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
WORK = Path('/tmp/codex-P27-work')
WORK.mkdir(exist_ok=True)
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")

from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true', COOKIE_SECURE='false',
                  WEB_ORIGIN='http://127.0.0.1:13140', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
                  MP_CATALOG_SYNC_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false',
                  TELEGRAM_REPORT_SECRET_ENV_FILE=str(WORK/'absent-telegram'))
for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_REPORT_CHAT_IDS'):
    os.environ.pop(key, None)
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P27 acceptance forbids external connections')
    return connect(self, address)


socket.socket.connect = local
from alembic import command
from alembic.config import Config
from apps.api.main import app as api
from apps.api.platform_main import create_app
from apps.api.models import Base, SKU, now
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee, Supplier
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer, MarketplaceJob, MarketplaceFact
from apps.api.security import db_session
from apps.api.services.local_auth import hash_password
from apps.api.services.marketplace_reports import today
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services.http_observability import configure_http_logging

engine = create_engine(url)
schema = 'codex_p27_' + uuid4().hex
connection = engine.connect()
transaction = connection.begin()
original_default_schema = engine.dialect.default_schema_name
fixture_path = WORK/'fixture.json'
try:
    # Read-only audit of the existing stand; its pending migration is expected.
    connection.execute(text('SET TRANSACTION READ ONLY'))
    revision = connection.scalar(text('SELECT version_num FROM alembic_version'))
    settings = Config(str(ROOT/'alembic.ini'))
    from alembic.script import ScriptDirectory
    assert ScriptDirectory.from_config(settings).get_revision(revision), 'Unknown stand schema'
    settings.attributes['connection'] = connection
    try:
        command.check(settings)
    except Exception as error:
        (WORK/'stand-readonly-check.json').write_text(json.dumps({'read_only': True, 'revision': revision, 'result': type(error).__name__, 'pending_revision': 'p27a1b2c3d4e'}))
    transaction.rollback()
    transaction = connection.begin()
    connection.execute(text(f'CREATE SCHEMA {schema}'))
    connection.execute(text(f'SET LOCAL search_path TO {schema}'))
    # Clone only the original settings table shape, without copying tenant data.
    connection.execute(text(f'CREATE TABLE onec_stock_settings (LIKE public.onec_stock_settings INCLUDING ALL)'))
    engine.dialect.default_schema_name = schema
    # The shared stand predates the repository's explicit index names. Normalize
    # names only in this private clone, independently of the P27 column migration.
    quote = connection.dialect.identifier_preparer.quote
    for item in inspect(connection).get_indexes('onec_stock_settings'):
        if item['column_names'] == ['tenant_id'] and not item['unique']:
            connection.execute(text(f'ALTER INDEX {quote(item["name"])} RENAME TO ix_onec_stock_settings_tenant_id'))
    for item in inspect(connection).get_unique_constraints('onec_stock_settings'):
        if item['column_names'] == ['tenant_id']:
            connection.execute(text(f'ALTER TABLE onec_stock_settings RENAME CONSTRAINT {quote(item["name"])} TO uq_onec_stock_settings_tenant'))
    Base.metadata.create_all(connection)
    # All other tables were created from the current metadata; test P27 only.
    parent = 'f2b3c4d5e6a7'
    command.stamp(settings, parent)
    command.upgrade(settings, 'head')
    command.check(settings)
    command.downgrade(settings, parent)
    command.upgrade(settings, 'head')
    command.check(settings)
    (WORK/'migration.json').write_text(json.dumps({'postgres_roundtrip': True, 'alembic_check': 'no new upgrade operations', 'schema': schema, 'public_tables_changed': False}))
    if '--alembic-check' in sys.argv:
        print('P27 PostgreSQL private-schema upgrade/downgrade/upgrade and alembic check passed')
    else:
        fixture = {'tenant': 'codex-P27', 'sku_id': str(uuid4()), 'supplier_id': str(uuid4()), 'accounts': {}}
        with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
            for role, roles in [('head', ['head']), ('manager', ['marketplace_manager']), ('designer', ['designer'])]:
                password = secrets.token_urlsafe(24)
                account = LocalAccount(tenant_id=fixture['tenant'], login='p27-'+role, roles=roles, password_hash=hash_password(password), active=True)
                db.add(account)
                db.flush()
                db.add(Employee(tenant_id=fixture['tenant'], name='P27 проверка · '+role, subject='local:'+account.id, roles=roles, active=True))
                fixture['accounts'][role] = {'login': account.login, 'password': password}
            db.add(SKU(id=fixture['sku_id'], tenant_id=fixture['tenant'], code='P27-ACCEPTANCE', name='Товар P27 для проверки склада', category='Проверка', stock=0, cost=10, price=100, status='active'))
            db.add(Supplier(id=fixture['supplier_id'], tenant_id=fixture['tenant'], name='Поставщик P27', country='RU', language='Русский', status='active', lead_days=14, moq=1, pack_size=1))
            account = MarketplaceAccount(tenant_id=fixture['tenant'], provider='wb', account_key='p27-synthetic', label='WB записанная фикстура', secret_ref='env:P27_UNUSED')
            db.add(account)
            db.flush()
            job = MarketplaceJob(tenant_id=fixture['tenant'], account_id=account.id, stream_id='p27-recorded', kind='sales', since=today()-timedelta(days=29), until=today(), status='done', next_attempt_at=now())
            db.add(job)
            db.flush()
            db.add(MarketplaceOffer(tenant_id=fixture['tenant'], account_id=account.id, external_sku='P27-RECORDING', article='P27-ACCEPTANCE', name='Товар P27', sku_id=fixture['sku_id'], unit_factor=1, confirmed_by='fixture', packaging='single'))
            for kind, category, amount, quantity in [('sales', 'sale', 3000, 30), ('stocks', 'quantity', None, 0)]:
                db.add(MarketplaceFact(tenant_id=fixture['tenant'], account_id=account.id, kind=kind, source_id=kind, external_sku='P27-RECORDING', day=today(), category=category, amount=amount, quantity=quantity, raw={'synthetic': True}, payload_hash='0'*64, job_id=job.id))
            db.commit()
        fixture_path.write_text(json.dumps(fixture))
        fixture_path.chmod(0o600)
        from apps.api.services import onec_stock, telegram_report_settings
        original_now = onec_stock.now
        def shifted_now():
            clock = WORK/'clock-hours'
            return original_now()+timedelta(hours=int(clock.read_text()) if clock.exists() else 0)
        onec_stock.now = shifted_now
        # Synthetic connection metadata only; no Telegram transport is started.
        os.environ.update(MARKETPLACE_TENANT_ID=fixture['tenant'], TELEGRAM_REPORT_MENU_ENABLED='true')
        telegram_report_settings.secret_values = lambda: {'TELEGRAM_BOT_TOKEN': '123456:'+('s'*35), 'TELEGRAM_REPORT_CHAT_IDS': '42'}
        from apps.api.calculation_models import CalculationRecord
        with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
            delivery = str(uuid4())
            target = next(iter(telegram_report_settings.destinations(fixture['tenant'])))
            for identity, kind, snapshot in [
                (delivery, telegram_report_settings.CLAIM_KIND, {'entry_kind': 'target', 'until': today().isoformat(), 'target_key': target, 'complete': False}),
                (str(uuid4()), telegram_report_settings.RESULT_KIND, {'delivery_id': delivery, 'status': 'unknown', 'error_code': 'SYNTHETIC_TIMEOUT'}),
            ]:
                db.add(CalculationRecord(id=identity, tenant_id=fixture['tenant'], kind=kind, request_key=identity,
                    request_hash='0'*64, fingerprint='0'*64, snapshot=snapshot, created_by='system:P27-synthetic-history'))
            db.commit()
        mutex = Lock()

        def session():
            with mutex:
                with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
                    yield db

        api.dependency_overrides[db_session] = session
        api.state.engine = engine
        api.state.request_limiter = RequestLimiter(config_from_env({}))
        api.state.request_metrics = RequestMetrics()
        configure_http_logging()
        # All out-of-band connections are read-only. No lifespans or workers.
        @event.listens_for(engine, 'begin')
        def read_only(other):
            other.exec_driver_sql('SET TRANSACTION READ ONLY')

        stop = WORK/'stop-api'
        stop.unlink(missing_ok=True)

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

        import uvicorn
        app = create_app(WORK/'dist')
        app.router.lifespan_context = lifespan
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13141, access_log=False, timeout_graceful_shutdown=3))
        server.run()
finally:
    api.dependency_overrides.pop(db_session, None)
    transaction.rollback()
    connection.close()
    engine.dialect.default_schema_name = original_default_schema
    fixture_path.unlink(missing_ok=True)
    with engine.connect() as check:
        assert not check.scalar(text('SELECT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname=:schema)'), {'schema': schema})
        assert check.scalar(text('SELECT version_num FROM public.alembic_version')) == revision
    (WORK/'cleanup.json').write_text(json.dumps({'rolled_back': True, 'schema_absent': True, 'public_revision_unchanged': True}))
    engine.dispose()
    print('P27 private schema rolled back; public database unchanged', flush=True)
