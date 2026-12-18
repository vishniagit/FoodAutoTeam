"""Offline fixtures for the FF23 browser sweep on Vite 13216 / API 13217."""
import argparse
import asyncio
import hashlib
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=Path, required=True)
directory = parser.parse_args().directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-FF23-'):
    raise SystemExit('Use an owned /tmp/codex-FF23-* directory')
directory.mkdir(exist_ok=True)
database = directory / 'stand.sqlite'
os.environ.update(DATABASE_URL='sqlite:///' + str(database), DEMO_MODE='false', PLATFORM_MODE='true',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13216',
                  AI_PROVIDER='none', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')

import httpx
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
import uvicorn

from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.models import now
from apps.api.mp_action_models import MPAction
from apps.api.opex_models import CashPayrollGrant
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import onec_attempts, onec_stock, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.shipment_models import ShipmentPlan
from apps.api.warehouse_stock_models import IntegrationKey
from apps.api.workspace_models import Employee, Supplier
from test_platform_api_core import populated


def offline(*_args, **_kwargs):
    raise RuntimeError('Outbound HTTP is disabled in the FF23 fixture')


async def offline_async(*args, **kwargs):
    offline(*args, **kwargs)


httpx.Client.send = offline
httpx.AsyncClient.send = offline_async
engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})


def seed():
    populated.__wrapped__(engine)
    timestamp = now() - timedelta(days=3)
    as_of = timestamp.astimezone(onec_stock.MSK).date()
    warehouse = 'Основной склад'
    with Session(engine) as db:
        for action in db.scalars(select(MPAction)):
            action.kind = 'price'
        for short, role in [('head', 'head'), ('manager', 'marketplace_manager')]:
            account = 'ff23-' + short
            db.add(LocalAccount(id=account, tenant_id='pa1', login=account, roles=[role],
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(tenant_id='pa1', subject='local:' + account, name='Проверка ' + short,
                            roles=[role], active=True))
            if role == 'head':
                db.add(CashPayrollGrant(tenant_id='pa1', subject_hash=hashlib.sha256(('local:' + account).encode()).hexdigest(),
                                        source_ref='FF23 synthetic fixture'))
        db.add(Supplier(id='ff23-supplier', tenant_id='pa1', name='Поставщик', country='Россия',
                        language='ru', lead_days=14, moq=10, pack_size=5))
        key = 'onec_ff23_fixture_only'
        credential = IntegrationKey(tenant_id='pa1', system=onec_attempts.SYSTEM,
            key_hash=hashlib.sha256(key.encode()).hexdigest(), prefix=key[:10], created_by='ff23-head',
            created_at=timestamp-timedelta(days=5), last_used_at=timestamp)
        db.add(credential)
        context = {'tenant_id': 'pa1', 'id': 'integration:onec'}
        onec_stock.load(db, context, onec_stock.normalized([
            {'warehouse': warehouse, 'code': 'sku', 'name': 'Гранола', 'quantity': 120},
            {'warehouse': warehouse, 'code': 'FF23-NEW', 'name': 'Новый артикул', 'quantity': 7},
            {'warehouse': 'Резервный склад', 'code': 'empty', 'name': 'Хлебцы', 'quantity': 5},
        ]), as_of, source='integration', dry_run=False)
        onec_stock.latest(db, 'pa1').created_at = timestamp
        limits = onec_stock.monitor_settings(db, 'pa1', create=True)
        limits.last_received_at, limits.notification_role = timestamp, 'head'
        onec_attempts.record(db, credential, 200, 'received_with_warnings', 'Снимок получен с предупреждениями',
                             size_bytes=320, row_count=3, as_of=as_of)
        onec_attempts.record(db, credential, 422, 'invalid_fields', 'Строка 2: укажите количество с точностью до трёх знаков',
                             size_bytes=314, row_count=3, as_of=as_of+timedelta(days=1))
        stamp = now()
        db.add(ShipmentPlan(id='ff23-shipment', tenant_id='pa1', sku_id='sku', sku_version=1,
            version=1, channel='Ozon', account_label='Ozon', origin_label=warehouse, destination_label='Москва',
            planned_on=stamp.date(), planned_units=20, sent_units=12, accepted_units=5, accepted_final=False,
            cancelled=False, source_ref='FF23-12', source_note='Проверочная отгрузка', head_hash='fixture',
            created_at=stamp, updated_at=stamp))
        db.commit()
    onec_stock.freshness_tick(engine)


if not inspect(engine).has_table('local_accounts'):
    migrate(engine)
    seed()


@asynccontextmanager
async def lifespan(application):
    application.state.engine = engine
    application.state.request_limiter = RequestLimiter(config_from_env({}))
    application.state.request_metrics = RequestMetrics()

    async def refresh():
        while True:
            if (directory / 'stop').exists():
                server.should_exit = True
                return
            with Session(engine) as db:
                pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(
                    PlatformReadSnapshot.requested_at.is_not(None)))]
            for key in pending:
                await asyncio.to_thread(platform_snapshots.refresh, engine, key)
            await asyncio.sleep(.25)

    task = asyncio.create_task(refresh())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        engine.dispose()


app.router.lifespan_context = lifespan
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13217, log_level='warning',
                                     access_log=False, timeout_graceful_shutdown=5))
server.run()
