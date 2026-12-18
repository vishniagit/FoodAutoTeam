"""M19 local SQLite fixture with no outbound connections."""
import asyncio
import os
import socket
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
directory = Path(os.environ['TMPDIR']).resolve()
assert directory.parent == Path('/tmp') and directory.name.startswith('codex-M19-')
host = os.environ.get('M19_HOST', '127.0.0.1')
assert host in ('127.0.0.1', '127.0.0.2')
origin = f'http://{host}:13208'
os.environ.update(DATABASE_URL=f'sqlite:///{directory}/marketing.sqlite', PLATFORM_MODE='true', DEMO_MODE='false',
                  AUTO_MIGRATE='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false',
                  WEB_ORIGIN=origin, PUBLIC_SHORT_BASE_URL=origin,
                  AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false', MARKETPLACE_TENANT_ID='pa1',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', WB_ACCOUNT_ID='one', OZON_ACCOUNT_ID='one')


def forbidden(*args, **kwargs):
    raise AssertionError('M19 fixture cannot connect to external services')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from apps.api.main import app as api
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.marketing_models import MarketingCreator, MarketingPlacement
from apps.api.opex_models import OpexEntry
from apps.api.mp_action_models import MPAction
from apps.api.platform_main import create_app
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import marketing_links, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_platform_api_core import populated

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
if not inspect(engine).has_table('marketing_creators'):
    migrate(engine)
    populated.__wrapped__(engine)
    today = marketing_links.today()
    with Session(engine) as db:
        for action in db.scalars(select(MPAction)):
            action.kind = "price"
        for role, base, name in [('head', 'head', 'Руководитель'), ('manager', 'product_manager', 'Менеджер')]:
            identity = 'm19-'+role
            db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=[base],
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
            db.add(Employee(tenant_id='pa1', subject='local:'+identity, name=name, roles=[base]))
        db.add(MarketingCreator(id='seed-creator', tenant_id='pa1', name='Вкусный канал', platform='telegram',
                                aliases=['ИП Ежик']))
        db.flush()
        db.add(MarketingPlacement(id='seed-placement', tenant_id='pa1', creator_id='seed-creator',
                                  title='Выход в кулинарном канале', format='video', planned_on=today,
                                  status='agreed', planned_cost=1200, created_by='local:m19-head'))
        db.add_all([
            OpexEntry(id='market-payment', tenant_id='pa1', day=today, amount=1200, category='Реклама',
                      category_code='ads', counterparty='ИП «Ёжик»', created_by='fixture'),
            OpexEntry(id='historical-payment', tenant_id='pa1', day=today.replace(month=2, day=1), amount=2400,
                      category='Реклама', category_code='ads', counterparty='Рецепты на неделю', created_by='fixture'),
        ])
        db.commit()


snapshot_lock = asyncio.Lock()


async def refresh_snapshots():
    async with snapshot_lock:
        with Session(engine) as db:
            pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(
                PlatformReadSnapshot.requested_at.is_not(None)))]
        for key in pending:
            await asyncio.to_thread(platform_snapshots.refresh, engine, key)


class FinishProjection:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        if scope['type'] != 'http' or scope.get('method') != 'GET' or path.endswith('/v3/events'):
            return await self.app(scope, receive, send)
        messages = []

        async def capture(message):
            messages.append(message)

        await self.app(scope, receive, capture)
        for _ in range(5):
            if not messages or messages[0].get('status') != 503 or (b'retry-after', b'2') not in messages[0].get('headers', []):
                break
            await refresh_snapshots()
            messages.clear()
            first = True

            async def empty_receive():
                nonlocal first
                if first:
                    first = False
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                await asyncio.Future()

            await self.app(dict(scope), empty_receive, capture)
        for message in messages:
            await send(message)


@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    async def stop_when_requested():
        while not (directory/'stop').exists():
            await asyncio.sleep(.2)
        server.should_exit = True

    monitor = asyncio.create_task(stop_when_requested())
    try:
        yield
    finally:
        monitor.cancel()
        try:
            await monitor
        except asyncio.CancelledError:
            pass
        engine.dispose()


api.add_middleware(FinishProjection)
api.router.lifespan_context = lifespan
platform = create_app()


async def app(scope, receive, send):
    # Vite strips /api from private calls on the development server.
    if scope['type'] == 'http' and not scope['path'].startswith(('/api/', '/go/')):
        scope = {**scope, 'path': '/api'+scope['path'], 'raw_path': b'/api'+scope['raw_path']}
    await platform(scope, receive, send)


if __name__ == '__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=13209, access_log=False, timeout_graceful_shutdown=3))
    server.run()
