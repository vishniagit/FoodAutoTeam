"""Offline SQLite stand for MS1. Never starts the production lifespan or workers."""
import argparse
from contextlib import asynccontextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('directory', type=Path)
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-MS1-'):
    raise SystemExit('Use /tmp/codex-MS1-*')
directory.mkdir(exist_ok=True)
database = directory / 'stand.sqlite'
if database.exists():
    raise SystemExit('Use a fresh fixture database')
url = f'sqlite:///{database}'
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13246',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
                  MARKETPLACE_REPORTS_DB=str(directory / 'legacy-stand.sqlite'), MARKETPLACE_REPORTS_DATABASE_URL=url,
                  TELEGRAM_REPORT_MENU_ENABLED='false')


def forbidden(*_args, **_kwargs):
    raise RuntimeError('Outbound network access is disabled on the MS1 stand')


socket.socket.connect = forbidden
socket.create_connection = forbidden

import uvicorn
from sqlalchemy import create_engine, delete, update
from sqlalchemy.orm import Session

from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceOffer
from apps.api.mp_action_models import MPAction
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services import insights_v3, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee
from ms1_fixture import IDEA, TENANT, seed, seed_previous_pulse
from test_platform_api_core import populated

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
populated.__wrapped__(engine)
roles = {'head': 'head', 'manager': 'marketplace_manager', 'buyer': 'buyer'}
with Session(engine) as db, db.begin():
    db.execute(update(MPAction).where(MPAction.tenant_id == TENANT, MPAction.kind == 'price_update').values(kind='price'))
    start, _ = seed(db)
    seed_previous_pulse(db, start - timedelta(days=28))
    db.execute(delete(MarketplaceFact).where(MarketplaceFact.tenant_id == TENANT,
        MarketplaceFact.account_id == 'ozon', MarketplaceFact.kind == 'prices'))
    db.execute(delete(MarketplaceOffer).where(MarketplaceOffer.tenant_id == TENANT,
        MarketplaceOffer.account_id == 'wb', MarketplaceOffer.sku_id == 'empty'))
    db.execute(update(MarketplaceFact).where(MarketplaceFact.tenant_id == TENANT,
        MarketplaceFact.account_id == 'wb', MarketplaceFact.kind == 'stocks').values(quantity=0))
    for login, role in roles.items():
        login = f'ms1-{login}'
        subject = f'local:{login}'
        db.add(Employee(tenant_id=TENANT, subject=subject, name=login, roles=[role]))
        db.add(LocalAccount(id=login, tenant_id=TENANT, login=login, roles=[role], active=True,
                            password_hash=hash_password('MS1-local-fixture')))
        db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject,
                                 prefs={'theme': 'light', 'reduced_motion': True,
                                        'onboarding': {'dismissed': True}}))
for name in roles:
    with Session(engine) as db:
        user = platform_snapshots.current_actor(db, f'local:ms1-{name}', TENANT)
        params = insights_v3.parameters(db, user)
    for kind, arguments in [('insights', params),
                            ('insight_analyses', {key: params[key] for key in ('since', 'until', 'provider')} | {'threshold': 90})]:
        try:
            pk = platform_snapshots.enqueue(engine, user, kind, arguments)
            platform_snapshots.refresh(engine, pk)
        except Exception:
            # Optional dashboard blocks depend on role grants.
            if name == 'head':
                raise

(directory / 'stand-routes.json').write_text(json.dumps({'idea': IDEA}), encoding='utf-8')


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
uvicorn.run(app, host='127.0.0.1', port=13247, log_level='warning', access_log=False)
