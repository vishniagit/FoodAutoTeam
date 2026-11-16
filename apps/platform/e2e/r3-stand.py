"""R3 API on a disposable, locally cloned stand. No outbound connections."""
import os
from pathlib import Path
import shlex
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = shlex.split(value)[0] if value else ''
from sqlalchemy.engine import make_url
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
os.environ['DATABASE_URL'] = url.set(port=15473).render_as_string(hide_password=False)
os.environ.update(AUTO_MIGRATE='false', WEB_ORIGIN='http://127.0.0.1:13170', COOKIE_SECURE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MP_CATALOG_SYNC_ENABLED='false',
    DEMO_MODE='false', DEMO_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false',
    TMPDIR='/tmp/codex-R3-work', API_DB_POOL_SIZE='2', API_DB_MAX_OVERFLOW='1')
connect = socket.socket.connect


def loopback_only(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('R3 forbids external connections')
    return connect(self, address)


socket.socket.connect = loopback_only
from apps.api.main import app

if __name__ == '__main__':
    from sqlalchemy import create_engine, text
    engine = create_engine(os.environ['DATABASE_URL'], hide_parameters=True)
    with engine.connect() as connection:
        assert connection.scalar(text('SHOW data_directory')) == '/tmp/codex-R3-work/pgdata'
    if '--migrate' in sys.argv:
        from apps.api.database import migrate
        migrate(engine)
        engine.dispose()
        sys.exit(0)
    engine.dispose()
    import uvicorn
    import threading
    import time
    port = int(os.getenv('R3_API_PORT', '13171'))
    stop = Path(f'/tmp/codex-R3-work/stop-api-{port}')
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, access_log=False))
    def watch():
        while not stop.exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
