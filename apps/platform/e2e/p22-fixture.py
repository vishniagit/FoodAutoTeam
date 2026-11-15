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
assert str(base).startswith('/tmp/codex-P22-')
os.environ.update(DISCOVERY_PROVIDER='codex',DISCOVERY_TENANT_ID='fixture',PACKAGING_CODEX_DIR=str(base/'codex'),PACKAGING_CODEX_TENANT_ID='fixture',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',DEMO_MODE='false',TELEGRAM_REPORT_MENU_ENABLED='false')
def blocked(*_args,**_kwargs):raise AssertionError('Fixture backend cannot open outbound connections')
socket.create_connection=blocked;socket.socket.connect=blocked
from fastapi import FastAPI, Request, Response, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import BaseModel
from apps.api.main import app as full_app
from apps.api.models import Base, SKU, Task, Approval, OIDCSession, now
from apps.api.workspace_models import Idea, Supplier, Employee
from apps.api.discovery_models import DevelopmentDossier, DiscoveryPolicy
from apps.api.sample_models import SupplierSample
from apps.api.domains.platform_v3 import router
from apps.api.security import actor
engine=create_engine('sqlite:///'+str(base/'browser-fixture.db'),connect_args={'check_same_thread':False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(SKU,'p22-sku'):
        db.add(SKU(id='p22-sku',tenant_id='fixture',code='NP-13',name='Гранола с ягодами',category='Завтраки',stock=0,price=200,cost=50))
        db.add(Supplier(id='p22-supplier',tenant_id='fixture',name='Производитель завтраков',country='Россия',language='Русский',lead_days=14,moq=100,pack_size=10))
        db.add(Employee(tenant_id='fixture',subject='fixture-head',name='Тестовый руководитель',roles=['head']))
        db.add_all([Employee(id='p22-manager',tenant_id='fixture',subject='fixture-marketplace_manager',name='Тестовый менеджер',roles=['marketplace_manager']),
            Employee(id='p22-designer',tenant_id='fixture',subject='fixture-designer',name='Тестовый дизайнер',roles=['designer']),
            Employee(id='p22-admin',tenant_id='fixture',subject='fixture-admin',name='Тестовый администратор',roles=['admin']),
            Task(id='p22-task',tenant_id='fixture',title='Проверить вложение P22',role='marketplace_manager',due_at=now()+timedelta(days=1)),
            Approval(id='p22-approval',tenant_id='fixture',title='Согласование упаковки P22',requester='fixture-head',requester_roles=['head'],template_id='fixture-template',route=['head'],object_type='proposal'),
            DiscoveryPolicy(tenant_id='fixture',enabled=True,monthly_runs=100,monthly_budget=1000,run_reserve=1)])

        for identity,title,status in [('p22-draft','Ореховая паста с какао','draft'),('p22-committee','Гранола без добавленного сахара','committee'),('p22-approved','Ягодные батончики','approved')]:
            db.add(Idea(id=identity,tenant_id='fixture',title=title,concept='Разработка новой линейки завтраков. Проверить спрос и упаковку.',price=200,cost=50,fees_pct=30,min_margin_pct=20,components={}))
            # Explicit synthetic status with no claim of a real company decision.
            db.get(Idea,identity).status=status
        db.add(DevelopmentDossier(id='p22-dossier',tenant_id='fixture',title='Гранола с ягодами · запуск',creator='fixture-head',owner='Руководитель',request_key='fixture-dossier-key',supplier_id='p22-supplier',sku_id='p22-sku',specification='Ягодная гранола. Упаковка 250 г, проверить состав и срок годности.',due_on=str(date.today()+timedelta(days=14))))
        db.add(SupplierSample(id='p22-sample',tenant_id='fixture',supplier_id='p22-supplier',sku_id='p22-sku',request_key='fixture-sample-key',request_hash='a'*64,quantity=2,due_on=date.today()+timedelta(days=7),criteria=['Вкус','Упаковка']))
        db.commit()
@asynccontextmanager
async def lifespan(app):
    yield
    engine.dispose()
app=FastAPI(lifespan=lifespan);app.state.engine=engine
from apps.api.services.request_limits import RequestLimiter, config_from_env
app.state.request_limiter=RequestLimiter(config_from_env({}))

def identity(request:Request):
    role=request.cookies.get('p22-role')
    if role not in ['head','admin','marketplace_manager','designer']:raise HTTPException(401,'Войдите')
    return {'id':'fixture-head' if role=='head' else 'fixture-'+role,'roles':[role],'tenant_id':'fixture','demo':False}
app.dependency_overrides[actor]=identity
class Login(BaseModel):
    login:str
    password:str
@app.post('/auth/local/login')
def login(body:Login,response:Response):
    role={'stand-head':'head','stand-manager':'marketplace_manager','stand-designer':'designer','stand-admin':'admin'}.get(body.login)
    if role is None:raise HTTPException(401)
    token='p22-fixture-'+role
    with Session(engine) as db:
        digest=sha256(token.encode()).hexdigest()
        row=db.get(OIDCSession,digest)
        if row is None: db.add(OIDCSession(token_hash=digest,subject='fixture-head' if role=='head' else 'fixture-'+role,roles=[role],tenant_id='fixture',expires_at=now()+timedelta(hours=1)))
        db.commit()
    response.set_cookie('slim_session',token,httponly=True,samesite='strict')
    response.set_cookie('p22-role',role,httponly=True,samesite='strict')
    return {'ok':True}
@app.get('/notifications/inbox/summary')
def summary():return {'unread':0,'total':0}
app.include_router(router)

# Only synthetic providers. All sockets are blocked above, including Codex access.
from apps.api.services import discovery, codex_runner
from apps.api.domains import packaging_ai
from decimal import Decimal
import threading, time, struct, zlib, base64
from uuid import UUID

discovery.configuration=lambda *_:(True,{})
class MockDiscovery:
    estimated_cost=Decimal(0)
    def __init__(self,*_):pass
    def close(self):pass
    def search(self,brief):return [{'url':'https://example.com/granola','title':'Гранола в стакане','excerpt':'Гранола в стакане — порционный завтрак с ягодами.','kind':'ai_web_search'}]
    def extract(self,brief,sources):return [{'name':sources[0]['title'],'source_url':sources[0]['url'],'summary':sources[0]['excerpt'],'facts':[],'unknowns':['Цена требует проверки']}]

def png():
    def chunk(kind,value):return struct.pack('>I',len(value))+kind+value+struct.pack('>I',zlib.crc32(kind+value)&0xffffffff)
    data=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1200,1500,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\x40\x85\x68'*1200)*1500))+chunk(b'IEND',b'')
    return 'data:image/png;base64,'+base64.b64encode(data).decode()

codex_runner.enabled=lambda:True
codex_runner.state=lambda *_:None
def mock_start(tenant,request_id,user):
    def complete():
        time.sleep(.3)
        with Session(engine) as db:
            packaging_ai.codex_complete(UUID(str(request_id)),packaging_ai.CodexResult(images=[png()]),user,db)
    threading.Thread(target=complete,daemon=True).start()
codex_runner.start=mock_start

def research_worker():
    while not (base/'stop-fixture').exists():
        discovery.tick(engine,MockDiscovery)
        time.sleep(.3)
threading.Thread(target=research_worker,daemon=True).start()
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host=os.getenv('P22_BIND_HOST','127.0.0.1'),port=13131,access_log=False,timeout_graceful_shutdown=3))
import threading, time
def stop_watch():
    while not (base/'stop-fixture').exists(): time.sleep(.2)
    server.should_exit=True
threading.Thread(target=stop_watch,daemon=True).start()
server.run()
