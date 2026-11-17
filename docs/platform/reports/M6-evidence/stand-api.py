import os,sys,socket,threading,time
from pathlib import Path
root=Path.cwd(); sys.path.insert(0,str(root))
base=Path('/tmp/codex-M6-work')
os.environ.update(DATABASE_URL='postgresql+psycopg://vishnia@/postgres?host=/tmp/codex-M6-work/socket&port=15476',AUTO_MIGRATE='false',DEMO_MODE='false',DEMO_ENABLED='false',COOKIE_SECURE='false',WEB_ORIGIN='http://127.0.0.1:13172',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',TELEGRAM_REPORT_MENU_ENABLED='false',API_DB_POOL_SIZE='8',API_DB_MAX_OVERFLOW='4',REQUEST_LIMITS_ENABLED='false')
connect=socket.socket.connect
def local(sock,address):
    if sock.family == socket.AF_UNIX and str(address).startswith(str(base/'socket')+'/'): return connect(sock,address)
    raise RuntimeError('M6 prohibits outbound connections')
socket.socket.connect=local
from apps.api.main import app
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=13173,access_log=False,log_level='warning',timeout_graceful_shutdown=3))
def watch():
    while not (base/'stop-api').exists(): time.sleep(.2)
    server.should_exit=True
threading.Thread(target=watch,daemon=True).start()
server.run()
