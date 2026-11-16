"""Real stand browser adapter: read-only DB, password verification, in-memory prefs.

No sessions, audits or preferences are written to the shared stand. Binding is
local only; all mutations except ephemeral login/preferences are rejected.
"""
import asyncio
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith('/tmp/codex-E4-')
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
os.environ.update(AUTO_MIGRATE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false')
from sqlalchemy import create_engine, select, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
url=make_url(os.environ['DATABASE_URL'])
assert (url.host,url.port,url.database)==('127.0.0.1',5441,'slimteam_stand')
connect=socket.socket.connect

def local(self,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1'):
        raise AssertionError('E4 external connections forbidden')
    return connect(self,address)

socket.socket.connect=local
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from apps.api.main import app as models  # noqa: F401
from apps.api.domains.platform_v3 import router
from apps.api.domains.platform_v3.schemas import Prefs
from apps.api.local_account_models import LocalAccount
from apps.api.security import actor, db_session
from apps.api.services import platform, local_auth
from apps.api.services.platform_snapshots import current_actor
engine=create_engine(url,connect_args={'options':'-c default_transaction_read_only=on'})
@event.listens_for(engine, 'before_cursor_execute', retval=True)
def unlocked_read(_conn, _cursor, statement, parameters, _context, _many):
    # Legacy GET handlers use owned(), which adds a write lock. The adapter
    # removes that lock only; PostgreSQL still rejects every actual DB write.
    if statement.lstrip().upper().startswith('SELECT') and statement.rstrip().upper().endswith(' FOR UPDATE'):
        statement=statement.rstrip()[:-len(' FOR UPDATE')]
    return statement, parameters

app=FastAPI()
app.state.engine=engine
sessions={}; preferences={}

@app.middleware('http')
async def read_only(request,call_next):
    if request.method not in ('GET','HEAD') and request.url.path not in ('/auth/local/login','/v3/me/prefs'):
        return Response(status_code=405)
    return await call_next(request)


def identity(request: Request):
    subject=sessions.get(request.cookies.get('e4-stand'))
    if not subject: raise HTTPException(401)
    with Session(engine) as db: return current_actor(db,*subject)
app.dependency_overrides[actor]=identity

class Login(BaseModel):
    login: str
    password: str

@app.post('/auth/local/login')
def login(body: Login,response: Response):
    if body.login not in ('stand-head','stand-manager','stand-designer'): raise HTTPException(401)
    with Session(engine) as db:
        account=db.scalar(select(LocalAccount).where(LocalAccount.login==body.login,LocalAccount.active.is_(True)))
        if not account or not local_auth.verify_password(body.password,account.password_hash): raise HTTPException(401)
        token=secrets.token_urlsafe(32)
        sessions[token]=('local:'+account.id,account.tenant_id)
    response.set_cookie('e4-stand',token,httponly=True,samesite='strict')
    return {'ok':True}

@app.get('/v3/me')
def me(user=Depends(actor),db=Depends(db_session)):
    value=platform.me(db,user)
    if user['id'] in preferences: value['prefs']=preferences[user['id']]
    return value

@app.put('/v3/me/prefs')
def prefs(body: Prefs,user=Depends(actor)):
    preferences[user['id']]=body.model_dump(mode='json')
    return preferences[user['id']]

@app.get('/v3/events')
async def events(user=Depends(actor)):
    async def stream():
        yield 'event: ready\ndata: {}\n\n'
        while True:
            yield ': E4 local read-only stand\n\n'
            await asyncio.sleep(10)
    return StreamingResponse(stream(),media_type='text/event-stream')

@app.get('/notifications/inbox/summary')
def summary(user=Depends(actor)):
    return {'unread':0,'total':0}

app.include_router(router)
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=13173,access_log=False,timeout_graceful_shutdown=2))
def watch():
    while not (base/'stop-live-api').exists(): time.sleep(.2)
    server.should_exit=True
threading.Thread(target=watch,daemon=True).start()
try: server.run()
finally: engine.dispose()
