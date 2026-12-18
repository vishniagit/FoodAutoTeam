"""Isolated D11 browser fixture. Only /tmp/codex-D11-* files and loopback HTTP."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import date
from hashlib import sha256
import os
from pathlib import Path
import sys
import socket
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=Path, required=True)
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-D11-'):
    raise SystemExit('Expected an owned /tmp/codex-D11-* directory')
directory.mkdir(exist_ok=True)
database = directory / 'stand.sqlite'
os.environ.update(PLATFORM_MODE='true', AUTO_MIGRATE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MARKETPLACE_TENANT_ID='pa1', TELEGRAM_REPORT_MENU_ENABLED='false', DATABASE_URL='sqlite:///' + str(database), DEMO_ENABLED='false', AUTH_DEMO_ENABLED='false',
                  DEMO_MODE='false', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13186',
                  LOCAL_AUTH_ENABLED='true', AI_PROVIDER='none')
import httpx

def forbidden(*args, **kwargs):
    raise RuntimeError('External HTTP is disabled in the D11 fixture')

async def async_forbidden(*args, **kwargs):
    forbidden()

socket.socket.connect = forbidden
socket.create_connection = forbidden
httpx.Client.send = forbidden
httpx.AsyncClient.send = async_forbidden
from apps.api.main import app
from apps.api.database import migrate
from apps.api.models import Task
from apps.api.workspace_models import Employee, Supplier
from apps.api.local_account_models import LocalAccount
from apps.api.opex_models import OpexEntry, CashCategory, CashPayrollGrant
from apps.api.custom_models import CustomField, CustomFieldValue
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import platform_snapshots
from sqlalchemy import create_engine, select, inspect
from sqlalchemy.orm import Session
from test_platform_api_core import populated


class FinishLocalProjection:
    """Buffer only finite fixture GETs; replay a queued read with a fresh receive."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET' or scope.get('path') == '/v3/events':
            return await self.app(scope, receive, send)
        messages = []
        async def capture(message):
            messages.append(message)
        await self.app(scope, receive, capture)
        for attempt in range(10):
            start = messages[0]
            if start.get('status') != 503 or (b'retry-after', b'2') not in start.get('headers', []):
                break
            with Session(engine) as db:
                pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(
                    select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None)))]
            for key in pending:
                await asyncio.to_thread(platform_snapshots.refresh, engine, key)
            await asyncio.sleep(.1)
            consumed = False
            async def empty_receive():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                await asyncio.Future()
            messages = []
            await self.app(dict(scope), empty_receive, capture)
        for message in messages:
            await send(message)


app.add_middleware(FinishLocalProjection)

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
if not database.exists() or not inspect(engine).has_table('skus'):
    migrate(engine)
    populated.__wrapped__(engine)
    with Session(engine) as db:
        from apps.api.mp_action_models import MPAction
        for action in db.scalars(select(MPAction)):
            action.kind = "price"
        for short, role in [('head', 'head'), ('manager', 'marketplace_manager')]:
            db.add(LocalAccount(id='d11-' + short, tenant_id='pa1', login='d11-' + short, roles=[role],
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(id='d11-employee-' + short, tenant_id='pa1', subject='local:d11-' + short,
                            name='Проверка D11 ' + short, roles=[role], active=True))
        task = db.get(Task, 'task')
        task.assignee_id = 'd11-employee-manager'
        db.add(Supplier(id='d11-supplier', tenant_id='pa1', name='Поставщик D11', country='Россия', language='ru', lead_days=14, moq=10, pack_size=5))
        db.add(CashCategory(tenant_id='pa1', code='d11-category', name='Услуги D11', kind='opex', direction='out', pnl_code='other'))
        db.add(OpexEntry(id='d11-expense', tenant_id='pa1', day=date.today(), period=date.today().replace(day=1), amount=1250,
                         category='Услуги D11', category_code='d11-category', counterparty='Поставщик D11', created_by='local:d11-head'))
        for entity, identity in [('product','sku'),('task','task'),('supplier','d11-supplier'),('expense','d11-expense')]:
            field = CustomField(id='d11-field-'+entity, tenant_id='pa1', entity=entity, key='d11_'+entity, label='Проект D11',
                                type='text', options=[], required=False, position=0, active=True, version=1, created_by='local:d11-head')
            db.add(field)
            db.add(CustomFieldValue(tenant_id='pa1', entity=entity, field_id=field.id, object_id=identity, value='Запуск', version=1, updated_by='local:d11-head'))
        db.commit()

# Independent head identities keep parallel read-only checks from revoking each
# other's sessions. Each has the same explicit synthetic financial grant.
with Session(engine) as db:
    for suffix in ('shots', 'controls'):
        identity = 'd11-' + suffix
        if not db.get(LocalAccount, identity):
            db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=['head'],
                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(id='d11-employee-' + suffix, tenant_id='pa1', subject='local:' + identity,
                name='Проверка D11 ' + suffix, roles=['head'], active=True))
    for suffix in ('head', 'shots', 'controls'):
        identity = 'd11-' + suffix
        if not db.get(CashPayrollGrant, identity + '-payroll'):
            db.add(CashPayrollGrant(id=identity + '-payroll', tenant_id='pa1',
                subject_hash=sha256(('local:' + identity).encode()).hexdigest(), source_ref='D11 synthetic visual fixture'))
    db.commit()

@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    async def refresh():
        while True:
            if (directory / 'stop').exists():
                server.should_exit = True
                return
            with Session(engine) as db:
                pending = [(r.tenant_id,r.kind,r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None)))]
            for key in pending:
                try:
                    await asyncio.to_thread(platform_snapshots.refresh,engine,key)
                except Exception as error:
                    print('Fixture snapshot:',type(error).__name__,flush=True)
            await asyncio.sleep(.2)
    task=asyncio.create_task(refresh())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        engine.dispose()

app.router.lifespan_context=lifespan
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=13187,log_level='warning',access_log=False))
server.run()
