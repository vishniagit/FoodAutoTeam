"""Offline SQLite acceptance stand for MS2. All identities and facts are synthetic."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
import socket
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-MS2-'):
    raise SystemExit('Provide a private /tmp/codex-MS2-* directory')

url = 'sqlite:///' + str(directory / 'browser.sqlite')
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
    LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13248',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
    MARKETPLACE_TENANT_ID='pa1', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
    MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')
for name in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN'):
    os.environ.pop(name, None)


def forbidden(*args, **kwargs):
    raise RuntimeError('MS2 acceptance stand forbids outbound network')


socket.socket.connect = forbidden
socket.create_connection = forbidden

import uvicorn
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from apps.api.domains.platform_v3.autopilot_schemas import PolicySave
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.models import Base
from apps.api.mp_action_models import MPAction
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services import insights_v3, platform_autopilot, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_body_limit import body_limit_from_env
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_platform_api_core import populated
from tests.ms2_fixture import discount_settings, reply_settings, seed

engine = create_engine(url, connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
populated.__wrapped__(engine)
with Session(engine) as db, db.begin():
    seed(db, tenant='pa1', wb='wb', external='1')
    db.execute(update(MPAction).where(MPAction.tenant_id == 'pa1', MPAction.kind == 'price_update').values(kind='price'))
    for suffix, name, role in (('head', 'Руководитель', 'head'), ('manager', 'Менеджер', 'marketplace_manager')):
        identity = 'ms2-' + suffix
        db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=[role], active=True,
                            password_hash=hash_password('MS2-local-fixture')))
        db.add(Employee(id=identity, tenant_id='pa1', subject='local:' + identity, name=name, roles=[role], active=True))
        db.add(PlatformUserPrefs(tenant_id='pa1', subject='local:' + identity,
            prefs={'theme': 'light', 'reduced_motion': True, 'onboarding': {'dismissed': True}}))
with Session(engine) as db:
    actor = platform_snapshots.current_actor(db, 'local:ms2-head', 'pa1')
    for kind, settings in (
        ('price', discount_settings()),
        ('promo', {'max_step_pct': '5', 'min_margin_pct': '30'}),
        ('reply', reply_settings()),
    ):
        platform_autopilot.save_policy(db, actor, PolicySave(
            kind=kind, provider='wb', version=0, enabled=True, settings=settings))
for suffix in ('head', 'manager'):
    with Session(engine) as db:
        actor = platform_snapshots.current_actor(db, 'local:ms2-' + suffix, 'pa1')
        params = insights_v3.parameters(db, actor)
    for kind, filters in (
        ('sales_prices', {'since': '2026-10-01', 'until': '2026-10-31', 'provider': 'all'}),
        ('insights', params),
        ('insight_analyses', {key: params[key] for key in ('since', 'until', 'provider')} | {'threshold': 90}),
    ):
        key = platform_snapshots.enqueue(engine, actor, kind, filters)
        if not platform_snapshots.refresh(engine, key):
            from apps.api.platform_snapshot_models import PlatformReadSnapshot
            with Session(engine) as db:
                assert db.get(PlatformReadSnapshot, key).payload



@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    api.state.request_body_limit = body_limit_from_env(os.environ)
    api.state.document_upload_body_limit = api.state.request_body_limit
    try:
        yield
    finally:
        engine.dispose()


app.router.lifespan_context = lifespan
if '--seed-only' in sys.argv:
    engine.dispose()
else:
    uvicorn.run(app, host='127.0.0.1', port=13249, log_level='warning', access_log=False)
