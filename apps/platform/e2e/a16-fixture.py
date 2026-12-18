"""A16 isolated SQLite stand replaying the recorded Team View workbooks."""
import importlib.util
import os
import socket
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith('/tmp/codex-A16-')
base.mkdir(parents=True, exist_ok=True)
host = os.environ.get('A16_HOST', '127.0.0.1')
assert host in ('127.0.0.1', '127.0.0.2')
os.environ.update(DATABASE_URL='sqlite:///'+str(base/'a16-browser.db'), PLATFORM_MODE='true', DEMO_MODE='false',
                  AUTO_MIGRATE='false', WEB_ORIGIN=f'http://{host}:13204', COOKIE_SECURE='false',
                  TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def blocked(*args, **kwargs):
    raise AssertionError('A16 fixture must never connect to other services')


socket.socket.connect = blocked
socket.create_connection = blocked

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, SKU, now
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceAccount
from apps.api.workspace_models import Employee
from apps.api.services.local_auth import hash_password
from apps.api.services.marketplace_analytics_reconciliation import reconcile
from apps.api.services.marketplace_analytics_rules import PARAMS
from apps.api.services.marketplace_analytics_worker import control, replace
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

loader = importlib.util.spec_from_file_location('teamview_reference', ROOT / 'tests/fixtures/teamview/load.py')
fixture = importlib.util.module_from_spec(loader)
loader.loader.exec_module(fixture)

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(LocalAccount, 'a16-head'):
        for role, name in [('head', 'Анна Руководитель'), ('marketplace_manager', 'Мария Менеджер')]:
            db.add(LocalAccount(id='a16-'+role, tenant_id='a16', login='a16-'+role, roles=[role],
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
            db.add(Employee(tenant_id='a16', subject='local:a16-'+role, name=name, roles=[role]))
        for provider in ('wb', 'ozon'):
            db.add(MarketplaceAccount(tenant_id='a16', provider=provider, label=provider, account_key=provider,
                                      secret_ref='fixture_only'))
            day, views, tables, blocks = fixture.reference_views(provider)
            ids = {}
            for row in views['forecast'][0]:
                key = row['nmID' if provider == 'wb' else 'offer_id']
                if key not in ids:
                    sku = f'a16-{provider}-{key}'
                    ids[key] = sku
                    db.add(SKU(id=sku, tenant_id='a16', code=f'A16-{provider}-{key}', name=row['name'],
                               category='Еда', stock=1, price=100, cost=50, status='active'))
            for rows, summary in views.values():
                summary.update(parameters=PARAMS[provider], stock_history_days=90 if provider == 'ozon' else 7)
                for row in [*rows, *(row for section in summary.get('sections', {}).values() for row in section)]:
                    key = row.get('nmID' if provider == 'wb' else 'offer_id')
                    row['sku_id'] = ids.get(key)
            checked = reconcile(provider, views, tables, blocks)
            control_row = control(db, 'a16', provider, create=True)
            control_row.enabled = True
            control_row.last_run_at = now()
            replace(db, 'a16', provider, day, now(), {**views, 'reconciliation': ([], checked)})
            replace(db, 'a16', provider, day-timedelta(days=1), now(), {'dashboard': views['dashboard']})
        db.commit()


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    yield
    engine.dispose()


app.router.lifespan_context = lifespan
if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host=host, port=13205, access_log=False, timeout_graceful_shutdown=3)
