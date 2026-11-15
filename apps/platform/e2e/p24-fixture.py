"""Synthetic interaction browser data. SQLite only; all outbound sockets blocked."""
import os
from pathlib import Path
import socket
import sys
from datetime import timedelta
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith(('/tmp/codex-P24-', '/tmp/codex-P23b-'))
os.environ.update(AUTO_MIGRATE='false', DEMO_MODE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false')
def blocked(*_args, **_kwargs):
    raise AssertionError('P24 fixture forbids outbound connections')
socket.create_connection = blocked
socket.socket.connect = blocked
from fastapi import FastAPI, Request, Response, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.main import app as full_app  # imports existing model registry
from apps.api.models import Base, SKU, Task, now
from apps.api.workspace_models import Employee, Idea, Supplier, PurchaseOrder
from apps.api.domains.platform_v3 import router
from apps.api.security import actor
from apps.api.services.request_limits import RequestLimiter, config_from_env
engine = create_engine('sqlite:///' + str(base / 'browser.db'), connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(SKU, 'p24-sku'):
        db.add(SKU(id='p24-sku', tenant_id='fixture', code='P24-001', name='Гранола P24', category='Завтраки', brand='SlimTeam', status='active', stock=10, price=200, cost=50))
        for role, identity, name in [('head', 'p24-head', 'Руководитель P24'), ('marketplace_manager', 'p24-manager', 'Менеджер P24'), ('designer', 'p24-designer', 'Дизайнер P24'), ('marketplace_manager', 'p24-colleague', 'Коллега P24')]:
            db.add(Employee(id=identity, tenant_id='fixture', subject=identity, name=name, roles=[role]))
        for i in range(20):
            db.add(Task(id=f'p24-task-{i:02d}', tenant_id='fixture', title=f'Проверить карточку P24 · {i:02d}', role='marketplace_manager', source='manual', due_at=now() + timedelta(days=1), object_ref='p24-sku'))
        db.add(Idea(id='p24-idea', tenant_id='fixture', title='Идея завтрака P24', concept='Проверить новый завтрак', price=200, cost=50, fees_pct=30, min_margin_pct=20, components={}))
        db.add(Supplier(id='p24-supplier', tenant_id='fixture', name='Поставщик P24', country='Россия', language='Русский', lead_days=14, moq=100, pack_size=10))
        db.add(PurchaseOrder(id='p24-order', tenant_id='fixture', supplier_id='p24-supplier', sku_id='p24-sku', quantity=100, unit_cost=50, expected_on=(now() + timedelta(days=14)).date()))
        db.commit()
app = FastAPI()
app.state.engine = engine
app.state.request_limiter = RequestLimiter(config_from_env({}))
def identity(request: Request):
    role = request.cookies.get('p24-role')
    roles = {'head': 'head', 'manager': 'marketplace_manager', 'designer': 'designer'}
    if role not in roles:
        raise HTTPException(401)
    return {'id': 'p24-' + role, 'roles': [roles[role]], 'tenant_id': 'fixture', 'demo': False}
app.dependency_overrides[actor] = identity
class Login(BaseModel):
    login: str
    password: str
@app.post('/auth/local/login')
def login(body: Login, response: Response):
    role = body.login.removeprefix('stand-')
    if role not in ('head', 'manager', 'designer'):
        raise HTTPException(401)
    response.set_cookie('p24-role', role, httponly=True, samesite='strict')
    return {'ok': True}
@app.get('/notifications/inbox/summary')
def summary():
    return {'unread': 0, 'total': 0}
app.include_router(router)
import threading
import time
import uvicorn
host = os.environ.get('P24_API_HOST', '127.0.0.1')
assert host in ('127.0.0.1', '127.0.0.2')
server = uvicorn.Server(uvicorn.Config(app, host=host, port=int(os.environ.get("P24_API_PORT", "13135")), access_log=False, timeout_graceful_shutdown=3))
def stop():
    while not (base / 'stop-api').exists():
        time.sleep(.2)
    server.should_exit = True
threading.Thread(target=stop, daemon=True).start()
server.run()
engine.dispose()
