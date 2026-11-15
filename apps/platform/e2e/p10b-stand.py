"""P10b verification process. Only the named stand DB and loopback networking."""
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
assert url.database == 'slimteam_stand' and url.host == '127.0.0.1' and url.port == 5441
os.environ.update(AUTO_MIGRATE='false', WEB_ORIGIN='http://127.0.0.1:13116',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', COOKIE_SECURE='false',
    TMPDIR='/tmp/codex-P10b-work', PACKAGING_CODEX_TMPDIR='/tmp/codex-P10b-work/codex-tmp')
original_connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P10b verification forbids external connections')
    return original_connect(self, address)


socket.socket.connect = local
if sys.argv[1] == '--serve':
    import uvicorn
    import threading
    import time
    stop = Path('/tmp/codex-P10b-work/stop-api')
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config('apps.api.main:app', host='127.0.0.1', port=13117,
        access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists():
            time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
elif sys.argv[1] == '--alembic-check':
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
