"""H17 isolated SQLite + mocked AI for block-rule work (copy of the L12 stand on ports 13206/13207).
External sockets, HTTP and Codex are forbidden."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=Path, required=True)
args = parser.parse_args()
directory = args.directory.resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('claude-h17-'):
    raise SystemExit('Expected /tmp/claude-h17-*')
directory.mkdir(exist_ok=True)
database = directory/'stand.sqlite'
os.environ.update(DATABASE_URL='sqlite:///'+str(database), PLATFORM_MODE='true', AUTO_MIGRATE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false',
    DEMO_MODE='false', DEMO_ENABLED='false', AUTH_DEMO_ENABLED='false', LOCAL_AUTH_ENABLED='true',
    COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13206', MARKETPLACE_TENANT_ID='pa1', AI_PROVIDER='none')
import httpx
from fastapi import HTTPException


def forbidden(*args, **kwargs):
    raise RuntimeError('External I/O is forbidden in the H17 fixture')


async def async_forbidden(*args, **kwargs):
    forbidden()


socket.socket.connect = forbidden
socket.create_connection = forbidden
httpx.Client.send = forbidden
httpx.AsyncClient.send = async_forbidden
subprocess.Popen = forbidden
asyncio.create_subprocess_exec = async_forbidden
asyncio.create_subprocess_shell = async_forbidden
from apps.api.connectors import codex_cli
codex_cli.complete = async_forbidden
from apps.api.main import app
from apps.api.database import migrate
from apps.api.models import Task, now
from apps.api.workspace_models import Employee, Review
from apps.api.local_account_models import LocalAccount
from apps.api.opex_models import OpexEntry, CashPayrollGrant
from apps.api.ai_models import AIRouteConfig, AIBudget
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.report_models import FactSKUDay, FACT_METRICS, BITS
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services import platform_snapshots, ai_jobs, price_advice
from apps.api.services.ai_gateway import ProviderResult, user_key
from apps.api.services.marketplace_reports import today
from sqlalchemy import create_engine, select, inspect
from sqlalchemy.orm import Session, sessionmaker
from test_platform_api_core import populated

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
if not inspect(engine).has_table('skus'):
    migrate(engine)
    populated.__wrapped__(engine)
    with Session(engine) as db:
        from apps.api.mp_action_models import MPAction
        for action in db.scalars(select(MPAction)): action.kind = 'price'
        for review in db.scalars(select(Review)): review.channel = 'WB'
        for short, roles in [('head', ['head']), ('manager', ['marketplace_manager']), ('admin', ['admin'])]:
            identity = 'l12-'+short
            db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=roles,
                password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
            db.add(Employee(id='l12-employee-'+short, tenant_id='pa1', subject='local:'+identity,
                name={'head': 'Руководитель', 'manager': 'Менеджер', 'admin': 'Администратор'}[short], roles=roles, active=True))
            if short != 'manager':
                db.add(CashPayrollGrant(tenant_id='pa1', subject_hash=sha256(('local:'+identity).encode()).hexdigest(), source_ref='L12 synthetic fixture'))
            db.add(AIBudget(tenant_id='pa1', scope='user', scope_key=user_key('local:'+identity), monthly_limit=100, monthly_limit_units=1000000))
        db.get(Task, 'task').assignee_id = 'l12-employee-manager'
        for code, task in ai_jobs.TASKS.items():
            db.add(AIRouteConfig(tenant_id='pa1', task_code=code, data_class=task.data_class, provider='local_fixture', model='local-test',
                region='local', enabled=True, timeout_seconds=1, retries=0, version=1))
            db.add(AIBudget(tenant_id='pa1', scope='task', scope_key=code, monthly_limit=100, monthly_limit_units=1000000))
        db.add(AIBudget(tenant_id='pa1', scope='tenant', scope_key='*', monthly_limit=1000, monthly_limit_units=10000000))
        db.add(OpexEntry(tenant_id='pa1', day=today(), period=today().replace(day=1), amount=1000, category='зюзюбрик',
            category_code='', kind='unclassified', direction='out', source={'label': 'зюзюбрик'}, created_by='local:l12-head'))
        end = today()-timedelta(days=1)
        for row in db.scalars(select(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1')):
            if row.grain == 'offer':
                row.units = 9 if (end-row.day).days % 2 else 11
                row.revenue_operational = row.units*100
            row.seller_units = row.units
            row.seller_amount = row.units*100
            row.buyer_amount = row.units*90
        for provider in ('wb', 'ozon', 'ym'):
            for offset in range((end-date(2026, 11, 13)).days):
                day = date(2026, 11, 14)+timedelta(days=offset)
                for grain, offer, sku in [('provider', '', None), ('offer', '1', 'sku')]:
                    values = {k: Decimal(0) for k in FACT_METRICS}
                    units = 30 if day == end else 9 if (end-day).days % 2 else 11
                    if grain == 'offer': values.update(units=units, revenue_operational=units*100, revenue=1000)
                    db.add(FactSKUDay(tenant_id='pa1', day=day, provider=provider, account_id=provider, sku_id=sku,
                        offer=offer, grain=grain, seller_units=values['units'], seller_amount=values['units']*100,
                        buyer_amount=values['units']*90, complete_mask=sum(BITS.values()), **values))
        db.commit()

# Explicit synthetic price read model; the production implementation is exercised by pytest.
price_advice.price_preview_v2.preview = lambda *args: {'name': 'Товар sku', 'channels': [{'provider': 'wb', 'name': 'WB',
    'current_price': '100', 'seller_price': '100', 'buyer_price': '90', 'cost': '40', 'realised': '1', 'keep': '.8', 'fixed': '10', 'complete': True}], 'history': []}


class MockAI:
    name, region = 'local_fixture', 'local'

    async def invoke(self, request, model):
        if request.task_code == 'day_summary':
            output = {'headline': 'Данные дня требуют проверки', 'points': ['Проверьте полноту продаж', 'Ответьте на отзывы', 'Начните с назначенных задач'], 'first_step': 'Откройте очередь задач'}
        elif request.task_code in ('review_reply', 'question_answer'):
            output = {'text': 'Спасибо за обратную связь! Мы внимательно изучим ваш комментарий.', 'missing': []}
        elif request.task_code == 'article_suggest':
            output = {'items': [{'label': 'зюзюбрик', 'category_code': 'rent', 'confidence': .9, 'why': 'Проверьте назначение по документу'}]}
        elif request.task_code == 'price_advice':
            output = {'action': 'raise', 'provider': 'wb', 'price': '110.00', 'expected_effect': 'Эффект неизвестен: мало наблюдений', 'why': 'Проверить цену с учётом расходов', 'risks': ['Спрос может снизиться']}
        else:
            output = {'summary': 'Показатели изменились; причина по этим данным неизвестна.', 'drivers': [],
                'next_steps': ['Проверить остатки товара'], 'caveats': ['Для вывода о причине нужны дополнительные наблюдения']}
        return ProviderResult(payload=output, cost=Decimal(0), tokens=1)


class FinishProjection:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET' or scope.get('path') == '/v3/events':
            return await self.app(scope, receive, send)
        messages = []
        async def capture(message): messages.append(message)
        await self.app(scope, receive, capture)
        for _ in range(8):
            if not messages or messages[0].get('status') != 503 or (b'retry-after', b'2') not in messages[0].get('headers', []): break
            await refresh_snapshots()
            consumed = False
            async def empty_receive():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                await asyncio.Future()
            messages = []
            await self.app(dict(scope), empty_receive, capture)
        for message in messages: await send(message)


snapshot_lock = asyncio.Lock()


async def refresh_snapshots():
    async with snapshot_lock:
        with Session(engine) as db:
            pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.requested_at.is_not(None)))]
        for key in pending:
            try:
                await asyncio.to_thread(platform_snapshots.refresh, engine, key)
            except HTTPException as error:
                if error.status_code != 503: raise


app.add_middleware(FinishProjection)


@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    async def loop():
        sessions = sessionmaker(bind=engine)
        while not (directory/'stop').exists():
            await refresh_snapshots()
            with sessions() as db: identity = ai_jobs.claim(db)
            if identity: await ai_jobs.run(sessions, {'local_fixture': MockAI()}, identity)
            await asyncio.sleep(.1)
        server.should_exit = True
    task = asyncio.create_task(loop())
    try: yield
    finally:
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass
        engine.dispose()


app.router.lifespan_context = lifespan
import uvicorn
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13207, log_level='warning', access_log=False))
server.run()
