"""MS6 disposable SQLite UI stand with synthesized identities and no network clients."""
import os
import socket
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
root = Path(os.environ['TMPDIR']).resolve()
if root.parent != Path('/tmp') or not root.name.startswith('codex-MS6-') or (root / 'stand.sqlite').exists():
    raise SystemExit('MS6 requires a fresh stand.sqlite in a disposable /tmp/codex-MS6-* directory')
origin = 'http://127.0.0.1:13256'
os.environ.update(DATABASE_URL=f'sqlite:///{root}/stand.sqlite', WEB_ORIGIN=origin,
                  PLATFORM_MODE='true', DEMO_MODE='false', LOCAL_AUTH_ENABLED='true',
                  COOKIE_SECURE='false', AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def forbidden(*args, **kwargs):
    raise AssertionError('MS6 API stand cannot connect to another service')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.platform_models import PlatformUserPrefs
from apps.api.main import app
from apps.api.services import calc_settings
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee
SETUP = ('shell', 'home', 'settings', 'autopilot')

engine = create_engine(os.environ['DATABASE_URL'])
migrate(engine)
with Session(engine) as db:
    for role, base, fullname in [('head', 'head', 'Тестовый руководитель'),
                                 ('manager', 'marketplace_manager', 'Тестовый менеджер')]:
        identity = 'ms6-' + role
        db.add(LocalAccount(id=identity, tenant_id='ms6', login=identity, roles=[base],
                            password_hash=hash_password('ms6-local-fixture-only')))
        db.add(Employee(tenant_id='ms6', subject='local:' + identity, name=fullname, roles=[base]))
        db.add(PlatformUserPrefs(tenant_id='ms6', subject='local:' + identity,
            prefs={'onboarding': {'dismissed': True}, 'help_progress': {name + '-v1': 'skipped' for name in SETUP}}))
    calc_settings.update(db, {'id': 'local:ms6-head', 'tenant_id': 'ms6', 'roles': ['head']}, 0,
                         {'products.lost_days': 21})
engine.dispose()
import uvicorn
uvicorn.run(app, host='127.0.0.1', port=13257, access_log=False, timeout_graceful_shutdown=3)
