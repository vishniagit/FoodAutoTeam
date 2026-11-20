"""DD2a visual stand. Seed the real API with synthetic SQLite data and block outbound I/O."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('directory', type=Path)
parser.add_argument('--host', choices=['127.0.0.1', '127.0.0.2'], default='127.0.0.1')
parser.add_argument('--seed-only', action='store_true')
options = parser.parse_args()
directory = options.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-DD2a-'):
    raise SystemExit('Use a fresh /tmp/codex-DD2a-* directory')
directory.mkdir(exist_ok=True)
if (directory / 'stand.sqlite').exists():
    raise SystemExit('Use a fresh directory')
url = f'sqlite:///{directory / "stand.sqlite"}'
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
    LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13242',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
    MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'), MARKETPLACE_REPORTS_DATABASE_URL=url,
    TELEGRAM_REPORT_MENU_ENABLED='false')
for key in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN'):
    os.environ.pop(key, None)


def forbidden(*_args, **_kwargs):
    raise RuntimeError('Outbound network access is disabled on the DD2a stand')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session
import uvicorn

from apps.api.ai_job_models import IdeaResearchRun
from apps.api.committee_launch_models import LaunchExpense
from apps.api.database import migrate
from apps.api.domains.platform_v3.assortment_committee import router as committee_router
from apps.api.domains.platform_v3.new_products import router as products_router
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceStream
from apps.api.models import SKU, now
from apps.api.mp_action_models import MPAction
from apps.api.opex_models import OpexEntry
from apps.api.platform_models import PlatformUserPrefs
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.security import actor
from apps.api.services import insights_v3, platform_snapshots, product_economics
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from supplier_selection_fixture import seed_selection
import test_assortment_committee_ideas as committee
from test_assortment_committee_launch import introduced, set_estimate
from test_platform_api_core import populated
from test_platform_v3_dd2a import advertising_fixture, cash_fixture, unit_fixture, warehouse_fixture

TENANT = 'pa1'
engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
populated.__wrapped__(engine)
roles = {'chair': 'head', 'manager': 'manager', 'buyer': 'buyer'}
subjects = {key: 'local:dd2a-' + roles.get(key, key) for key in committee.STAFF}
with Session(engine) as db, db.begin():
    db.execute(update(MPAction).where(MPAction.tenant_id == TENANT, MPAction.kind == "price_update").values(kind="price"))
    for key, grants in committee.STAFF.items():
        subject = subjects[key]
        login = subject.removeprefix('local:')
        db.add(Employee(id=key, subject=subject, tenant_id=TENANT, roles=grants, name=committee.TITLES[key]))
        if key in roles:
            db.add(LocalAccount(id=login, tenant_id=TENANT, login=login, roles=grants, active=True,
                password_hash=hash_password('DD2a-local-fixture')))
            db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject,
                prefs={'theme': 'light', 'reduced_motion': True, 'onboarding': {'dismissed': True}}))
    warehouse_fixture(db)
    cash_fixture(db)
    advertising_fixture(db)
    sku = db.get(SKU, 'sku')
    sku.name = 'Овсяные батончики с яблоком и корицей в семейной упаковке для ежедневных завтраков'
    db.add(MarketplaceStream(tenant_id=TENANT, account_id='wb', kind='stocks', enabled=True,
        interval_minutes=60, last_success_at=now()-timedelta(days=7)))
    for provider in ('wb', 'ozon', 'ym'):
        db.add(MarketplaceFact(id='zero-' + provider, source_id='zero', tenant_id=TENANT, account_id=provider,
            kind='stocks', category='quantity' if provider == 'wb' else 'available_stock_count',
            external_sku='2', day=now().date(), quantity=0, raw={}, payload_hash='z'*64, job_id='fixture'))
    db.add(OpexEntry(tenant_id=TENANT, day=date(2026, 11, 10), category='Реклама', category_code='ads',
        amount=Decimal('3000.30'), created_by='fixture', note='Оплата ноябрьского размещения'))


def seed_report(db_engine, idea_id, version, *, report=None, status='done'):
    with Session(db_engine) as db, db.begin():
        row = IdeaResearchRun(tenant_id=TENANT, idea_id=idea_id, idea_version=version,
            job_id=str(uuid4()), requested_by=subjects['author'], finance=True, finance_numbers=['42.29'],
            snapshot={}, report=report or committee.REPORT, status=status, sources=[], finished_at=now())
        db.add(row)
        db.flush()
        return row.id


committee.seed_report = seed_report
seed_api = FastAPI()
seed_api.state.engine = engine
seed_api.include_router(committee_router, prefix='/v3')
seed_api.include_router(products_router, prefix='/v3')


def seed_actor(request: Request):
    key = request.headers['test-person']
    return {'id': subjects[key], 'roles': committee.STAFF[key], 'tenant_id': TENANT, 'demo': False}


seed_api.dependency_overrides[actor] = seed_actor
with TestClient(seed_api) as client:
    _, _, item_path, plan_path = introduced(client)
    plan = set_estimate(client, plan_path, batch='100')
    plan = committee.send(client, plan_path + '/estimate/confirm', committee.ticket(plan['version']), 'finance')

head = {"id": subjects["chair"], "roles": committee.STAFF["chair"], "tenant_id": TENANT, "demo": False}
with Session(engine) as db, db.begin():
    for identity, article, amount in [('dd2-budget-high', 'batch', '135.20'),
                                       ('dd2-budget-warning', 'samples', '90.00')]:
        db.add(OpexEntry(id=identity, tenant_id=TENANT, day=now().date(), category='Запуск',
            amount=Decimal(amount), created_by=head['id']))
        db.flush()
        db.add(LaunchExpense(tenant_id=TENANT, plan_id=plan['id'], source_id=identity, article=article))
    idea, _ = seed_selection(db, head, 'dd2a-quotes')
    quote_idea = idea.id
    db.get(SKU, 'empty').name = 'Товар без продаж, фотографии и состава'
    unit_fixture(db)
    product = product_economics.sources(db, head, '2026-10')
    row = next(row for row in product['items'] if row['offer_id'] == 'offer-wb')
    row.update(price='50.00', unit_cost='40.00', expenses='20.00', profit='-10.00', margin='-20.00', actions=[])
    params = {'month': '2026-10'}
    pk, access = platform_snapshots.identity(db, head, 'product_economics', params)
    db.add(PlatformReadSnapshot(tenant_id=pk[0], kind=pk[1], key=pk[2], subject=head['id'], access_key=access,
        params=params, payload=product, computed_at=now(), watermark=platform_snapshots.watermark(db, TENANT, 'product_economics')))

for key in roles:
    with Session(engine) as db:
        who = platform_snapshots.current_actor(db, subjects[key], TENANT)
        params = insights_v3.parameters(db, who)
    analysis_options = {name: params[name] for name in ('since', 'until', 'provider')}
    for kind, arguments in [('insights', params), ('insight_analyses', {**analysis_options, 'threshold': 90})]:
        pk = platform_snapshots.enqueue(engine, who, kind, arguments)
        platform_snapshots.refresh(engine, pk)
        with Session(engine) as db:
            if db.get(PlatformReadSnapshot, pk).payload is None:
                raise RuntimeError(f'Could not warm {kind} for {key}')

(directory / 'routes.json').write_text(json.dumps({'item': item_path.rsplit('/', 1)[-1],
    'plan': plan['id'], 'quote': quote_idea}), encoding='utf-8')
if options.seed_only:
    engine.dispose()
    sys.exit(0)


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    try:
        yield
    finally:
        engine.dispose()


server = uvicorn.Server(uvicorn.Config(app, host=options.host, port=13243, log_level='warning', access_log=False))


async def stop_on_request():
    while not (directory / 'stop-api').exists():
        await asyncio.sleep(0.5)
    server.should_exit = True


@asynccontextmanager
async def controlled_lifespan(api):
    async with lifespan(api):
        watcher = asyncio.create_task(stop_on_request())
        try:
            yield
        finally:
            watcher.cancel()


app.router.lifespan_context = controlled_lifespan
server.run()
