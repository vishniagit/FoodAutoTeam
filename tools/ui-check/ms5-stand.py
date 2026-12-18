"""Offline browser stand using just synthetic product and advertising data."""
from contextlib import asynccontextmanager, suppress
import asyncio
import os
from pathlib import Path
import socket
import sys

import uvicorn
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-MS5-'):
    raise SystemExit('Use a private /tmp/codex-MS5-* directory')
url = 'sqlite:///' + str(directory / 'stand.sqlite')
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13254',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
                  MARKETPLACE_TENANT_ID='pa1', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')
for key in ('WB_API_TOKEN', 'WB_ACCOUNT_ID', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN',
            'OZON_PERFORMANCE_CLIENT_ID', 'OZON_PERFORMANCE_CLIENT_SECRET'):
    os.environ.pop(key, None)


def offline(*args, **kwargs):
    raise AssertionError('MS5 stand forbids outbound sockets and marketplace executors')


socket.socket.connect = offline
socket.create_connection = offline

from apps.api.database import migrate
from apps.api.domains.platform_v3.autopilot_schemas import PolicySave
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from apps.api.mp_action_models import MPAction
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services import insights_v3, mp_action_worker, platform_autopilot, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_body_limit import body_limit_from_env
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from test_platform_api_core import populated
from tests.test_ads_bid_ms5 import DAY, LONG, payload, seed

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
populated.__wrapped__(engine)
with Session(engine) as db, db.begin():
    account = db.get(MarketplaceAccount, 'wb')
    account.account_key = 'primary'
    db.add(MarketplaceOffer(tenant_id='pa1', account_id='wb', external_sku='42', article='MS5-SKU', name='Мармелад для рекламы'))
    seed(db, tenant='pa1', account='wb')
    db.execute(update(MPAction).where(MPAction.tenant_id == 'pa1', MPAction.kind == 'price_update').values(kind='price'))
    for login, role, name in (('head', 'head', 'Руководитель'), ('manager', 'marketplace_manager', 'Менеджер')):
        identity = 'ms5-' + login
        subject = 'local:' + identity
        db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, active=True, roles=[role],
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
        db.add(Employee(tenant_id='pa1', subject=subject, name=name, roles=[role], active=True))
        db.add(PlatformUserPrefs(tenant_id='pa1', subject=subject, prefs={
            'theme': 'light', 'onboarding': {'dismissed': True},
            'help_progress': {f'{page}-v{version}': 'skipped' for page in ('shell', 'home', 'sales', 'autopilot')
                              for version in range(1, 4)}}))

with Session(engine) as db:
    actor = platform_snapshots.current_actor(db, 'local:ms5-head', 'pa1')
    config = payload(reject_spend='300', daily_limit='500')
    config['settings']['sku_ids'] = []
    saved = platform_autopilot.save_policy(db, actor, PolicySave.model_validate(config))
    rule = platform_autopilot.get_rule(db, actor, saved['id'], saved['version'], lock=True)
    actions = platform_autopilot.generate(db, actor, rule)['items']
    identity = next(row['id'] for row in actions if row['payload'].get('phrase') == LONG)
    db.commit()
    (directory / 'fixture.txt').write_text(f'{DAY}\n{identity}\n{LONG}\n', encoding='utf-8')

for login in ('head', 'manager'):
    with Session(engine) as db:
        actor = platform_snapshots.current_actor(db, 'local:ms5-' + login, 'pa1')
        params = insights_v3.parameters(db, actor)
    analyses = {key: params[key] for key in ('since', 'until', 'provider')} | {'threshold': 90}
    for kind, arguments in (('insights', params), ('insight_analyses', analyses)):
        platform_snapshots.refresh(engine, platform_snapshots.enqueue(engine, actor, kind, arguments))


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    api.state.request_body_limit = body_limit_from_env(os.environ)
    api.state.document_upload_body_limit = api.state.request_body_limit

    async def worker():
        while True:
            mp_action_worker.tick(engine, executor_factory=offline)
            await asyncio.sleep(.4)

    task = asyncio.create_task(worker())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        engine.dispose()


app.router.lifespan_context = lifespan
uvicorn.run(app, host='127.0.0.1', port=13255, log_level='warning', access_log=False)
