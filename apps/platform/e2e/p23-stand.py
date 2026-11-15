"""P23 local-only acceptance. Stand is asserted before opening any connection."""
import json
import os
from pathlib import Path
import socket
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1);os.environ[k]=v.strip().strip('"').strip("'")
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
url=make_url(os.environ['DATABASE_URL'])
assert (url.host,url.port,url.database)==('127.0.0.1',5441,'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false',DEMO_MODE='false',PLATFORM_MODE='true',COOKIE_SECURE='false',
                  WEB_ORIGIN='http://127.0.0.1:13132',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',
                  TELEGRAM_REPORT_MENU_ENABLED='false')
connect=socket.socket.connect

def local(self,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1'):
        raise AssertionError('P23 external connections forbidden')
    return connect(self,address)
socket.socket.connect=local
if sys.argv[1]=='--serve':
    import uvicorn
    server=uvicorn.Server(uvicorn.Config('apps.api.main:app',host='127.0.0.1',port=13133,access_log=False,timeout_graceful_shutdown=3))
    import threading, time
    marker=Path(os.environ['TMPDIR'])/'stop-api'
    assert str(marker).startswith('/tmp/codex-P23-')
    def stop_watch():
        while not marker.exists(): time.sleep(.2)
        server.should_exit=True
    threading.Thread(target=stop_watch,daemon=True).start()
    server.run()
elif sys.argv[1]=='--alembic-check':
    from alembic import command
    from alembic.config import Config
    engine=create_engine(url)
    with engine.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        config=Config(str(ROOT/'alembic.ini'));config.attributes['connection']=conn
        command.check(config);conn.rollback()
    engine.dispose()
