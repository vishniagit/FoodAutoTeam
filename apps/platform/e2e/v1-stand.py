"""V1 UI acceptance API, restricted to an already prepared disposable DB copy.

Set V1_DATABASE_URL to a PostgreSQL DB using a Unix socket in /tmp/codex-V1-*.
No migrations, workers, marketplace calls or production environment files.
"""
import os
import socket
import sys
import threading
import time
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
url = make_url(os.environ['V1_DATABASE_URL'])
host = str(url.query.get('host', ''))
bind = os.getenv('V1_HOST', '127.0.0.1')
if bind not in ('127.0.0.1', '127.0.0.2'):
    raise RuntimeError('V1 binds to loopback only')
if url.get_backend_name() != 'postgresql' or url.host or not host.startswith('/tmp/codex-V1-'):
    raise RuntimeError('V1 requires its own PostgreSQL Unix socket in /tmp/codex-V1-*')
os.environ.update(
    DATABASE_URL=os.environ['V1_DATABASE_URL'], AUTO_MIGRATE='false', DEMO_MODE='false',
    COOKIE_SECURE='false', WEB_ORIGIN=f'http://{bind}:13178',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false',
)
engine = create_engine(os.environ['V1_DATABASE_URL'])
with engine.connect() as db:
    tenant = db.execute(text("SELECT tenant_id FROM local_accounts WHERE login = 'stand-head'")).scalar_one()
os.environ['MARKETPLACE_TENANT_ID'] = str(tenant)
engine.dispose()
original_connect = socket.socket.connect


def connect(sock, address):
    if sock.family == socket.AF_UNIX and str(address).startswith(host + '/'):
        return original_connect(sock, address)
    raise RuntimeError('V1 API prohibits outbound connections')


socket.socket.connect = connect

from apps.api.main import app  # noqa: E402
import uvicorn  # noqa: E402

control = Path(os.environ['TMPDIR']).resolve()
if not str(control).startswith('/tmp/codex-V1-'):
    raise RuntimeError('V1 requires its own TMPDIR')
server = uvicorn.Server(uvicorn.Config(app, host=bind, port=13179, access_log=False,
                                       timeout_graceful_shutdown=3))


def watch():
    while not (control / 'stop-api').exists():
        time.sleep(0.2)
    server.should_exit = True


threading.Thread(target=watch, daemon=True).start()
server.run()
