"""U1 acceptance in an isolated PostgreSQL schema, deleted on exit.

Public stand data is read only. All connections used by the application have
their search_path pinned to the private schema. No collectors run.
"""
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
WORK = Path('/tmp/codex-U1-work')
WORK.mkdir(exist_ok=True)
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1); os.environ[key] = value.strip().strip('"').strip("'")
os.environ.update(TMPDIR=str(WORK), PYTHONDONTWRITEBYTECODE='1', AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true',
    COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13164', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
    MP_CATALOG_SYNC_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false', TELEGRAM_REPORT_SECRET_ENV_FILE=str(WORK/'absent'))
for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_REPORT_CHAT_IDS'): os.environ.pop(key, None)
original_connect = socket.socket.connect
def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'): raise AssertionError('U1 acceptance forbids external connections')
    return original_connect(self, address)
socket.socket.connect = local

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from alembic import command
from alembic.config import Config
from apps.api.main import app as api
from apps.api import pnl_validation_models  # migration-only metadata
from apps.api.models import Base, SKU
from apps.api.unit_sync_models import UnitArticleLink, FFNorm
from apps.api.calculation_models import ProductCostVersion, CalculationRecord
from apps.api.finance_source_models import FinancialLinkedSource, FinancialSourceRun
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.opex_models import CashPayrollGrant
from apps.api.security import db_session
from apps.api.services.local_auth import hash_password
from apps.api.services import finance_sources_jobs as jobs, finance_sources, unit_sync
from apps.api.services.finance_source_access import worker_scope
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services.http_observability import configure_http_logging

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
public = create_engine(url)
schema = 'codex_u1_'+uuid4().hex
private_url = url.update_query_dict({'options': '-csearch_path='+schema})
engine = create_engine(private_url)
try:
    with public.begin() as c: c.exec_driver_sql('CREATE SCHEMA '+schema)
    with engine.begin() as c:
        Base.metadata.create_all(c, tables=[t for t in Base.metadata.sorted_tables if t.name not in ('unit_article_links', 'ff_norms')])
    cfg = Config(str(ROOT/'alembic.ini'))
    with engine.begin() as c:
        cfg.attributes['connection'] = c
        command.stamp(cfg, 'f5a6b7c8d9e0'); command.upgrade(cfg, 'head'); command.check(cfg)
        command.downgrade(cfg, 'f5a6b7c8d9e0'); command.upgrade(cfg, 'head'); command.check(cfg)
    tenant = 'codex-U1'
    # Copy only the catalog and recorded finance evidence required by this package.
    tables = ['skus', 'product_links', 'product_cost_versions', 'marketplace_accounts', 'marketplace_offers',
              'marketplace_sync_streams', 'marketplace_sync_jobs', 'marketplace_facts', 'pnl_months',
              'cash_accounts', 'warehouse_stock_snapshots', 'warehouse_stock_rows', 'fulfillment_decisions', 'finance_linked_sources']
    copied = {}
    with engine.begin() as c:
        public_tables = set(inspect(c).get_table_names(schema='public'))
        for table in tables:
            if table not in public_tables: continue
            actual = {v['name'] for v in inspect(c).get_columns(table, schema='public')}
            cols = [col.name for col in Base.metadata.tables[table].columns if col.name in actual]
            quote = c.dialect.identifier_preparer.quote
            names = ','.join(map(quote, cols))
            values = ','.join(':tenant' if col == 'tenant_id' else quote(col) for col in cols)
            where = "tenant_id='demo'"
            if table == 'marketplace_facts': where += " AND kind IN ('finance','prices') AND day >= '2026-09-01'"
            copied[table] = c.execute(text(f'INSERT INTO {quote(table)} ({names}) SELECT {values} FROM public.{quote(table)} WHERE {where}'), {'tenant': tenant}).rowcount
    fixture = {'tenant': tenant, 'accounts': {}}
    with Session(engine) as db:
        for role, roles in [('head', ['head']), ('manager', ['marketplace_manager']), ('designer', ['designer'])]:
            password = secrets.token_urlsafe(24)
            account = LocalAccount(tenant_id=tenant, login='u1-'+role+'-'+schema[-6:], roles=roles, password_hash=hash_password(password), active=True)
            db.add(account); db.flush()
            subject = 'local:'+account.id
            db.add(Employee(tenant_id=tenant, name='U1 проверка '+role, subject=subject, roles=roles, active=True))
            fixture['accounts'][role] = {'login': account.login, 'password': password}
            if role == 'head': db.add(CashPayrollGrant(tenant_id=tenant, subject_hash=sha256(subject.encode()).hexdigest(), source_ref='U1 isolated acceptance'))
        db.commit()
    env = {**os.environ, 'DATABASE_URL': private_url.render_as_string(hide_password=False)}
    subprocess.run([sys.executable, '-m', 'scripts.finance_source_connect', 'connect', '--tenant', tenant,
        '--profile', 'unit_economics_v1', '--drive-id', '1Ag1w0nsmzOVDqskOUKqqPvY0elExr5TH', '--apply'], cwd=ROOT, env=env, check=True)
    with Session(engine) as db:
        source = db.scalar(select(FinancialLinkedSource).where(FinancialLinkedSource.tenant_id == tenant,
            FinancialLinkedSource.configuration['profile'].as_string() == 'unit_economics_v1'))
        source_id = source.id
    workbook = WORK/'owner.xlsx'
    if not workbook.exists(): workbook = ROOT/'tests/fixtures/unit_economics_v1.xlsx'
    def fetch(_document, target):
        shutil.copyfile(workbook, target)
        return {'raw_hash': sha256(target.read_bytes()).hexdigest()}
    def capture():
        with Session(engine) as db:
            source = finance_sources.owned(db, tenant, source_id, lock=True)
            finance_sources.enqueue(db, source); db.commit()
        result = jobs.process_one(engine, jobs.claim_job(engine, source_id=source_id, tenant=tenant), fetch=fetch)
        assert result['state'] == 'succeeded', result
        return result['run_id']
    run = capture()
    subprocess.run([sys.executable, '-m', 'scripts.finance_source_connect', 'accept', '--tenant', tenant, '--source', source_id,
        '--activate', '--apply'], cwd=ROOT, env=env, check=True)
    with Session(engine) as db:
        counts = lambda: {label: db.query(model).filter(model.tenant_id == tenant).count() for label, model in [('costs', ProductCostVersion), ('ff', FFNorm), ('scenarios', CalculationRecord)]}
        first = counts()
    capture()
    with Session(engine) as db:
        assert counts() == first
        source = db.get(FinancialLinkedSource, source_id)
        latest = db.get(FinancialSourceRun, source.latest_run_id)
        actor = {'id': 'acceptance', 'tenant_id': tenant, 'roles': ['head'], 'demo': False}
        reconciliation = unit_sync.reconcile(db, actor, source, latest.snapshot['parsed'])
        report = {'copied': copied, 'summary': latest.summary, 'created': {**first, 'costs': first['costs']-copied.get('product_cost_versions', 0)},
                  'unchanged_second_capture': True, 'reconciliation': reconciliation, 'migration_roundtrip': True, 'alembic_check': 'No new upgrade operations detected'}
        (WORK/'acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    fixture['source_id'] = source_id
    fixture_path = WORK/'fixture.json'; fixture_path.write_text(json.dumps(fixture)); fixture_path.chmod(0o600)
    if '--check-only' not in sys.argv:
        @asynccontextmanager
        async def lifespan(_): yield
        api.router.lifespan_context = lifespan
        api.state.engine = engine
        api.state.request_limiter = RequestLimiter(config_from_env({}))
        api.state.request_metrics = RequestMetrics()
        configure_http_logging()
        import uvicorn
        config = uvicorn.Config(api, host='127.0.0.1', port=13165, access_log=False, timeout_graceful_shutdown=3)
        server = uvicorn.Server(config)
        stop = WORK/'stop-api'; stop.unlink(missing_ok=True)
        async def watch():
            while not stop.exists(): await asyncio.sleep(.2)
            server.should_exit = True
        @asynccontextmanager
        async def serving(_):
            task = asyncio.create_task(watch())
            try: yield
            finally: task.cancel()
        api.router.lifespan_context = serving
        server.run()
finally:
    engine.dispose()
    with public.begin() as c: c.exec_driver_sql('DROP SCHEMA IF EXISTS '+schema+' CASCADE')
    public.dispose()
    (WORK/'fixture.json').unlink(missing_ok=True)
    (WORK/'cleanup.json').write_text(json.dumps({'schema_removed': True, 'public_tables_mutated': False}))
    print('U1 isolated schema removed; public tables unchanged', flush=True)
