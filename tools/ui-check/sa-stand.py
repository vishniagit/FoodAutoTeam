"""Disposable offline acceptance fixture for the settings and Tilda block."""
import os
from pathlib import Path
import socket
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
folder = Path(sys.argv[1]).resolve()
if folder.parent != Path('/tmp') or not folder.name.startswith('codex-SA-'):
    raise SystemExit('Use a private /tmp/codex-SA-* directory')

url = f'sqlite:///{folder}/stand.sqlite'
os.environ.update(DATABASE_URL=url, MARKETPLACE_REPORTS_DATABASE_URL=url,
                  MARKETPLACE_REPORTS_DB=str(folder / 'legacy.sqlite'), MARKETPLACE_TENANT_ID='sa',
                  PLATFORM_MODE='true', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', DEMO_MODE='false',
                  WEB_ORIGIN='http://127.0.0.1:13292', PUBLIC_MEDIA_BASE_URL='', PUBLIC_SHORT_BASE_URL='',
                  AI_PROVIDER='none', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
                  TELEGRAM_REPORT_MENU_ENABLED='false')
for name in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN'):
    os.environ.pop(name, None)


def forbidden(*args, **kwargs):
    raise RuntimeError('SA stand does not open outbound sockets')


socket.socket.connect = forbidden
socket.create_connection = forbidden

import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceStream
from apps.api.models import now
from apps.api.platform_main import app
from apps.api.services import insights_v3, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee
from sa_site_fixture import seed_site


engine = create_engine(url)
migrate(engine)
with Session(engine) as db, db.begin():
    seed_site(db, 'sa', publish=False)
    db.add(MarketplaceStream(id='sa-ads', tenant_id='sa', account_id='sa-ozon', kind='ads', enabled=False,
                             interval_minutes=60, next_run_at=now()))
    for nickname, display, role in (
        ('head', 'Руководитель стенда', 'head'),
        ('manager', 'Менеджер стенда', 'marketplace_manager'),
    ):
        identity = 'sa-' + nickname
        db.add(LocalAccount(id=identity, tenant_id='sa', login=identity, roles=[role], active=True,
                            password_hash=hash_password('sa-offline-fixture')))
        db.add(Employee(id=identity, tenant_id='sa', subject='local:' + identity, name=display, roles=[role], active=True))
for nickname in ('head', 'manager'):
    with Session(engine) as db:
        actor = platform_snapshots.current_actor(db, 'local:sa-' + nickname, 'sa')
        parameters = insights_v3.parameters(db, actor)
    analysis = {key: parameters[key] for key in ('since', 'until', 'provider')} | {'threshold': 90}
    for kind, filters in (('insights', parameters), ('insight_analyses', analysis)):
        key = platform_snapshots.enqueue(engine, actor, kind, filters)
        if not platform_snapshots.refresh(engine, key):
            raise RuntimeError(f'Could not prepare acceptance snapshot {kind}')
engine.dispose()
uvicorn.run(app, host='127.0.0.1', port=13293, log_level='warning', access_log=False)
