"""G12 isolated SQLite fixture; external sockets, HTTP and subprocesses forbidden."""
import argparse
import asyncio
import base64
from contextlib import asynccontextmanager
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=Path, required=True)
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-G12-'):
    raise SystemExit('Expected /tmp/codex-G12-*')
directory.mkdir(exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///' + str(directory / 'stand.sqlite'), PLATFORM_MODE='true', AUTO_MIGRATE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false', DEMO_MODE='false',
    DEMO_ENABLED='false', AUTH_DEMO_ENABLED='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false',
    WEB_ORIGIN='http://127.0.0.1:13194', MARKETPLACE_TENANT_ID='pa1', AI_PROVIDER='none',
    PACKAGING_CODEX_TENANT_ID='pa1', PACKAGING_CODEX_DIR=str(directory/'requests'), PACKAGING_CODEX_TMPDIR=str(directory/'runner-tmp'))
import httpx
from fastapi import HTTPException


def forbidden(*args, **kwargs):
    raise RuntimeError('External I/O is forbidden in the G12 fixture')


async def async_forbidden(*args, **kwargs):
    forbidden()


socket.socket.connect = forbidden
socket.create_connection = forbidden
httpx.Client.send = forbidden
httpx.AsyncClient.send = async_forbidden
subprocess.Popen = forbidden
asyncio.create_subprocess_exec = async_forbidden
asyncio.create_subprocess_shell = async_forbidden
from apps.api.main import app
from apps.api.database import migrate
from apps.api.models import SKU
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services import platform_snapshots, codex_runner
from apps.api.services.platform_editor import make_asset
from apps.api.services.audit import log
from sqlalchemy import create_engine, select, inspect
from sqlalchemy.orm import Session
from PIL import Image, ImageDraw
from test_platform_api_core import populated

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
output = io.BytesIO()
canvas = Image.new('RGB', (1200, 1500), 'ivory')
draw = ImageDraw.Draw(canvas)
draw.rounded_rectangle((300, 220, 900, 1250), radius=80, fill='seagreen')
draw.rectangle((340, 600, 860, 880), fill='white')
canvas.save(output, format='PNG')
image = output.getvalue()
png = 'data:image/png;base64,' + base64.b64encode(image).decode()
if not inspect(engine).has_table('skus'):
    migrate(engine)
    populated.__wrapped__(engine)
    with Session(engine) as db:
        for role in ('head', 'designer', 'manager'):
            roles = ['marketplace_manager' if role == 'manager' else role]
            db.add(LocalAccount(id='g12-'+role, tenant_id='pa1', login='g12-'+role, roles=roles,
                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(id='g12-employee-'+role, tenant_id='pa1', subject='local:g12-'+role,
                name='Проверка G12 '+role, roles=roles, active=True))
        db.get(SKU, 'sku').brand = 'SLIM TEAM'
        user = {'id': 'local:g12-designer', 'tenant_id': 'pa1', 'roles': ['designer'], 'demo': False}
        asset, _, _ = make_asset(db, user, 'sku', 'Исходное фото G12', 'Синтетическая фикстура SlimTeam', png)
        log(db, user, 'editor.asset_created', {'asset_id': asset.id, 'sku_id': 'sku'})
        db.commit()

# Match the current facade enum; populated() also serves older API tests.
from apps.api.mp_action_models import MPAction
with Session(engine) as db:
    for action in db.scalars(select(MPAction)): action.kind = 'price'
    db.commit()

snapshot_lock = asyncio.Lock()


async def refresh_snapshots():
    async with snapshot_lock:
        with Session(engine) as db:
            refresh = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None)))]
        for key in refresh:
            try: await asyncio.to_thread(platform_snapshots.refresh, engine, key)
            except HTTPException as error:
                if error.status_code != 503: raise


class FinishProjection:
    """Finish fixture projections before returning a synthetic cold-start read."""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET' or scope.get('path') == '/v3/events':
            return await self.app(scope, receive, send)
        messages = []
        async def capture(message): messages.append(message)
        await self.app(scope, receive, capture)
        for _ in range(8):
            if not messages or messages[0].get('status') != 503 or (b'retry-after', b'2') not in messages[0].get('headers', []): break
            await refresh_snapshots()
            consumed = False
            async def empty_receive():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                await asyncio.Future()
            messages = []
            await self.app(dict(scope), empty_receive, capture)
        for message in messages: await send(message)


app.add_middleware(FinishProjection)

pending = []
codex_runner.enabled = lambda: not (directory/'runner-off').exists()


def start(tenant, identity, user):
    current = codex_runner.state(tenant, identity)
    if current and current['state'] in ('queued', 'running', 'done'): return current
    codex_runner.write_run(tenant, identity, {'state': 'queued', 'pid': os.getpid(), 'started_at': time.time(),
        'user': {key: user[key] for key in ('id', 'tenant_id', 'roles', 'demo') if key in user}})
    pending.append((tenant, identity))
    return codex_runner.state(tenant, identity)


def generate(value, refs, work):
    if value['input']['mode'] == 'refine':
        assert refs, 'Edit must deliver source bytes to the existing runner'
    time.sleep(.25)
    return [image]


codex_runner.start = start
codex_runner.generate = generate


@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    async def loop():
        while not (directory/'stop').exists():
            await refresh_snapshots()
            if pending:
                await asyncio.to_thread(codex_runner.main, *pending.pop(0))
            await asyncio.sleep(.1)
        server.should_exit = True
    task = asyncio.create_task(loop())
    try: yield
    finally:
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass
        engine.dispose()


app.router.lifespan_context = lifespan
import uvicorn
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13195, log_level='warning', access_log=False))
server.run()
