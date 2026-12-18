"""Disposable local MS8 acceptance stand using synthesized marketplace captures."""
import os
import socket
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
root = Path(os.environ['TMPDIR']).resolve()
if root.parent != Path('/tmp') or not root.name.startswith('codex-MS8-') or (root / 'stand.sqlite').exists():
    raise SystemExit('A fresh /tmp/codex-MS8-* directory is required')

os.environ.update(DATABASE_URL=f'sqlite:///{root}/stand.sqlite', WEB_ORIGIN='http://127.0.0.1:13270',
                  PLATFORM_MODE='true', DEMO_MODE='false', LOCAL_AUTH_ENABLED='true',
                  COOKIE_SECURE='false', AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def forbidden(*args, **kwargs):
    raise AssertionError('The MS8 API stand cannot connect to another service')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee
from tests.ms8_fixture import TENANT, seed

engine = create_engine(os.environ['DATABASE_URL'])
migrate(engine)
with Session(engine) as db:
    for name, role in [('head', 'head'), ('manager', 'marketplace_manager')]:
        identity = 'ms8-' + name
        subject = 'local:' + identity
        db.add(LocalAccount(id=identity, tenant_id=TENANT, login=identity, roles=[role],
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
        db.add(Employee(tenant_id=TENANT, subject=subject, name='Тестовый сотрудник ' + name, roles=[role]))
        db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject, prefs={
            'onboarding': {'dismissed': True},
            'help_progress': {f'{screen}-v1': 'skipped' for screen in ('shell', 'home', 'products', 'settings', 'autopilot')},
        }))
    seed(db, fix1=True)
engine.dispose()

import uvicorn
uvicorn.run(app, host='127.0.0.1', port=13271, access_log=False, timeout_graceful_shutdown=3)
