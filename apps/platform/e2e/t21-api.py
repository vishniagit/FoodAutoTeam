"""T21 private SQLite stand (API :13211, UI :13210). Real routes/auth; table AI answers come from
apps.api.services.ai_table_mock through the real gateway checks; no outbound network."""
import asyncio
import os
from pathlib import Path
import shutil
import socket
import sys
from decimal import Decimal
ROOT = Path(__file__).resolve().parents[3]
WORK = Path('/tmp/claude-T21-api')
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
os.environ.update(DATABASE_URL='sqlite:///' + str(WORK / 'fixture.db'), AUTO_MIGRATE='false',
                  WEB_ORIGIN='http://127.0.0.1:13210', COOKIE_SECURE='false', PLATFORM_MODE='true',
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
from apps.api.ai_table_models import AITable, AITableColumn, AITableRow
from apps.api.services import ai_jobs, ai_table_ai, local_auth
from apps.api.services.ai_gateway import ProviderResult
from apps.api.services.ai_table_mock import answer
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from test_platform_api_core import populated

TENANT, PASSWORD = 'pa1', 'T21-fixture-password-2026'
REVIEWS = [('Пришёл раздавленный, упаковка порвана', 1), ('Очень вкусно, возьму ещё', 5), ('Сухой, мало орехов', 3),
           ('Пишите на ivan@example.com, курьер опоздал', 2), ('Сладковато, но съедобно', 4), ('Нормально', 4)]


class MockProvider:
    name = 'mock'
    region = 'local'
    async def invoke(self, request, model):
        with Session(app.state.engine) as db:
            job = db.scalar(select(AIJob).where(AIJob.id == request.idempotency_key.split(':')[1]))
            if job.task_code != 'table_ai_cell': raise AssertionError('Unexpected mock task: ' + job.task_code)
        return ProviderResult(payload=answer(request.input_text), cost=Decimal(0), tokens=1)


def forbidden(*args, **kwargs): raise AssertionError('T21 API outbound networking forbidden')


def seed(db, owner):
    table = AITable(tenant_id=TENANT, name='Анализ отзывов', description='T21 стенд', owner=owner,
                    acl={'read': ['head', 'marketplace_manager', 'admin'], 'write': ['head', 'marketplace_manager', 'admin']})
    db.add(table); db.flush()
    columns = [('text', 'Отзыв', 'text', {}), ('rating', 'Оценка', 'number', {}),
               ('tone', 'Тональность', 'ai', {'kind': 'classify', 'inputs': ['text'], 'instruction': 'Тональность отзыва',
                                             'choices': ['Негатив', 'Нейтрально', 'Позитив']}),
               ('themes', 'Темы', 'ai', {'kind': 'tags', 'inputs': ['text'], 'max_tags': 3,
                                        'choices': ['Вкус', 'Текстура', 'Упаковка', 'Доставка', 'Цена']}),
               ('gist', 'Суть проблемы', 'ai', {'kind': 'summarize', 'inputs': ['text'], 'max_length': 120,
                                               'run_filter': [{'key': 'rating', 'op': 'lte', 'value': '3'}]})]
    for position, (key, title, kind, config) in enumerate(columns):
        db.add(AITableColumn(tenant_id=TENANT, table_id=table.id, key=key, title=title, type=kind, config=config, position=position))
    for position, (text, rating) in enumerate(REVIEWS, 1):
        db.add(AITableRow(tenant_id=TENANT, table_id=table.id, cells={'text': text, 'rating': str(rating)}, position=position,
                          created_by=owner, updated_by=owner, version=1))


def main():
    with socket.socket() as probe: probe.bind(('127.0.0.1', 13211))
    WORK.mkdir(exist_ok=True)
    engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine); populated.__wrapped__(engine)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    with Session(engine) as db:
        owner = None
        for role in ('head', 'marketplace_manager', 'viewer', 'admin'):
            account = LocalAccount(tenant_id=TENANT, login='t21-' + role, roles=[role], password_hash=local_auth.hash_password(PASSWORD))
            db.add(account); db.flush()
            db.add(Employee(tenant_id=TENANT, name='T21 ' + role, subject='local:' + account.id, roles=[role]))
            owner = owner or 'local:' + account.id
        db.add(AIRouteConfig(tenant_id=TENANT, task_code='table_ai_cell', data_class='internal', provider='mock', model='mock', enabled=True))
        seed(db, owner)
        db.commit()
    factory = sessionmaker(engine)

    @app.middleware('http')
    async def run_fixture_jobs(request: Request, call_next):
        response = await call_next(request)
        if request.method == 'POST' and response.status_code == 202:
            while True:
                with factory() as db: identity = ai_jobs.claim(db)
                if not identity: break
                await ai_jobs.run(factory, {'mock': MockProvider()}, identity)
        return response
    socket.create_connection = forbidden; socket.socket.connect = forbidden
    stop = WORK / 'stop-api'
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13211, access_log=False, lifespan='off', timeout_graceful_shutdown=2))

    async def serve():
        async def watch():
            while not stop.exists():
                await asyncio.sleep(.5)
                with factory() as db: ai_table_ai.release_deferred(db)
            server.should_exit = True
        watcher = asyncio.create_task(watch())
        try: await server.serve()
        finally: watcher.cancel()
    try: asyncio.run(serve())
    finally: engine.dispose(); shutil.rmtree(WORK)


if __name__ == '__main__':
    main()
