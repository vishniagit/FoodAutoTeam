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
assert str(base).startswith('/tmp/codex-N11-')
os.environ.update(DISCOVERY_PROVIDER='codex',DISCOVERY_TENANT_ID='fixture',PACKAGING_CODEX_DIR=str(base/'codex'),PACKAGING_CODEX_TENANT_ID='fixture',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',DEMO_MODE='false',TELEGRAM_REPORT_MENU_ENABLED='false')
def blocked(*_args,**_kwargs):raise AssertionError('Fixture backend cannot open outbound connections')
socket.create_connection=blocked;socket.socket.connect=blocked
from fastapi import FastAPI, Request, Response, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import BaseModel
from apps.api.main import app as full_app  # registers model metadata
from apps.api.models import Base, SKU, Task, Approval, OIDCSession, now
from apps.api.workspace_models import Idea, Supplier, Employee
from apps.api.discovery_models import DevelopmentDossier, DiscoveryPolicy
from apps.api.sample_models import SupplierSample
from apps.api.domains.platform_v3 import router
from apps.api.security import actor
from apps.api.platform_models import PlatformUserPrefs
engine=create_engine('sqlite:///'+str(base/'browser-fixture.db'),connect_args={'check_same_thread':False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(SKU,'n11-sku'):
        db.add(SKU(id='n11-sku',tenant_id='fixture',code='NP-13',name='Гранола с ягодами',category='Завтраки',stock=0,price=200,cost=50))
        db.add(Supplier(id='n11-supplier',tenant_id='fixture',name='Производитель завтраков',country='Россия',language='Русский',lead_days=14,moq=100,pack_size=10))
        db.add(Employee(tenant_id='fixture',subject='fixture-head',name='Тестовый руководитель',roles=['head']))
        db.add_all([Employee(id='n11-manager',tenant_id='fixture',subject='fixture-marketplace_manager',name='Тестовый менеджер',roles=['marketplace_manager']),
            Employee(id='n11-designer',tenant_id='fixture',subject='fixture-designer',name='Тестовый дизайнер',roles=['designer']),
            Employee(id='n11-admin',tenant_id='fixture',subject='fixture-admin',name='Тестовый администратор',roles=['admin']),
            Task(id='n11-task',tenant_id='fixture',title='Проверить вложение N11',role='marketplace_manager',due_at=now()+timedelta(days=1)),
            Approval(id='n11-approval',tenant_id='fixture',title='Согласование упаковки N11',requester='fixture-head',requester_roles=['head'],template_id='fixture-template',route=['head'],object_type='proposal'),
            DiscoveryPolicy(tenant_id='fixture',enabled=True,monthly_runs=100,monthly_budget=1000,run_reserve=1)])

        for identity,title,status in [('n11-draft','Ореховая паста с какао','draft'),('n11-committee','Гранола без добавленного сахара','committee'),('n11-approved','Ягодные батончики','approved')]:
            db.add(Idea(id=identity,tenant_id='fixture',title=title,concept='Разработка новой линейки завтраков. Проверить спрос и упаковку.',price=200,cost=50,fees_pct=30,min_margin_pct=20,components={}))
            # Explicit synthetic status with no claim of a real company decision.
            db.get(Idea,identity).status=status
        db.add(DevelopmentDossier(id='n11-dossier',tenant_id='fixture',title='Гранола с ягодами · запуск',creator='fixture-head',owner='Руководитель',request_key='fixture-dossier-key',supplier_id='n11-supplier',sku_id='n11-sku',specification='Ягодная гранола. Упаковка 250 г, проверить состав и срок годности.',due_on=str(date.today()+timedelta(days=14))))
        db.add(SupplierSample(id='n11-sample',tenant_id='fixture',supplier_id='n11-supplier',sku_id='n11-sku',request_key='fixture-sample-key',request_hash='a'*64,quantity=2,due_on=date.today()+timedelta(days=7),criteria=['Вкус','Упаковка']))
        from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
        from apps.api.competition_models import CompetitionWatch, CompetitionObservation
        from apps.api.workspace_models import DesignAsset, DesignProject
        from uuid import uuid4
        from apps.api.ai_models import AIRouteConfig
        db.add(AIRouteConfig(tenant_id='fixture', task_code='idea_research', data_class='internal', provider='codex', model='mock', region='foreign', enabled=True))
        db.add(MarketplaceAccount(id='n11-account', tenant_id='fixture', provider='wb', label='WB', account_key='fixture', secret_ref='fixture'))
        db.add(MarketplaceOffer(id='n11-offer', tenant_id='fixture', account_id='n11-account', external_sku='1001', name='Гранола с ягодами', sku_id='n11-sku'))
        db.add(CompetitionWatch(id='n11-watch',tenant_id='fixture',offer_id='n11-offer',provider='wb',seller='Ягодная мастерская',url='https://www.wildberries.ru/catalog/123/detail.aspx',region='Москва',unit='piece',own_quantity=1,rival_quantity=1,source_key='a'*64))
        for i,price in enumerate([349,359,329]):
            db.add(CompetitionObservation(id='n11-obs-'+str(i),tenant_id='fixture',watch_id='n11-watch',request_key='fixture-obs-'+str(i),observed_at=now()-timedelta(days=3-i),price=price,available=True,condition='regular',actor='fixture-head'))
        # Existing saved packaging variants; nothing is generated by this server.
        import struct, zlib
        def chunk(k,v): return struct.pack('>I',len(v))+k+v+struct.pack('>I',zlib.crc32(k+v)&0xffffffff)
        for i in range(3):
            rgb=[b'\x40\x85\x68',b'\xbd\x91\x61',b'\x80\x62\x95'][i]
            image=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',32,40,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+rgb*32)*40))+chunk(b'IEND',b'')
            db.add(DesignAsset(id='n11-image-'+str(i),tenant_id='fixture',sku_id='n11-sku',name='Концепция '+str(i+1),kind='render',rights='Синтетический образец N11',data=image,width=32,height=40,sha256=sha256(image).hexdigest(),creator='fixture-designer'))
            db.add(DesignProject(id='n11-project-'+str(i),tenant_id='fixture',sku_id='n11-sku',preset_id='legacy-preset',source_asset_id='n11-image-'+str(i),result_asset_id='n11-image-'+str(i),title='Ягодная гранола · вариант '+str(i+1),brief='AI упаковка · запуск '+str(uuid4())+'\nТестовый бриф N11',settings={},status='draft'))
        from apps.api.ai_job_models import AIJob
        db.add(AIJob(id='n11-research-result',tenant_id='fixture',task_code='idea_research',subject_type='idea',subject_id='n11-draft:1',requested_by='fixture-head',roles=['head'],idempotency_key='fixture-result',status='done',result={'summary':'Проверить спрос на новую пасту по сохранённым источникам','risks':['Недостаточно наблюдений'],'next_steps':['Сравнить конкурентов'],'missing':['Рейтинг конкурентов']},rating=4))
        db.commit()
@asynccontextmanager
async def lifespan(app):
    yield
    engine.dispose()
app=FastAPI(lifespan=lifespan);app.state.engine=engine
from apps.api.services.request_limits import RequestLimiter, config_from_env
app.state.request_limiter=RequestLimiter(config_from_env({}))

def identity(request:Request):
    role=request.cookies.get('n11-role')
    if role not in ['head','admin','marketplace_manager','designer']:raise HTTPException(401,'Войдите')
    return {'id':'fixture-head' if role=='head' else 'fixture-'+role,'roles':[role],'tenant_id':request.cookies.get('n11-tenant','fixture'),'demo':False}
app.dependency_overrides[actor]=identity
class Login(BaseModel):
    login:str
    password:str
@app.post('/auth/local/login')
def login(body:Login,response:Response):
    empty=body.login=='stand-empty'
    role={'stand-empty':'head','stand-head':'head','stand-manager':'marketplace_manager','stand-designer':'designer','stand-admin':'admin'}.get(body.login)
    if role is None:raise HTTPException(401)
    token='n11-fixture-'+role+('-empty' if empty else '')
    with Session(engine) as db:
        digest=sha256(token.encode()).hexdigest()
        row=db.get(OIDCSession,digest)
        if row is None: db.add(OIDCSession(token_hash=digest,subject='fixture-head' if role=='head' else 'fixture-'+role,roles=[role],tenant_id='empty' if empty else 'fixture',expires_at=now()+timedelta(hours=1)))
        tenant='empty' if empty else 'fixture'
        subject='fixture-head' if role=='head' else 'fixture-'+role
        if db.get(PlatformUserPrefs,(tenant,subject)) is None:
            db.add(PlatformUserPrefs(tenant_id=tenant,subject=subject,prefs={'help_progress':{'shell-v1':'skipped','new-products-v1':'skipped','editor-v1':'skipped'}}))
        db.commit()
    response.set_cookie('slim_session',token,httponly=True,samesite='strict')
    response.set_cookie('n11-role',role,httponly=True,samesite='strict')
    response.set_cookie('n11-tenant','empty' if empty else 'fixture',httponly=True,samesite='strict')
    return {'ok':True}
@app.get('/notifications/inbox/summary')
def summary():return {'unread':0,'total':0}
app.include_router(router)

# Queue admission only: no discovery worker and no Codex process.
from apps.api.services import discovery, codex_runner
discovery.configuration=lambda *_:(True,{})
codex_runner.enabled=lambda:True
codex_runner.state=lambda *_:None
codex_runner.start=lambda *_:None
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host=os.getenv('N11_BIND_HOST','127.0.0.1'),port=13181,access_log=False,timeout_graceful_shutdown=3))
import threading, time
def stop_watch():
    while not (base/'stop-fixture').exists(): time.sleep(.2)
    server.should_exit=True
threading.Thread(target=stop_watch,daemon=True).start()
server.run()
