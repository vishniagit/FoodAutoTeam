"""Loopback MS7 stand on disposable SQLite with outbound sockets blocked."""
from contextlib import asynccontextmanager
from decimal import Decimal
import os
from pathlib import Path
import socket
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-MS7-'):
    raise SystemExit('Use a private /tmp/codex-MS7-* directory')

url = 'sqlite:///' + str(directory / 'stand.sqlite')
preview_port = int(os.environ.get('MS7_PREVIEW_PORT', '13260'))
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN=f'http://127.0.0.1:{preview_port}',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
                  MARKETPLACE_TENANT_ID='pa1', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')
for name in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN',
             'OZON_PERFORMANCE_CLIENT_ID', 'OZON_PERFORMANCE_CLIENT_SECRET'):
    os.environ.pop(name, None)


def no_outbound(*args, **kwargs):
    raise RuntimeError('MS7 fixture prohibits outbound connections')


socket.socket.connect = no_outbound
socket.create_connection = no_outbound

import uvicorn
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from apps.api.database import migrate
from apps.api.domains.platform_v3.autopilot_schemas import PolicySave
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.mp_action_models import MPAction
from apps.api.platform_models import PlatformUserPrefs
from apps.api.report_models import FactSKUDay
from apps.api.services import platform_autopilot
from apps.api.services.local_auth import hash_password
from apps.api.services.request_body_limit import body_limit_from_env
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_platform_api_core import populated
from tests.ms4_fixture import seed
from tests.ms7_fixture import products, zero_candidate

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
populated.__wrapped__(engine)
with Session(engine) as db, db.begin():
    seed(db, tenant='pa1', wb='wb', external='1')
    products(db, 'pa1')
    db.execute(update(MPAction).where(MPAction.tenant_id == 'pa1', MPAction.kind == 'price_update').values(kind='price'))
    db.execute(update(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1', FactSKUDay.revenue == Decimal('100.01'))
               .values(commission=Decimal('10.001'), logistics=20, ads=Decimal('5.0005'), storage=2))
    zero_candidate(db, 'pa1')
    for theme in ('light', 'dark'):
        for login, role, name in (('head', 'head', 'Руководитель'), ('manager', 'marketplace_manager', 'Менеджер')):
            identity = f'ms7-{login}-{theme}'
            db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, active=True, roles=[role],
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
            db.add(Employee(id=identity, tenant_id='pa1', subject='local:' + identity, name=name, roles=[role], active=True))
            db.add(PlatformUserPrefs(tenant_id='pa1', subject='local:' + identity,
                                    prefs={'theme': theme, 'reduced_motion': True, 'onboarding': {'dismissed': True},
                                           'help_progress': {f'{guide}-v1': 'skipped' for guide in
                                                             ('shell', 'products', 'sales', 'autopilot')}}))

with Session(engine) as db:
    platform_autopilot.save_policy(db, {'id': 'local:ms7-head-light', 'tenant_id': 'pa1', 'roles': ['head']},
        PolicySave(kind='promo', provider='ozon', version=0, enabled=True,
                   settings={'max_step_pct': '20', 'min_margin_pct': '20'}))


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
uvicorn.run(app, host='127.0.0.1', port=13261, log_level='warning', access_log=False)
