"""DD1 browser fixture, with only local SQLite and frozen synthetic inputs."""
import argparse
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
import os
import socket
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('directory', type=Path)
parser.add_argument('--host', default='127.0.0.1', choices=('127.0.0.1', '127.0.0.2'))
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-DD1-'):
    raise SystemExit('Expected /tmp/codex-DD1-*')
directory.mkdir(exist_ok=True)
url = 'sqlite:///' + str(directory / 'stand.sqlite')
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13242',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
                  MARKETPLACE_TENANT_ID='pa1', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')
for name in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN'):
    os.environ.pop(name, None)


def forbidden(*_args, **_kwargs):
    raise RuntimeError('The DD1 fixture has no outbound network')


socket.socket.connect = forbidden
socket.create_connection = forbidden

import uvicorn
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.main import app
from apps.api.models import Task, now
from apps.api.mp_action_models import MPAction
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceStream
from apps.api.platform_models import PlatformUserPrefs
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.report_models import FactSKUDay, SavedReport
from apps.api.services import insights_v3, platform_snapshots, product_economics
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_platform_api_core import populated, user
from test_platform_v3_explain import ledger

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
populated.__wrapped__(engine)
ledger(engine)
head = user(identity='local:dd1-head')
month = '2026-10'
with Session(engine) as db, db.begin():
    db.execute(update(MPAction).where(MPAction.tenant_id == 'pa1', MPAction.kind == 'price_update').values(kind='price'))
    for suffix, name, role in (('head', 'Руководитель DD1', 'head'), ('manager', 'Менеджер DD1', 'marketplace_manager')):
        identity = 'dd1-' + suffix
        db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=[role],
                            active=True, password_hash=hash_password('DD1-local-fixture')))
        db.add(Employee(id=identity, tenant_id='pa1', subject='local:' + identity, name=name, roles=[role]))
        db.add(PlatformUserPrefs(tenant_id='pa1', subject='local:' + identity,
            prefs={'theme': 'light', 'reduced_motion': True, 'onboarding': {'dismissed': True}}))
    db.add(Task(tenant_id='pa1', title='Проверить начисления за октябрь', role='head', source='manual',
                status='open', assignee_id='dd1-head', due_at=now() - timedelta(days=3)))
    db.add(MarketplaceStream(tenant_id='pa1', account_id='wb', kind='sales', enabled=True, interval_minutes=60,
                            last_success_at=now() - timedelta(days=3)))
    for row in db.scalars(select(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1',
            FactSKUDay.provider == 'wb', FactSKUDay.grain == 'offer',
            FactSKUDay.day.between(date(2026, 10, 1), date(2026, 10, 31)))):
        row.units = 1
        row.revenue = row.revenue_operational = 40
        row.profit_known = 10
    db.add(SavedReport(id='dd1-pivot', tenant_id='pa1', owner=head['id'],
        name='Продажи площадок по категориям', kind='pivot',
        acl={'read': ['marketplace_manager'], 'write': []},
        query={'source': 'system', 'metrics': ['units'], 'dimensions': ['provider', 'category'],
               'period': {'since': '2026-10-01', 'until': '2026-10-31'}, 'compare': 'previous_period'}))

# A single known loss fixture avoids requiring any market account or current
# tariff access. The production calculation is exercised separately by pytest.
with Session(engine) as db, db.begin():
    product = product_economics.sources(db, head, month)
    row = next(r for r in product['items'] if r['offer_id'] == 'offer-wb')
    row.update(price='50.00', unit_cost='40.00', expenses='20.00', profit='-10.00',
               margin='-20.00', actions=[])
    params = {'month': month}
    pk, access = platform_snapshots.identity(db, head, 'product_economics', params)
    db.add(PlatformReadSnapshot(tenant_id=pk[0], kind=pk[1], key=pk[2], subject=head['id'], access_key=access,
          params=params, payload=product, computed_at=now(),
          watermark=platform_snapshots.watermark(db, 'pa1', 'product_economics')))

for suffix in ('head', 'manager'):
    with Session(engine) as db:
        actor = platform_snapshots.current_actor(db, 'local:dd1-' + suffix, 'pa1')
        params = insights_v3.parameters(db, actor)
    for kind, arguments in (
        ('insights', params),
        ('insight_analyses', {key: params[key] for key in ('since', 'until', 'provider')} | {'threshold': 90}),
    ):
        key = platform_snapshots.enqueue(engine, actor, kind, arguments)
        platform_snapshots.refresh(engine, key)
        with Session(engine) as db:
            snapshot = db.get(PlatformReadSnapshot, key)
            if snapshot.payload is None:
                raise RuntimeError(f'Failed to warm {kind} for {suffix}')


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    try:
        yield
    finally:
        engine.dispose()


app.router.lifespan_context = lifespan
uvicorn.run(app, host=args.host, port=13243, log_level='warning', access_log=False)
