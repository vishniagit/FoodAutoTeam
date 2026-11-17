"""N8 synthetic SQLite fixture. No production DB, workers or outbound sockets."""
import os
from pathlib import Path
import socket
import sys
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
folder = Path(os.environ['TMPDIR']).resolve()
assert str(folder).startswith('/tmp/codex-N8-')
os.environ.update(DATABASE_URL='sqlite:///' + str(folder / 'n8.db'), DEMO_MODE='false', PLATFORM_MODE='true',
                  AUTO_MIGRATE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false')
def blocked(*args, **kwargs):
    raise AssertionError('N8 fixture forbids outgoing network connections')
socket.socket.connect = blocked
socket.create_connection = blocked

from fastapi import FastAPI, Request, Response, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.main import app as full_app  # register all models, do not run its lifespan
from apps.api.models import Base, OIDCSession
from apps.api.opex_models import OpexEntry, CashPayrollGrant
from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.domains.platform_v3 import router
from apps.api.security import actor
from apps.api.services import cash_ledger, finance_new_articles, pnl_articles, platform_finance, platform_snapshots
from apps.api.pnl_schemas import PnlArticleCreate
from apps.api.domains.platform_v3.ops_schemas import CustomArticlesInput
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

(folder / 'n8.db').unlink(missing_ok=True)
engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
user = {'id': 'fixture-head', 'tenant_id': 'n8', 'roles': ['head', 'admin'], 'demo': False}
source_id = '00000000-0000-4000-8000-000000000008'
with Session(engine) as db:
    cash_ledger.seed(db, 'n8')
    for role in ['head', 'finance']:
        db.add(CashPayrollGrant(tenant_id='n8', subject_hash=sha256(('fixture-'+role).encode()).hexdigest(), source_ref='synthetic-n8'))
    db.add(FinancialLinkedSource(id=source_id, tenant_id='n8', document_id='synthetic-n8', url='https://docs.google.com/spreadsheets/d/synthetic-n8', name='ТОНЯ ПП · тестовые данные', owner_subject='fixture-head', owner_roles=['head', 'admin'], configuration={}))
    for i, label in enumerate(['Аренда склада Подольск', 'Аренда офиса', 'Новая статья без подсказки']):
        for j in range(2):
            db.add(OpexEntry(tenant_id='n8', day=date(2026,10,8+j), period=date(2026,10,1), amount=1500+i*500+j*100, account='manual', direction='out', kind='unclassified', category=label, category_code='', source_key=sha256(f'n8-{i}-{j}'.encode()).hexdigest(), source={'label': label, 'linked_source_id': source_id}, created_by='fixture'))
    db.add(OpexEntry(tenant_id='n8', day=date(2026,10,1), period=date(2026,10,1), amount=12000, account='manual', direction='out', kind='opex', category='Аренда', category_code='rent', created_by='fixture'))
    db.flush()
    finance_new_articles.sync_tasks(db, user)
    article = pnl_articles.create(db, user, PnlArticleCreate(name='Склад и хранение', parent_code='company_opex'))
    report = platform_finance.monthly(db,user,'2026-10')
    platform_finance.custom_articles(db,user,'2026-10',CustomArticlesInput(version=report['version'],source_hash=report['source_hash'],items=[{'article_id':article['id'],'catalog_version':article['version'],'effect':'detail','amount':'3500.00','source_note':'Договор аренды · синтетический пример','verified':False}]))
    db.commit()

app = FastAPI()
app.state.engine = engine
app.state.request_limiter = RequestLimiter(config_from_env({}))
app.state.request_metrics = RequestMetrics()
def identity(request: Request):
    role = request.cookies.get('n8-role')
    if role not in ['head','finance','analyst']: raise HTTPException(401,'Войдите')
    return {'id':'fixture-'+role,'tenant_id':'n8','roles':[role], 'demo':False}
app.dependency_overrides[actor] = identity
# Synchronous snapshots in this fixture: no worker processes are started.
platform_snapshots.read = lambda db,user,kind,params,compute: {**platform_snapshots.compute(db,user,kind,params), 'computed_at': '2026-11-17T12:00:00Z', 'refreshing': False}
class Login(BaseModel):
    login: str
    password: str
@app.post('/auth/local/login')
def login(body: Login, response: Response):
    role = body.login.removeprefix('stand-')
    if role not in ['head','finance','analyst'] or body.password != 'n8-fixture': raise HTTPException(401)
    token = 'n8-synthetic-'+role
    with Session(engine) as db:
        digest = sha256(token.encode()).hexdigest()
        if not db.get(OIDCSession,digest):
            db.add(OIDCSession(token_hash=digest,subject='fixture-'+role,tenant_id='n8',roles=[role],expires_at=datetime.now(timezone.utc)+timedelta(hours=2)))
        if not db.get(PlatformUserPrefs,('n8','fixture-'+role)):
            db.add(PlatformUserPrefs(tenant_id='n8',subject='fixture-'+role,prefs={'theme':'light','design':'B','help_progress':{'shell-v1':'skipped','finance-v1':'skipped'}}))
        db.commit()
    response.set_cookie('slim_session',token,httponly=True,samesite='strict')
    response.set_cookie('n8-role',role,httponly=True,samesite='strict')
    return {'ok':True}
@app.get('/notifications/inbox/summary')
def summary(): return {'unread':0,'total':0}
app.include_router(router)
if __name__ == '__main__':
    import uvicorn
    import threading
    import time
    stop = folder / 'stop-api'
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.2',port=13181,access_log=False,lifespan='off',timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch,daemon=True).start()
    try: server.run()
    finally: engine.dispose()
