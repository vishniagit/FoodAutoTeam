"""P23 browser acceptance on synthetic SQLite facts; no outbound sockets or workers."""
import os
import sys
import socket
import threading
import time
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import timedelta, date
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith(('/tmp/codex-P23-', '/tmp/codex-P23b-'))
os.environ.update(DATABASE_URL='sqlite:///' + str(base / 'fixture.db'), DEMO_MODE='false',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
                  TELEGRAM_REPORT_MENU_ENABLED='false', COOKIE_SECURE='false')

def blocked(*_a, **_kw):
    raise AssertionError('P23 fixture cannot connect to any network service')

socket.socket.connect = blocked
socket.create_connection = blocked

from fastapi import FastAPI, Request, Response, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import BaseModel
from apps.api.main import app as full_app
from apps.api.models import Base, Task, OIDCSession, now
from apps.api.workspace_models import Supplier, Employee, Idea, PurchaseOrder
from apps.api.report_models import SavedReport, Dashboard
from apps.api.mp_action_models import MPAction
from apps.api.opex_models import CashCategory, OpexEntry
from decimal import Decimal
from apps.api.domains.platform_v3 import router
from apps.api.security import actor
from apps.api.services import platform_snapshots
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from test_platform_api_core import populated

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
populated.__wrapped__(engine)
with Session(engine) as db:
    head = db.get(Employee, 'employee'); head.name = 'Руководитель проверки P23'; head.roles = ['head']
    db.add(Employee(id='p23-manager', tenant_id='pa1', subject='manager', name='Менеджер проверки P23', roles=['marketplace_manager']))
    for action in db.query(MPAction).all(): action.kind = 'price'
    db.add(Employee(id='p23-designer', tenant_id='pa1', subject='designer', name='Дизайнер проверки P23', roles=['designer']))
    db.add(Task(id='p23-overdue', tenant_id='pa1', title='Просроченная задача P23', role='head', assignee_id='employee', due_at=now() - timedelta(days=2)))
    db.add(CashCategory(tenant_id='pa1', code='fulfillment', name='Фулфилмент', kind='opex', pnl_code='fulfillment'))
    db.add(OpexEntry(id='p23-expense', tenant_id='pa1', day=date(2026,10,15), period=date(2026,10,1), amount=Decimal('123.45'), category='Фулфилмент', category_code='fulfillment', counterparty='Фулфилмент P23', kind='opex', created_by='person'))
    db.add(Supplier(id='p23-supplier', tenant_id='pa1', name='Поставщик P23', country='Россия', language='Русский', lead_days=10, moq=1, pack_size=1))
    db.add(PurchaseOrder(id='p23-order', tenant_id='pa1', sku_id='sku', supplier_id='p23-supplier', quantity=10, unit_cost=20, expected_on=date.today()+timedelta(days=7), status='approved', note='Синтетический заказ P23'))
    db.add(Idea(id='p23-idea', tenant_id='pa1', title='Новая идея P23', concept='Проверить состав и упаковку', price=100, cost=20, fees_pct=30, min_margin_pct=20, components={}))
    query = {'metrics': ['units'], 'dimensions': ['day'], 'period': {'since': '2026-10-01', 'until': '2026-10-31'}}
    for n in [1, 2]:
        db.add(SavedReport(id=f'p23-report-{n}', tenant_id='pa1', name=f'Продажи P23 · {n}', owner='person', query=query, acl={'read':['head', 'marketplace_manager'], 'write':['head']}))
    db.add(Dashboard(id='p23-dashboard', tenant_id='pa1', name='Дашборд P23', owner='person', acl={'read':['head', 'marketplace_manager'], 'write':['head']}, widgets=[{'report_id':f'p23-report-{n}', 'x':(n-1)*6, 'y':0, 'width':6, 'height':4} for n in [1,2]]))
    db.commit()

def user(subject):
    role = {'person': 'head', 'manager': 'marketplace_manager', 'designer': 'designer'}[subject]
    return {'id': subject, 'roles': [role], 'tenant_id': 'pa1', 'demo': False}

platform_snapshots.current_actor = lambda _db, subject, _tenant: user(subject)

@asynccontextmanager
async def lifespan(_app):
    yield
    engine.dispose()

app = FastAPI(lifespan=lifespan)
app.state.engine = engine
app.state.request_limiter = RequestLimiter(config_from_env({}))
app.state.request_metrics = RequestMetrics()

def identity(request: Request):
    subject = request.cookies.get('p23-user')
    if subject not in ['person', 'manager', 'designer']:
        raise HTTPException(401, 'Войдите')
    return user(subject)

app.dependency_overrides[actor] = identity

class Login(BaseModel):
    login: str
    password: str

@app.post('/auth/local/login')
def login(body: Login, response: Response):
    subject = {'stand-head':'person', 'stand-manager':'manager', 'stand-designer':'designer'}.get(body.login)
    if not subject or body.password != 'fixture-only':
        raise HTTPException(401)
    token = 'p23-fixture-' + subject
    with Session(engine) as db:
        digest = sha256(token.encode()).hexdigest()
        if db.get(OIDCSession, digest) is None:
            db.add(OIDCSession(token_hash=digest, subject=subject, roles=user(subject)['roles'], tenant_id='pa1', expires_at=now()+timedelta(hours=3)))
        db.commit()
    response.set_cookie('slim_session', token, httponly=True, samesite='strict')
    response.set_cookie('p23-user', subject, httponly=True, samesite='strict')
    return {'ok': True}

@app.get('/notifications/inbox/summary')
def summary():
    return {'unread': 0, 'total': 0}

app.include_router(router)

import uvicorn
host = os.environ.get('P23_API_HOST', '127.0.0.1')
assert host in ('127.0.0.1', '127.0.0.2')
server = uvicorn.Server(uvicorn.Config(app, host=host, port=int(os.environ.get("P23_API_PORT", "13133")), access_log=False, timeout_graceful_shutdown=3))

def watch():
    while not (base/'stop-api').exists():
        time.sleep(.2)
    server.should_exit = True

threading.Thread(target=watch, daemon=True).start()
server.run()
