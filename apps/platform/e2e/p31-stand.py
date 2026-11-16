"""P31 localhost-only stand. All acceptance writes live in a rolled-back private schema.

--read-existing is for before/after screenshots only, before the new nullable
migration is applied. Existing stand tables and all marketplace transports stay untouched.
"""
from contextlib import asynccontextmanager
from datetime import timedelta
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import sys
from threading import Lock
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
WORK=Path(os.environ['TMPDIR']).resolve()
assert str(WORK).startswith('/tmp/codex-P31-')
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key,value=line.split('=',1);os.environ[key]=value.strip().strip('"').strip("'")
from sqlalchemy import create_engine,event,select,text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
url=make_url(os.environ['DATABASE_URL'])
assert (url.host,url.port,url.database)==('127.0.0.1',5441,'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false',DEMO_MODE='false',PLATFORM_MODE='true',COOKIE_SECURE='false',
    WEB_ORIGIN='http://127.0.0.1:13168',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='',
    MP_CATALOG_SYNC_ENABLED='false',TELEGRAM_REPORT_MENU_ENABLED='false')
for key in ('TELEGRAM_BOT_TOKEN','TELEGRAM_REPORT_CHAT_IDS'):os.environ.pop(key,None)
connect=socket.socket.connect

def local(self,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1'):
        raise AssertionError('P31 forbids external connections')
    return connect(self,address)
socket.socket.connect=local
from alembic import command
from alembic.config import Config
from apps.api.main import app
from apps.api.models import Audit,Base,Task,SKU,now
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.security import db_session
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter,config_from_env
from apps.api.services.request_metrics import RequestMetrics
engine=create_engine(url)
connection=engine.connect(); transaction=connection.begin()
revision=connection.scalar(text('SELECT version_num FROM public.alembic_version'))
settings=Config(str(ROOT/'alembic.ini'));settings.attributes['connection']=connection
schema='codex_p31_'+uuid4().hex
original_schema=engine.dialect.default_schema_name
private='--read-existing' not in sys.argv
fixture_path=WORK/'fixture.json'
try:
    transaction.rollback();transaction=connection.begin()
    connection.execute(text('SET TRANSACTION READ ONLY'))
    try:command.check(settings)
    except Exception as error:
        (WORK/'stand-readonly-check.json').write_text(json.dumps({'read_only':True,'revision':revision,'result':type(error).__name__,'pending':'p31a6b7c8d9e'}))
    transaction.rollback();transaction=connection.begin()
    if private:
        connection.execute(text(f'CREATE SCHEMA {schema}'));connection.execute(text(f'SET LOCAL search_path TO {schema}'))
        engine.dialect.default_schema_name=schema
        Base.metadata.create_all(connection)
        # Verify both directions of this migration against the predecessor shape.
        connection.execute(text('ALTER TABLE tasks ALTER COLUMN due_at SET NOT NULL'))
        command.stamp(settings,'f5a6b7c8d9e0');command.upgrade(settings,'head');command.check(settings)
        command.downgrade(settings,'f5a6b7c8d9e0');command.upgrade(settings,'head');command.check(settings)
        (WORK/'migration.json').write_text(json.dumps({'postgres_roundtrip':True,'alembic_check':'no new upgrade operations','public_tables_changed':False}))
        fixture={'accounts':{},'people':{},'tasks':{}}
        with Session(bind=connection,join_transaction_mode='create_savepoint') as db:
            for role,roles,name in [('head',['head'],'Роман'),('manager',['marketplace_manager'],'Иван'),('designer',['designer'],'Анна')]:
                password=secrets.token_urlsafe(24)
                account=LocalAccount(tenant_id='codex-P31',login='p31-'+role,roles=roles,password_hash=hash_password(password),active=True)
                db.add(account);db.flush()
                person=Employee(id='p31-'+role,tenant_id='codex-P31',name=name,subject='local:'+account.id,roles=roles,active=True)
                db.add(person);fixture['accounts'][role]={'login':account.login,'password':password};fixture['people'][role]=person.id
            db.add(Employee(id='p31-colleague',tenant_id='codex-P31',name='Олег',subject='p31-oleg',roles=['marketplace_manager'],active=True))
            db.add(SKU(id='p31-sku',tenant_id='codex-P31',code='P31-001',name='Гранола',category='Завтраки',stock=10,price=200,cost=50,status='active'))
            for role,roles in [('head',['head']),('manager',['marketplace_manager']),('designer',['designer'])]:
                for i in range(40):
                    identity=f'p31-{role}-{i:02d}'
                    db.add(Task(id=identity,tenant_id='codex-P31',title=f'Проверить карточку {role} · {i:02d}',role=roles[0],source='manual',status='in_progress',
                        assignee_id='p31-'+role,priority='high' if i<3 else 'normal',object_ref='p31-sku',due_at=now()+timedelta(days=i%5-1),
                        sla_snapshot={'platform':{'labels':['карточки','WB','проверка']}}))
                fixture['tasks'][role]=f'p31-{role}-00'
            db.add(Task(id='p31-waiting',tenant_id='codex-P31',title='Ожидает утверждения',role='designer',source='manual',status='waiting',assignee_id='p31-designer',due_at=now()+timedelta(days=1)))
            db.commit()
        fixture_path.write_text(json.dumps(fixture));fixture_path.chmod(0o600)
        mutex=Lock()
        class FixtureSession(Session):
            def close(self):
                super().close()
                if self.info.pop('p31_lock',False):mutex.release()
        def open_session(_engine=None):
            mutex.acquire()
            db=FixtureSession(bind=connection,join_transaction_mode='create_savepoint')
            db.info['p31_lock']=True
            return db
        def session():
            db=open_session()
            try:yield db
            finally:db.close()
        # SSE normally opens a fresh connection per poll. The isolated schema
        # is uncommitted, so use the same locked, real session here as HTTP.
        # stream() closes its initial session before yielding, releasing the lock.
        from apps.api.domains.platform_v3 import events as task_events
        original_events_session=task_events.Session
        task_events.Session=open_session
        app.dependency_overrides[db_session]=session
        @event.listens_for(engine,'begin')
        def read_only(other):other.exec_driver_sql('SET TRANSACTION READ ONLY')
    else:
        assert revision=='f5a6b7c8d9e0', 'Existing-data screenshots require the exact P31 predecessor'
        transaction.rollback()
        # Only authentication and read-only screen operations are used in this mode.
        def session():
            with Session(engine) as db:yield db
        app.dependency_overrides[db_session]=session
    app.state.engine=engine
    app.state.request_limiter=RequestLimiter(config_from_env({}))
    app.state.request_metrics=RequestMetrics()
    stop=WORK/'stop-api';stop.unlink(missing_ok=True)
    async def watch():
        while not stop.exists():await asyncio.sleep(.2)
        server.should_exit=True
    @asynccontextmanager
    async def lifespan(_):
        watcher=asyncio.create_task(watch())
        try:yield
        finally:watcher.cancel()
    app.router.lifespan_context=lifespan
    if '--alembic-check' not in sys.argv:
        import uvicorn
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=13169,access_log=False,timeout_graceful_shutdown=3));server.run()
finally:
    app.dependency_overrides.pop(db_session,None)
    if private and 'original_events_session' in globals():task_events.Session=original_events_session
    if transaction.is_active:transaction.rollback()
    connection.close();engine.dialect.default_schema_name=original_schema
    if private:
        fixture_path.unlink(missing_ok=True)
        with engine.connect() as check:
            assert not check.scalar(text('SELECT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname=:schema)'),{'schema':schema})
            assert check.scalar(text('SELECT version_num FROM public.alembic_version'))==revision
        (WORK/'cleanup.json').write_text(json.dumps({'rolled_back':True,'schema_absent':True,'public_revision_unchanged':True}))
    engine.dispose()
