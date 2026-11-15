"""Isolated loopback-only P2mobile API; never migrate or start workers."""
import os
from pathlib import Path
import shlex
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
WORK = Path('/tmp/codex-P2mobile-work')
WORK.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        name, value = line.split('=', 1)
        os.environ[name] = shlex.split(value)[0] if value else ''

from sqlalchemy.engine import make_url
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false', WEB_ORIGIN='http://127.0.0.1:13112', COOKIE_SECURE='false',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MP_CATALOG_SYNC_ENABLED='false',
                  DEMO_MODE='false', DEMO_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false', TMPDIR=str(WORK))
original_connect = socket.socket.connect


def local_only(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P2mobile forbids external connections')
    return original_connect(self, address)


socket.socket.connect = local_only
if '--alembic-check' in sys.argv:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            config = Config(str(ROOT / 'alembic.ini'))
            config.attributes['connection'] = connection
            command.check(config)
            connection.rollback()
    finally:
        engine.dispose()
else:
    import threading
    import time
    import uvicorn
    from apps.api.main import app
    stop = WORK / 'stop-api'
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13113, access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists():
            time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
