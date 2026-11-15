"""Isolated browser data on temporary SQLite. Never connects to the stand DB."""
from contextlib import asynccontextmanager
from datetime import date, timedelta
from hashlib import sha256
import os
from pathlib import Path
import socket
import sys

ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
base=Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith('/tmp/codex-P13a-')
os.environ.update(AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',DEMO_MODE='false',TELEGRAM_REPORT_MENU_ENABLED='false')
def blocked(*_args,**_kwargs):raise AssertionError('Fixture backend cannot open outbound connections')
socket.create_connection=blocked;socket.socket.connect=blocked
from fastapi import FastAPI, Request, Response, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import BaseModel
from apps.api.main import app as full_app
from apps.api.models import Base, SKU, OIDCSession, now
from apps.api.workspace_models import Idea, Supplier, Employee
from apps.api.discovery_models import DevelopmentDossier
from apps.api.sample_models import SupplierSample
from apps.api.domains.platform_v3 import router
from apps.api.security import actor
engine=create_engine('sqlite:///'+str(base/'browser-fixture.db'),connect_args={'check_same_thread':False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(SKU,'p13-sku'):
        db.add(SKU(id='p13-sku',tenant_id='fixture',code='NP-13',name='Гранола с ягодами',category='Завтраки',stock=0,price=200,cost=50))
        db.add(Supplier(id='p13-supplier',tenant_id='fixture',name='Производитель завтраков',country='Россия',language='Русский',lead_days=14,moq=100,pack_size=10))
        db.add(Employee(tenant_id='fixture',subject='fixture-head',name='Тестовый руководитель',roles=['head']))
        for identity,title,status in [('p13-draft','Ореховая паста с какао','draft'),('p13-committee','Гранола без добавленного сахара','committee'),('p13-approved','Ягодные батончики','approved')]:
            db.add(Idea(id=identity,tenant_id='fixture',title=title,concept='Разработка новой линейки завтраков. Проверить спрос и упаковку.',price=200,cost=50,fees_pct=30,min_margin_pct=20,components={}))
            # Explicit synthetic status with no claim of a real company decision.
            db.get(Idea,identity).status=status
        db.add(DevelopmentDossier(id='p13-dossier',tenant_id='fixture',title='Гранола с ягодами · запуск',creator='fixture-head',owner='Руководитель',request_key='fixture-dossier-key',supplier_id='p13-supplier',sku_id='p13-sku',specification='Ягодная гранола. Упаковка 250 г, проверить состав и срок годности.',due_on=str(date.today()+timedelta(days=14))))
        db.add(SupplierSample(id='p13-sample',tenant_id='fixture',supplier_id='p13-supplier',sku_id='p13-sku',request_key='fixture-sample-key',request_hash='a'*64,quantity=2,due_on=date.today()+timedelta(days=7),criteria=['Вкус','Упаковка']))
        db.commit()
@asynccontextmanager
async def lifespan(app):
    yield
    engine.dispose()
app=FastAPI(lifespan=lifespan);app.state.engine=engine
from apps.api.services.request_limits import RequestLimiter, config_from_env
app.state.request_limiter=RequestLimiter(config_from_env({}))

def identity(request:Request):
    role=request.cookies.get('p13-role')
    if role not in ['head','marketplace_manager','designer']:raise HTTPException(401,'Войдите')
    return {'id':'fixture-head' if role=='head' else 'fixture-'+role,'roles':[role],'tenant_id':'fixture','demo':False}
app.dependency_overrides[actor]=identity
class Login(BaseModel):
    login:str
    password:str
@app.post('/auth/local/login')
def login(body:Login,response:Response):
    role={'stand-head':'head','stand-manager':'marketplace_manager','stand-designer':'designer'}.get(body.login)
    if role is None:raise HTTPException(401)
    token='p13-fixture-'+role
    with Session(engine) as db:
        digest=sha256(token.encode()).hexdigest()
        row=db.get(OIDCSession,digest)
        if row is None: db.add(OIDCSession(token_hash=digest,subject='fixture-head' if role=='head' else 'fixture-'+role,roles=[role],tenant_id='fixture',expires_at=now()+timedelta(hours=1)))
        db.commit()
    response.set_cookie('slim_session',token,httponly=True,samesite='strict')
    response.set_cookie('p13-role',role,httponly=True,samesite='strict')
    return {'ok':True}
@app.get('/notifications/inbox/summary')
def summary():return {'unread':0,'total':0}
app.include_router(router)
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host=os.getenv('P13A_BIND_HOST','127.0.0.2'),port=13115,access_log=False,timeout_graceful_shutdown=3))
import threading, time
def stop_watch():
    while not (base/'stop-fixture').exists(): time.sleep(.2)
    server.should_exit=True
threading.Thread(target=stop_watch,daemon=True).start()
server.run()
