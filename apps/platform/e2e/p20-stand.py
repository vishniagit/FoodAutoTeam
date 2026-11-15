"""Local P20 acceptance: stand-only connection, rollback of every test write.

The API uses request savepoints within one outer transaction. Even append-only
evidence disappears on shutdown, without disabling the database's audit guards.
No migration is applied to the stand. Credentials exist only in the temp fixture.
"""
from contextlib import asynccontextmanager, contextmanager
import asyncio
from datetime import timedelta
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
WORK = Path('/tmp/codex-P20-work')
WORK.mkdir(exist_ok=True)
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand database required'
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AUTO_MIGRATE='false',
                  DEMO_MODE='false', PLATFORM_MODE='true', WEB_ORIGIN='http://127.0.0.1:13126',
                  COOKIE_SECURE='false', TELEGRAM_REPORT_SECRET_ENV_FILE='/tmp/codex-P20-work/no-telegram')
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('External network forbidden in P20 acceptance')
    return connect(self, address)


socket.socket.connect = local


def config():
    from alembic.config import Config
    return Config(str(ROOT / 'alembic.ini'))


if sys.argv[1] == '--inventory':
    from apps.api.main import app  # register existing models
    from apps.api.models import Base
    engine = create_engine(url)
    names = ('suppliers', 'purchase_orders', 'receipts', 'shipment_plans',
             'supplier_sku_conditions', 'sku_procurement_parameters',
             'supplier_contracts', 'inventory_disposals', 'inventory_issues', 'manufacturer_profiles',
             'lot_costs', 'order_payment_plans')
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        existing = set(inspect(connection).get_table_names())
        counts = {name: connection.scalar(select(func.count()).select_from(Base.metadata.tables[name]))
                  for name in names if name in existing and name in Base.metadata.tables}
        result = {'read_only': connection.scalar(text('SHOW transaction_read_only')), 'rows': counts}
        Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        connection.rollback()
    engine.dispose()
    print('P20 stand inventory recorded (read-only)')
elif sys.argv[1] == '--alembic-check':
    from alembic import command
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            settings = config()
            settings.attributes['connection'] = connection
            command.check(settings)
            connection.rollback()
    finally:
        engine.dispose()
elif sys.argv[1] == '--serve':
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    import uvicorn
    from apps.api.main import app
    from apps.api.models import ApprovalTemplate, Base, SKU, now
    from apps.api.local_account_models import LocalAccount
    from apps.api.security import db_session
    from apps.api.services.local_auth import hash_password
    from apps.api.workspace_models import Employee, Supplier
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob, MarketplaceOffer
    from apps.api.services.marketplace_reports import today

    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    tenant = 'codex-P20-' + str(uuid4())
    lock = Lock()
    fixture = {'tenant': tenant, 'accounts': {}, 'sku_id': str(uuid4()), 'supplier_id': str(uuid4())}
    # Accept only the exact repository schema; this harness never migrates it.
    current = MigrationContext.configure(connection).get_current_revision()
    head = ScriptDirectory.from_config(config()).get_revision('head')
    assert current == head.revision, \
        'Unexpected stand schema; owner must review it'
    with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
        for role, roles in (('head', ['head']), ('manager', ['marketplace_manager']), ('designer', ['designer'])):
            password = secrets.token_urlsafe(24)
            account = LocalAccount(tenant_id=tenant, login=f'p20-{role}-{uuid4().hex[:10]}',
                                   roles=roles, password_hash=hash_password(password), active=True)
            db.add(account)
            db.flush()
            db.add(Employee(tenant_id=tenant, name=f'P20 тест · {role}', subject='local:' + account.id,
                            roles=roles, active=True))
            fixture['accounts'][role] = {'login': account.login, 'password': password}
        db.add(SKU(id=fixture['sku_id'], tenant_id=tenant, code='P20-ACCEPTANCE',
                   name='P20 тестовая позиция · удалить после проверки', category='P20 тест',
                   stock=0, cost='12.35', price='99.00', status='active', version=1))
        db.add(Supplier(id=fixture['supplier_id'], tenant_id=tenant,
                        name='P20 тестовый поставщик · удалить после проверки', country='Россия', language='Русский',
                        status='active', lead_days=7, moq=10, pack_size=5, version=1))
        template = ApprovalTemplate(tenant_id=tenant, name='P20 тестовый маршрут', roles=['head'], mode='sequential')
        account = MarketplaceAccount(tenant_id=tenant, provider='wb', account_key='p20-synthetic',
                                     label='P20 тестовые сохранённые данные WB', secret_ref='env:P20_SYNTHETIC_UNUSED')
        db.add_all([template, account])
        db.flush()
        fixture['template_id'] = template.id
        job = MarketplaceJob(tenant_id=tenant, account_id=account.id, stream_id='p20-synthetic', kind='sales',
                             since=today() - timedelta(days=29), until=today(), status='done', next_attempt_at=now())
        db.add(job)
        db.flush()
        db.add(MarketplaceOffer(tenant_id=tenant, account_id=account.id, external_sku='P20-SYNTHETIC',
                               article='P20-ACCEPTANCE', name='P20 тестовая позиция', sku_id=fixture['sku_id'],
                               unit_factor=1, confirmed_by='P20 synthetic acceptance fixture', packaging='single'))
        for kind, category, quantity in (('sales', 'sale', 30), ('stocks', 'quantity', 0)):
            db.add(MarketplaceFact(tenant_id=tenant, account_id=account.id, kind=kind,
                                   source_id='P20-synthetic-' + kind, external_sku='P20-SYNTHETIC', day=today(),
                                   category=category, quantity=quantity, amount='3000.00' if kind == 'sales' else None,
                                   raw={'synthetic': 'P20 acceptance fixture; never requested from a marketplace'},
                                   payload_hash='0' * 64, job_id=job.id, warehouse='P20 тестовый склад'))
        db.commit()
    fixture_path = WORK / 'fixture.json'
    fixture_path.write_text(json.dumps(fixture))
    fixture_path.chmod(0o600)

    class LockedSession(Session):
        """SSE closes its initial session before returning the response."""
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._p20_locked = True

        def close(self):
            try:
                super().close()
            finally:
                if self._p20_locked:
                    self._p20_locked = False
                    lock.release()

    def session():
        lock.acquire()
        db = LockedSession(bind=connection, join_transaction_mode='create_savepoint')
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def event_session(_engine):
        with lock:
            with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
                yield db

    from apps.api.domains.platform_v3 import events
    # The real SSE reader must see the same uncommitted fixture as requests.
    events.Session = event_session
    app.dependency_overrides[db_session] = session
    original_lifespan = app.router.lifespan_context
    stop_file = WORK / 'stop-api'
    stop_file.unlink(missing_ok=True)

    async def watch_stop():
        while not stop_file.exists():
            await asyncio.sleep(0.2)
        server.should_exit = True

    @asynccontextmanager
    async def lifespan(application):
        watcher = asyncio.create_task(watch_stop())
        try:
            async with original_lifespan(application):
                yield
        finally:
            watcher.cancel()
            transaction.rollback()
            connection.close()
            with engine.connect() as check:
                remaining = {}
                existing = set(inspect(check).get_table_names())
                for table in Base.metadata.sorted_tables:
                    if table.name in existing and 'tenant_id' in table.c:
                        count = check.scalar(select(func.count()).select_from(table).where(table.c.tenant_id == tenant))
                        if count:
                            remaining[table.name] = count
            (WORK / 'cleanup.json').write_text(json.dumps({'tenant': tenant, 'transaction_rolled_back': True,
                                                         'remaining_rows': remaining}, indent=2))
            fixture_path.unlink(missing_ok=True)
            engine.dispose()

    app.router.lifespan_context = lifespan
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13127,
                                          access_log=False, timeout_graceful_shutdown=3))
    server.run()
else:
    raise SystemExit('Use --serve, --inventory OUTPUT, or --alembic-check')
