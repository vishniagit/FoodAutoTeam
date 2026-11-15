"""F1 acceptance: read-only stand evidence, disposable PostgreSQL transaction.

Run from the repository root. Stop with /tmp/codex-F1-work/stop-api.
No public data writes, marketplace transports, worker or systemd lifecycle.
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
WORK = Path('/tmp/codex-F1-work')
WORK.mkdir(exist_ok=True)
EVIDENCE = ROOT/'docs/platform/reports/F1-evidence'
EVIDENCE.mkdir(exist_ok=True)
(EVIDENCE/'cleanup.json').unlink(missing_ok=True)
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
os.environ.update(AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true', COOKIE_SECURE='false',
    WEB_ORIGIN='http://127.0.0.1:13154', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
    MP_CATALOG_SYNC_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false')
for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_REPORT_CHAT_IDS'):
    os.environ.pop(key, None)
connect = socket.socket.connect
def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('F1 acceptance prohibits external networks')
    return connect(self, address)
socket.socket.connect = local

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api import pnl_validation_models  # register metadata before private create_all
from apps.api.main import app
from apps.api.models import Base, SKU, now
from apps.api.local_account_models import LocalAccount
from apps.api.security import db_session
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services.marketplace_reports import today
from apps.api.workspace_models import Supplier, Employee, SalesDay
from apps.api.supplier_sku_models import SKUProcurementParameter
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer, MarketplaceJob, MarketplaceFact

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
engine = create_engine(url)
connection = engine.connect()
transaction = connection.begin()
schema = 'codex_f1_' + uuid4().hex
original_schema = engine.dialect.default_schema_name
fixture_path = WORK/'fixture.json'
try:
    connection.execute(text('SET TRANSACTION READ ONLY'))
    revision = connection.scalar(text('SELECT version_num FROM public.alembic_version'))
    public_settings = Config(str(ROOT/'alembic.ini')); public_settings.attributes['connection'] = connection
    try:
        command.check(public_settings)
        public_check = 'no new upgrade operations'
    except Exception as error:
        public_check = type(error).__name__ + ': pending migration; not applied'
    (EVIDENCE/'stand-readonly-check.json').write_text(json.dumps({'read_only': True, 'revision': revision, 'result': public_check}))
    snapshot = connection.execute(text('SELECT * FROM public.warehouse_stock_snapshots ORDER BY as_of DESC, created_at DESC LIMIT 1')).mappings().one()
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
    # Only F1 migration columns are removed from this empty private schema.
    connection.execute(text('DROP TABLE inventory_expected_movements'))
    connection.execute(text('ALTER TABLE product_links DROP COLUMN unit_factor'))
    connection.execute(text('ALTER TABLE onec_stock_settings DROP COLUMN excluded_warehouses'))
    settings = Config(str(ROOT/'alembic.ini')); settings.attributes['connection'] = connection
    command.stamp(settings, 'f3c4d5e6a7b8')
    command.upgrade(settings, 'head'); command.check(settings)
    command.downgrade(settings, 'f3c4d5e6a7b8')
    command.upgrade(settings, 'head'); command.check(settings)
    (EVIDENCE/'migration.json').write_text(json.dumps({'postgres_roundtrip': True, 'alembic_check': 'no new upgrade operations', 'public_revision': revision, 'public_changed': False}))
    for table, values in copies.items():
        if values:
            known = Base.metadata.tables[table]
            for row in values:
                connection.execute(known.insert().values(**{k: v for k, v in row.items() if k in known.c}))
    connection.execute(Base.metadata.tables['warehouse_stock_snapshots'].insert().values(**dict(snapshot)))
    if stock_rows:
        connection.execute(Base.metadata.tables['warehouse_stock_rows'].insert(), stock_rows)
    fixture = {'tenant': tenant, 'sku_id': 'f1-demo', 'supplier_id': 'f1-supplier', 'accounts': {}}
    with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
        from apps.api.services import onec_stock
        view = onec_stock.overview(db, tenant)
        (EVIDENCE/'real-snapshot.json').write_text(json.dumps({'as_of': str(snapshot['as_of']), 'articles': len(view['products']), 'unmatched': len([p for p in view['products'] if not p['sku']]), 'unmatched_units': sum(int(p['total']) for p in view['products'] if not p['sku']), 'source': 'stand read-only; further writes only in disposable schema'}))
        for label, roles in [('head', ['head']), ('manager', ['marketplace_manager']), ('designer', ['designer']), ('buyer', ['buyer']), ('admin', ['admin'])]:
            password = secrets.token_urlsafe(24)
            account = LocalAccount(tenant_id=tenant, login='f1-'+label, roles=roles, password_hash=hash_password(password), active=True)
            db.add(account); db.flush()
            db.add(Employee(tenant_id=tenant, name='Тест F1 · '+label, subject='local:'+account.id, roles=roles, active=True))
            fixture['accounts'][label] = {'login': account.login, 'password': password}
        db.add(SKU(id='f1-demo', tenant_id=tenant, code='F1-DEMO', name='Тест F1 товар для сквозной проверки', category='Тест F1', stock=40, cost=10, price=100, status='active'))
        db.add(Supplier(id='f1-supplier', tenant_id=tenant, name='Тест F1 поставщик', country='RU', language='Русский', status='active', lead_days=7, moq=6, pack_size=6))
        db.add(SKUProcurementParameter(tenant_id=tenant, sku_id='f1-demo', supplier_id='f1-supplier', unit_price=10, production_days=2, delivery_days=5, moq=6, pack_units=6, shelf_life_days=180, safety_days=14, source_ref='Тест F1 условия', effective_on=today()))
        account = MarketplaceAccount(tenant_id=tenant, provider='wb', account_key='f1-fixture', label='Тест F1 WB', secret_ref='env:F1_UNUSED')
        db.add(account); db.flush()
        job = MarketplaceJob(tenant_id=tenant, account_id=account.id, stream_id='f1-fixture', kind='sales', since=today()-timedelta(days=29), until=today(), status='done', next_attempt_at=now())
        db.add(job); db.flush()
        db.add(MarketplaceOffer(tenant_id=tenant, account_id=account.id, external_sku='F1-DEMO', article='F1-DEMO', name='Тест F1', sku_id='f1-demo', unit_factor=1, confirmed_by='Тест F1', packaging='single'))
        for kind, category, amount, quantity in [('sales','sale',3000,30), ('stocks','quantity',None,0)]:
            db.add(MarketplaceFact(tenant_id=tenant, account_id=account.id, kind=kind, source_id=kind, external_sku='F1-DEMO', day=today(), category=category, amount=amount, quantity=quantity, raw={'fixture':'Тест F1'}, payload_hash='0'*64, job_id=job.id))
        for offset in range(30):
            db.add(SalesDay(tenant_id=tenant, sku_id='f1-demo', channel='wb', account=account.id, day=today()-timedelta(days=offset), stock=10, units=1, revenue=100))
        db.commit()
    fixture['rows'] = [{'warehouse': r['warehouse'], 'code': r['code'], 'name': r['name'], 'quantity': str(r['quantity'])} for r in stock_rows] + [{'warehouse': 'Тест F1', 'code': 'F1-DEMO', 'name': 'Тест F1', 'quantity': '40'}]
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
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13155, access_log=False, timeout_graceful_shutdown=3))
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
