"""Isolated PP1 browser fixture on :13243, with recorded pages and replayed Codex."""
import asyncio
import hashlib
import json
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-PP1-'):
    raise SystemExit('Expected /tmp/codex-PP1-*')
directory.mkdir(exist_ok=True)
db_url = f'sqlite:///{directory / "stand.sqlite"}'
os.environ.update(DATABASE_URL=db_url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13242',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=db_url, TELEGRAM_REPORT_MENU_ENABLED='false')


def forbidden(*_args, **_kwargs):
    raise AssertionError('External connections are disabled in the PP1 stand')


socket.socket.connect = forbidden
socket.create_connection = forbidden

from sqlalchemy import create_engine, select
from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker
from apps.api.ai_models import AIRouteConfig
from apps.api.connectors import codex_cli
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.models import now
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import ai_jobs, platform_snapshots, supplier_research as service, supplier_research_contracts as s
from apps.api.services import supplier_research_provider as provider, supplier_research_reader as reader
from apps.api.services.ai_codex import CodexProvider
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee, Idea
import uvicorn

HTML = (ROOT / 'tests/fixtures/supplier_research/factory.html').read_text()
URL = 'https://factory.example/products'
NAME = 'Ягодная фабрика'


async def codex(_prompt, *, search, **_options):
    if search:
        await asyncio.sleep(.8)
        return json.dumps({'leads': [{'name': NAME, 'url': URL}]}), {}, [{'url': URL, 'title': NAME}]
    await asyncio.sleep(.8)
    fields = {
        'name': NAME, 'country': 'Россия', 'city': 'Владимир', 'kind': 'Контрактное производство СТМ',
        'product': 'Пектиновый мармелад', 'packaging': 'Упаковка: дой-пак 300 г',
        'moq': 'Минимальная партия: 1 500 шт. для фасовки 300 г',
        'price': 'Цена 120–150 ₽ за дой-пак 300 г от 1 500 шт.',
        'legal_id': 'ИНН 3300000001', 'contact': 'Отдел продаж: sales@factory.example',
    }
    rows = [{'key': key, 'value': value, 'source_id': 's1', 'excerpt': value, 'confidence': 'medium'}
            for key, value in fields.items()]
    return json.dumps({'candidates': [{'name': NAME, 'fields': rows}]}), {}, []


async def page(key, url, title, budget):
    assert url == URL and budget.take()
    text = reader.visible_text(HTML)
    return s.SupplierPage(key=key, requested_url=url, url=url, title=title, status='opened',
                          retrieved_at=now().isoformat(), text=text, content_hash=hashlib.sha256(text.encode()).hexdigest())


codex_cli.run = codex
provider.read_page = page
engine = create_engine(db_url, connect_args={'check_same_thread': False})
sessions = sessionmaker(bind=engine)
migrate(engine)

head = {'id': 'local:pp1-head', 'tenant_id': 'pp1-visual', 'roles': ['head'], 'demo': False}


def seed():
    with Session(engine) as db:
        for code, tenant, roles in (
            ('head', 'pp1-visual', ['head']),
            ('manager', 'pp1-visual', ['marketplace_manager', 'product_manager']),
            ('buyer', 'pp1-flow', ['buyer']),
            ('approver', 'pp1-flow', ['product_manager']),
            ('mp-only', 'pp1-visual', ['marketplace_manager']),
        ):
            identity = f'pp1-{code}'
            db.add(LocalAccount(id=identity, tenant_id=tenant, login=identity, roles=roles,
                                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(tenant_id=tenant, subject=f'local:{identity}', name=identity, roles=roles))
        for tenant in ('pp1-visual', 'pp1-flow'):
            db.add(AIRouteConfig(tenant_id=tenant, task_code=s.TASK, data_class='public', enabled=True,
                                 provider='codex', model='codex', region='foreign', timeout_seconds=300, retries=0))
        for code, tenant, title in (
            ('empty', 'pp1-visual', 'Мармелад со вкусом малины'),
            ('running', 'pp1-visual', 'Мармелад без сахара'),
            ('ready', 'pp1-visual', 'Пектиновый мармелад в дой-паке'),
            ('flow', 'pp1-flow', 'Ягодный мармелад для пилотной партии'),
        ):
            db.add(Idea(id=f'pp1-{code}', tenant_id=tenant, title=title, concept='Дой-пак 300 г, без сахара.',
                        category='Мармелад', status='committee', price=350, cost=130, fees_pct=35, min_margin_pct=20,
                        components={}))
        db.commit()

    for code in ('ready', 'running'):
        with sessions() as db:
            body = s.SupplierBriefInput(idea_version=1, expected_revision=0, request_key=str(uuid4()),
                public_search_brief=s.SupplierPublicBrief(product='Пектиновый мармелад', format='Дой-пак 300 г',
                    composition='Без добавленного сахара', volume='Пробная партия 1 500 шт.', geography='russia'))
            brief = service.save_brief(db, head, f'pp1-{code}', body)
            service.confirm(db, head, brief.id, s.SupplierConfirm(expected_revision=1))
            service.start(db, head, brief.id, s.SupplierStart(expected_revision=1, request_key=str(uuid4())))
            db.commit()
        with sessions() as db:
            job_id = ai_jobs.claim(db)
        if code == 'ready':
            asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job_id))


seed()


class FinishReadProjections:
    """Complete local projections before responding to the shell's warm-up reads."""

    def __init__(self, app):
        self.app = app
        self.lock = asyncio.Lock()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET' or scope.get('path') == '/v3/events':
            await self.app(scope, receive, send)
            return
        messages = []

        async def capture(message):
            messages.append(message)

        await self.app(scope, receive, capture)
        if messages and messages[0].get('status') == 503 and (b'retry-after', b'2') in messages[0].get('headers', []):
            async with self.lock:
                with sessions() as db:
                    query = select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None))
                    keys = [(row.tenant_id, row.kind, row.key) for row in db.scalars(query)]
                for key in keys:
                    try:
                        await asyncio.to_thread(platform_snapshots.refresh, engine, key)
                    except HTTPException as error:
                        if error.status_code != 503:
                            raise
            messages.clear()
            sent = False

            async def replay():
                nonlocal sent
                if sent:
                    await asyncio.Future()
                sent = True
                return {'type': 'http.request', 'body': b'', 'more_body': False}

            await self.app(dict(scope), replay, capture)
        for message in messages:
            await send(message)


app.add_middleware(FinishReadProjections)


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()

    async def worker():
        # The seeded running preview uses the same global web slot. Clear it
        # only when the browser asks to leave the visual fixture.
        while not (directory / 'run-flow').exists():
            if (directory / 'stop').exists():
                server.should_exit = True
                return
            await asyncio.sleep(.15)
        with sessions() as db:
            from apps.api.ai_job_models import AIJob
            job = db.scalar(select(AIJob).where(AIJob.task_code == s.TASK, AIJob.status == 'running'))
            job.status, job.lease_until, job.finished_at = 'cancelled', None, now()
            db.commit()
        while not (directory / 'stop').exists():
            with sessions() as db:
                job_id = ai_jobs.claim(db)
            if job_id:
                await ai_jobs.run(sessions, {'codex': CodexProvider()}, job_id)
            await asyncio.sleep(.15)
        server.should_exit = True

    task = asyncio.create_task(worker())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        engine.dispose()


app.router.lifespan_context = lifespan
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13243, log_level='warning', access_log=False))
server.run()
