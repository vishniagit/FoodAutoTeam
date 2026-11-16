"""A9 private SQLite API. Real routes/auth; MockProvider + ai_jobs.run, no general worker."""
import asyncio
import os
from pathlib import Path
import shutil
import socket
import sys
from decimal import Decimal
from datetime import date
ROOT = Path(__file__).resolve().parents[3]
WORK = Path('/tmp/codex-A9-api')
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
os.environ.update(DATABASE_URL='sqlite:///' + str(WORK / 'fixture.db'), AUTO_MIGRATE='false',
                  WEB_ORIGIN='http://127.0.0.1:13182', COOKIE_SECURE='false', PLATFORM_MODE='true',
                  DEMO_MODE='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
                  TMPDIR=str(WORK), TELEGRAM_REPORT_MENU_ENABLED='false', MP_CATALOG_SYNC_ENABLED='false')
from fastapi import Request
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
import uvicorn
from apps.api.main import app
from apps.api.models import Base
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.ai_models import AIRouteConfig
from apps.api.ai_job_models import AIJob
from apps.api.opex_models import OpexEntry
from apps.api.services import ai_jobs, platform_snapshots, cash_ledger, local_auth
from apps.api.services.ai_gateway import ProviderResult
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from test_platform_api_core import populated
from test_report_ask import GOOD

class MockProvider:
    name = 'mock'
    region = 'local'
    async def invoke(self, request, model):
        with Session(app.state.engine) as db:
            job = db.scalar(select(AIJob).where(AIJob.id == request.idempotency_key.split(':')[1]))
            if job.task_code == 'nl_report_query':
                payload = {**GOOD, 'title': 'Выручка A9 по площадкам', 'explanation': 'Выручка за октябрь по каждой площадке.',
                           'assumptions': ['Использован последний полный месяц.']}
            elif job.task_code == 'expense_classify':
                payload = {'items': [{'id':'a9-expense', 'category_code':'design', 'confidence':'high', 'reason':'Печать этикеток'}]}
            elif job.task_code == 'table_ai_cell':
                from apps.api.ai_table_models import AICellRun
                payload = {'items':[{'row_id':r.row_id, 'value':'Краткий ответ A9'} for r in db.scalars(select(AICellRun).where(AICellRun.job_id == job.id))]}
            else: raise AssertionError('Unexpected mock task: '+job.task_code)
        return ProviderResult(payload=payload, cost=Decimal(0), tokens=1)


def forbidden(*args, **kwargs): raise AssertionError('A9 API outbound networking forbidden')


def main():
    with socket.socket() as probe: probe.bind(('127.0.0.1', 13183))
    WORK.mkdir(exist_ok=True)
    engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine); populated.__wrapped__(engine)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    with Session(engine) as db:
        cash_ledger.seed(db,'pa1')
        for role in ('head','marketplace_manager','designer','admin'):
            account = LocalAccount(tenant_id='pa1', login='a9-'+role, roles=[role], password_hash=local_auth.hash_password('A9-fixture-password-2026'))
            db.add(account);db.flush()
            db.add(Employee(tenant_id='pa1',name='A9 '+role,subject='local:'+account.id,roles=[role]))
        for task in ('nl_report_query','expense_classify','table_ai_cell'):
            db.add(AIRouteConfig(tenant_id='pa1',task_code=task,data_class='internal',provider='mock',model='mock',enabled=True))
        db.add(OpexEntry(id='a9-expense',tenant_id='pa1',day=date(2026,11,2),period=date(2026,11,1),amount=Decimal('123.45'),
                         category='',category_code='',kind='unclassified',counterparty='Типография A9',note='Печать этикеток',created_by='fixture'))
        db.commit()
    factory = sessionmaker(engine)
    @app.middleware('http')
    async def run_fixture_jobs(request: Request, call_next):
        response = await call_next(request)
        if request.method == 'POST' and response.status_code == 202:
            while True:
                with factory() as db: identity = ai_jobs.claim(db)
                if not identity: break
                await ai_jobs.run(factory, {'mock':MockProvider()}, identity)
        if response.status_code == 503:
            from apps.api.platform_snapshot_models import PlatformReadSnapshot
            with factory() as db:
                keys = [(r.tenant_id,r.kind,r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.payload.is_(None)))]
            for key in keys: platform_snapshots.refresh(engine,key)
        return response
    socket.create_connection = forbidden; socket.socket.connect = forbidden
    stop = Path('/tmp/codex-A9-work/stop-api')
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1',port=13183,access_log=False,lifespan='off',timeout_graceful_shutdown=2))
    async def serve():
        async def watch():
            while not stop.exists(): await asyncio.sleep(.25)
            server.should_exit = True
        watcher = asyncio.create_task(watch())
        try: await server.serve()
        finally: watcher.cancel()
    try: asyncio.run(serve())
    finally: engine.dispose(); shutil.rmtree(WORK)

def reset_expense():
    assert WORK == Path('/tmp/codex-A9-api') and (WORK / 'fixture.db').is_file()
    engine = create_engine(os.environ['DATABASE_URL'])
    with Session(engine) as db:
        row = db.get(OpexEntry, 'a9-expense')
        assert row is not None and row.tenant_id == 'pa1'
        row.kind, row.category_code, row.category, row.review = 'unclassified', '', '', True
        row.version += 1
        db.commit()
    engine.dispose()

if __name__ == '__main__':
    if sys.argv[1:] == ['--reset-expense']: reset_expense()
    else: main()
