"""Local P23b stand: refuse production DB, schema writes and external sockets."""
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")

from sqlalchemy.engine import make_url

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
os.environ.update(
    AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true',
    COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13144',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
    TELEGRAM_REPORT_MENU_ENABLED='false',
)
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P23b external connections forbidden')
    return connect(self, address)


socket.socket.connect = local
if '--alembic-check' in sys.argv:
    from sqlalchemy import create_engine, text
    from alembic import command
    from alembic.config import Config

    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        config = Config(str(ROOT / 'alembic.ini'))
        config.attributes['connection'] = connection
        command.check(config)
        connection.rollback()
    engine.dispose()
else:
    import threading
    import time
    import uvicorn

    base = Path(os.environ['TMPDIR']).resolve()
    assert str(base).startswith('/tmp/codex-P23b-')
    server = uvicorn.Server(uvicorn.Config(
        'apps.api.main:app', host='127.0.0.1', port=13145,
        access_log=False, timeout_graceful_shutdown=3,
    ))

    def stop():
        while not (base / 'stop-api').exists():
            time.sleep(.2)
        server.should_exit = True

    threading.Thread(target=stop, daemon=True).start()
    server.run()
