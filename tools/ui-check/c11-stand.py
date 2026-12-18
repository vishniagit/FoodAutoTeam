"""Isolated C11 browser fixture. Only /tmp/codex-C11-* files and loopback HTTP."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import date
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=Path, required=True)
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-C11-'):
    raise SystemExit('Expected an owned /tmp/codex-C11-* directory')
directory.mkdir(exist_ok=True)
database = directory / 'stand.sqlite'
os.environ.update(DATABASE_URL='sqlite:///' + str(database), DEMO_ENABLED='false', AUTH_DEMO_ENABLED='false',
                  DEMO_MODE='false', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13188',
                  LOCAL_AUTH_ENABLED='true', AI_PROVIDER='none')
import httpx

def forbidden(*args, **kwargs):
    raise RuntimeError('External HTTP is disabled in the C11 fixture')

async def async_forbidden(*args, **kwargs):
    forbidden()

httpx.Client.send = forbidden
httpx.AsyncClient.send = async_forbidden
from apps.api.main import app
from apps.api.database import migrate
from apps.api.models import Task
from apps.api.workspace_models import Employee, Supplier
from apps.api.local_account_models import LocalAccount
from apps.api.opex_models import OpexEntry, CashCategory
from apps.api.custom_models import CustomField, CustomFieldValue
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import platform_snapshots
from sqlalchemy import create_engine, select, inspect
from sqlalchemy.orm import Session
from test_platform_api_core import populated

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
if not database.exists() or not inspect(engine).has_table('skus'):
    migrate(engine)
    populated.__wrapped__(engine)
    with Session(engine) as db:
        from apps.api.mp_action_models import MPAction
        for action in db.scalars(select(MPAction)):
            action.kind = "price"
        for short, role in [('head', 'head'), ('manager', 'marketplace_manager')]:
            db.add(LocalAccount(id='c11-' + short, tenant_id='pa1', login='c11-' + short, roles=[role],
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(id='c11-employee-' + short, tenant_id='pa1', subject='local:c11-' + short,
                            name='Проверка C11 ' + short, roles=[role], active=True))
        task = db.get(Task, 'task')
        task.assignee_id = 'c11-employee-manager'
        db.add(Supplier(id='c11-supplier', tenant_id='pa1', name='Поставщик C11', country='Россия', language='ru', lead_days=14, moq=10, pack_size=5))
        db.add(CashCategory(tenant_id='pa1', code='c11-category', name='Услуги C11', kind='opex', direction='out', pnl_code='other'))
        db.add(OpexEntry(id='c11-expense', tenant_id='pa1', day=date.today(), period=date.today().replace(day=1), amount=1250,
                         category='Услуги C11', category_code='c11-category', counterparty='Поставщик C11', created_by='local:c11-head'))
        for entity, identity in [('product','sku'),('task','task'),('supplier','c11-supplier'),('expense','c11-expense')]:
            field = CustomField(id='c11-field-'+entity, tenant_id='pa1', entity=entity, key='c11_'+entity, label='Проект C11',
                                type='text', options=[], required=False, position=0, active=True, version=1, created_by='local:c11-head')
            db.add(field)
            db.add(CustomFieldValue(tenant_id='pa1', entity=entity, field_id=field.id, object_id=identity, value='Запуск', version=1, updated_by='local:c11-head'))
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
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=13189,log_level='warning',access_log=False))
server.run()
