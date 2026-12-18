"""X14 disposable SQLite fixture, with an injected local mapping runner. No stand credentials, workers or outbound I/O."""
import os
import sys
import socket
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith('/tmp/codex-X14-')
base.mkdir(parents=True, exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///'+str(base/'browser.db'), PLATFORM_MODE='true', DEMO_MODE='false',
    MARKETPLACE_TENANT_ID='x14', WEB_ORIGIN='http://127.0.0.1:13200', COOKIE_SECURE='false',
    TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def blocked(*args, **kwargs):
    raise AssertionError('X14 fixture forbids outbound connections')


socket.socket.connect = blocked
socket.create_connection = blocked
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, Task, SKU, now
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(LocalAccount, 'x14-admin'):
        password = hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])
        for key, role, name in [('admin', 'admin', 'Алексей Администратор'), ('head', 'head', 'Анна Руководитель'),
                                ('manager', 'marketplace_manager', 'Мария Менеджер'), ('logistician', 'logistician', 'Лев Логист'),
                                ('assistant', 'designer', 'София Ассистент')]:
            db.add(LocalAccount(id='x14-'+key, tenant_id='x14', login='x14-'+key, roles=[role], password_hash=password))
            db.add(Employee(id='employee-'+key, tenant_id='x14', subject='local:x14-'+key, name=name, roles=[role]))
            db.add(PlatformUserPrefs(tenant_id='x14', subject='local:x14-'+key, prefs={'theme': 'light', 'appearance_v6': True,
                'accent': 'graphite', 'reduced_motion': True, 'open_tabs': [], 'help_progress': {s+'-v1': 'skipped' for s in ('shell','team','settings','finance','tasks','day')}}))
        db.add(Task(id='x14-logistics-task', tenant_id='x14', title='Проверить приход поставки', role='logistician', source='manual', status='open', assignee_id='employee-logistician'))
        from apps.api.services.cash_ledger import seed
        seed(db, 'x14')
        from apps.api.ai_models import AIRouteConfig
        from apps.api.opex_models import CashPayrollGrant
        from hashlib import sha256
        db.add(AIRouteConfig(tenant_id='x14',task_code='import_mapping',data_class='internal',provider='local_fixture',region='local',enabled=True))
        db.add(CashPayrollGrant(tenant_id='x14',subject_hash=sha256(b'local:x14-head').hexdigest(),source_ref='Synthetic browser fixture'))
        for code,category in [('X14-001','Категория А'),('X14-002','Категория Б')]:
            db.add(SKU(id=code,tenant_id='x14',code=code,name='Синтетический товар '+code,category=category,brand='SlimTeam',price=200,cost=10,stock=1))
        db.commit()


@asynccontextmanager
async def lifespan(application):
    application.state.engine = engine
    application.state.request_limiter = RequestLimiter(config_from_env({}))
    application.state.request_metrics = RequestMetrics()
    application.state.request_body_limit = 2*1024*1024
    application.state.document_upload_body_limit = 28*1024*1024
    # Warm genuine local homepage projections; no background workers run.
    from apps.api.services import platform_snapshots, insights_v3, insight_analyses
    from apps.api.platform_snapshot_models import PlatformReadSnapshot
    from fastapi import HTTPException
    for key in ('admin','head','manager','logistician','assistant'):
        for reader in (insights_v3.read, insight_analyses.read):
            with Session(engine) as db:
                user = platform_snapshots.current_actor(db, 'local:x14-'+key, 'x14')
                try: reader(db, user)
                except HTTPException as error:
                    if error.status_code != 503: raise
    with Session(engine) as db:
        keys = [(r.tenant_id,r.kind,r.key) for r in db.scalars(select(PlatformReadSnapshot))]
    for key in keys: platform_snapshots.refresh(engine, key)
    import asyncio
    from sqlalchemy.orm import sessionmaker
    from apps.api.ai_job_models import AIJob
    from apps.api.services import ai_jobs
    from apps.api.services.ai_gateway import ProviderResult
    import json
    class Mock:
        name='local_fixture';region='local'
        async def invoke(self,request,model):
            facts=json.loads(request.input_text.rsplit('\n',1)[-1])
            return ProviderResult(payload={'columns':[{'column':c['column'],'field':'amount','confidence':.96,'why':'Денежное значение'}
                for c in facts['headers'] if c['header'].casefold() in ('денег','к оплате')]},cost=0)
    finished=threading.Event()
    def worker():
        sessions=sessionmaker(bind=engine)
        while not finished.wait(.2):
            with Session(engine) as db:
                jobs=list(db.scalars(select(AIJob.id).where(AIJob.status=='queued')))
            for job in jobs: asyncio.run(ai_jobs.run(sessions,{'local_fixture':Mock()},job))
    thread=threading.Thread(target=worker,daemon=True);thread.start()
    yield
    finished.set();thread.join(timeout=3)
    engine.dispose()


app.router.lifespan_context = lifespan
if __name__ == '__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13201, access_log=False, timeout_graceful_shutdown=3))
    def stop():
        while not (base/'stop-api').exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    server.run()
