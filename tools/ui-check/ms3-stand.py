"""Synthetic SQLite stand for MS3. The API only binds to loopback."""
import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
import os
from pathlib import Path
import socket
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-MS3-'):
    raise SystemExit('Use a /tmp/codex-MS3-* directory')
directory.mkdir(exist_ok=True)
url = 'sqlite:///' + str(directory / 'stand.sqlite')
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13250',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
                  MARKETPLACE_TENANT_ID='ms3-on', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false',
                  WB_ACCOUNT_ID='fixture-wb')
for name in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN',
             'OZON_PERFORMANCE_CLIENT_ID', 'OZON_PERFORMANCE_CLIENT_SECRET'):
    os.environ.pop(name, None)


def no_outbound(*args, **kwargs):
    raise RuntimeError('MS3 fixture: outbound connections are prohibited')


socket.socket.connect = no_outbound
socket.create_connection = no_outbound

import uvicorn
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from apps.api.models import SKU
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services import insights_v3, marketplace_work, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_ads_search_ms3 import DAY, FIXTURE, OLD, seed, seed_sync

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
identities = (
    ('head', 'head', 'Руководитель', 'ms3-on'),
    ('manager', 'marketplace_manager', 'Менеджер', 'ms3-on'),
    ('empty', 'head', 'Руководитель', 'ms3-empty'),
)
with Session(engine) as db, db.begin():
    wb, ozon = seed(db, tenant='ms3-on')
    marketplace_work.ensure_accounts(db, 'ms3-empty')
    from_day, to_day = OLD - timedelta(days=7), DAY - timedelta(days=7)
    prior_ozon = {**FIXTURE['daily']['rows'][0], 'date': str(to_day), 'expense': '40.06', 'orders': '1'}
    seed_sync(db, db.get(MarketplaceAccount, ozon), 'ozon_ads_daily', [prior_ozon], {'ids': [910]}, since=from_day, until=to_day)
    prior_wb = [{'advertId': 81, 'days': [{'date': str(to_day), 'apps': [{'nms': [
        {'nmId': 123, 'views': 150, 'clicks': 15, 'orders': 2, 'sum': '250.00', 'sum_price': '600.00'},
    ]}]}]}]
    seed_sync(db, db.get(MarketplaceAccount, wb), 'ads', prior_wb, {'ids': [81]}, since=from_day, until=to_day)
    db.add(SKU(id='ms3-marmalade', tenant_id='ms3-on', code='MAR-123', name='Фруктовый мармелад без сахара',
               category='Мармелад', status='active', price=100, cost=50, stock=10))
    offer = db.scalar(select(MarketplaceOffer).where(MarketplaceOffer.tenant_id == 'ms3-on',
        MarketplaceOffer.account_id == wb, MarketplaceOffer.external_sku == '123'))
    offer.sku_id = 'ms3-marmalade'
    offer.unit_factor, offer.confirmed_by = 1, 'local:ms3-head'
    for login, role, name, tenant in identities:
        identity = 'ms3-' + login
        subject = 'local:' + identity
        db.add(LocalAccount(id=identity, tenant_id=tenant, login=identity,
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), roles=[role], active=True))
        db.add(Employee(tenant_id=tenant, subject=subject, name=name, roles=[role], active=True))
        db.add(PlatformUserPrefs(tenant_id=tenant, subject=subject,
            prefs={'theme': 'light', 'reduced_motion': True, 'onboarding': {'dismissed': True}}))


for login, _, _, tenant in identities:
    with Session(engine) as db:
        actor = platform_snapshots.current_actor(db, 'local:ms3-' + login, tenant)
        params = insights_v3.parameters(db, actor)
    analyses = {key: params[key] for key in ('since', 'until', 'provider')} | {'threshold': 90}
    for kind, arguments in (('insights', params), ('insight_analyses', analyses)):
        platform_snapshots.refresh(engine, platform_snapshots.enqueue(engine, actor, kind, arguments))


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    try:
        yield
    finally:
        engine.dispose()


async def serve():
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13251, log_level='warning', access_log=False))

    async def watch():
        while not (directory / 'stop').exists():
            await asyncio.sleep(0.2)
        server.should_exit = True

    task = asyncio.create_task(watch())
    try:
        await server.serve()
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app.router.lifespan_context = lifespan
if '--seed-only' not in sys.argv:
    asyncio.run(serve())
