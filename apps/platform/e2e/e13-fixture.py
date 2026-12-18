"""E13 disposable SQLite fixture. No stand credentials, workers or outbound I/O."""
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
assert str(base).startswith('/tmp/codex-E13-')
base.mkdir(parents=True, exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///'+str(base/'browser.db'), PLATFORM_MODE='true', DEMO_MODE='false',
    MARKETPLACE_TENANT_ID='e13', WEB_ORIGIN='http://127.0.0.1:13198', COOKIE_SECURE='false',
    TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def blocked(*args, **kwargs):
    raise AssertionError('E13 fixture forbids outbound connections')


socket.socket.connect = blocked
socket.create_connection = blocked
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, Task, now
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(LocalAccount, 'e13-admin'):
        password = hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])
        for key, role, name in [('admin', 'admin', 'Алексей Администратор'), ('head', 'head', 'Анна Руководитель'),
                                ('manager', 'marketplace_manager', 'Мария Менеджер'), ('logistician', 'logistician', 'Лев Логист'),
                                ('assistant', 'designer', 'София Ассистент')]:
            db.add(LocalAccount(id='e13-'+key, tenant_id='e13', login='e13-'+key, roles=[role], password_hash=password))
            db.add(Employee(id='employee-'+key, tenant_id='e13', subject='local:e13-'+key, name=name, roles=[role]))
            db.add(PlatformUserPrefs(tenant_id='e13', subject='local:e13-'+key, prefs={'theme': 'light', 'appearance_v6': True,
                'accent': 'graphite', 'reduced_motion': True, 'open_tabs': [], 'help_progress': {s+'-v1': 'skipped' for s in ('shell','team','settings','finance','tasks','day')}}))
        db.add(Task(id='e13-logistics-task', tenant_id='e13', title='Проверить приход поставки', role='logistician', source='manual', status='open', assignee_id='employee-logistician'))
        from apps.api.services.cash_ledger import seed
        seed(db, 'e13')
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
                user = platform_snapshots.current_actor(db, 'local:e13-'+key, 'e13')
                try: reader(db, user)
                except HTTPException as error:
                    if error.status_code != 503: raise
    with Session(engine) as db:
        keys = [(r.tenant_id,r.kind,r.key) for r in db.scalars(select(PlatformReadSnapshot))]
    for key in keys: platform_snapshots.refresh(engine, key)
    yield
    engine.dispose()


app.router.lifespan_context = lifespan
if __name__ == '__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13199, access_log=False, timeout_graceful_shutdown=3))
    def stop():
        while not (base/'stop-api').exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    server.run()
