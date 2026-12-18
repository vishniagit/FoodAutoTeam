"""Offline AK3 browser fixture. Pass a fresh /tmp/codex-AK3-* directory."""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-AK3-'):
    raise SystemExit('Use a /tmp/codex-AK3-* directory')
directory.mkdir(exist_ok=True)
database = directory / 'stand.sqlite'
if database.exists():
    raise SystemExit('Use a fresh stand directory')
os.environ.update(DATABASE_URL='sqlite:///' + str(database), PLATFORM_MODE='true', AUTO_MIGRATE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false',
    DEMO_MODE='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13240',
    MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'), AI_PROVIDER='none', ASSORTMENT_COMMITTEE_TENANTS='')
for key in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN', 'MARKETPLACE_REPORTS_DATABASE_URL'):
    os.environ.pop(key, None)


def forbidden(*args, **kwargs):
    raise RuntimeError('External I/O is unavailable on the AK3 fixture')


async def async_forbidden(*args, **kwargs):
    forbidden()


socket.socket.connect = forbidden
socket.create_connection = forbidden
subprocess.Popen = forbidden
asyncio.create_subprocess_exec = async_forbidden
asyncio.create_subprocess_shell = async_forbidden

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import uvicorn
from apps.api.committee_launch_models import LaunchPlan
from apps.api.connectors import codex_cli
from apps.api.database import migrate
from apps.api.discovery_models import DevelopmentDossier
from apps.api.domains.platform_v3.assortment_committee import router as committee_router
from apps.api.domains.platform_v3.new_products import router as products_router
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.models import now
from apps.api.report_models import BITS, FactSKUDay
from apps.api.security import actor
from apps.api.services import committee_launch as launch
from apps.api.services import insights_v3, platform_snapshots
from apps.api.services.committee_launch_reviews import capture
from apps.api.services.local_auth import hash_password
from apps.api.supplier_research_models import SupplierResearchShortlist
from apps.api.workspace_models import Employee
from test_assortment_committee_ideas import (
    API, STAFF, action, admitted, get, person, seed_staff, send, settings, ticket,
)
from test_assortment_committee_launch import ballots, make_sku, set_estimate

codex_cli.complete = async_forbidden
engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
migrate(engine)
with Session(engine) as db:
    seed_staff(db)
    for key, roles in STAFF.items():
        db.get(Employee, key).subject = f'local:{key}'
        db.add(LocalAccount(id=key, tenant_id='test', login=f'ak3-{key}', roles=roles,
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
    db.commit()

seed_app = FastAPI()
seed_app.state.engine = engine
seed_app.include_router(committee_router, prefix='/v3')
seed_app.include_router(products_router, prefix='/v3')


def seed_actor(request: Request):
    key = request.headers['test-person']
    if key not in STAFF:
        raise HTTPException(401)
    return {**person(key), 'id': f'local:{key}'}


seed_app.dependency_overrides[actor] = seed_actor
with TestClient(seed_app) as client:
    settings(client)
    _, case = admitted(client, 'Овсяные батончики с яблоком')
    with Session(engine) as db:
        db.add(SupplierResearchShortlist(tenant_id='test', idea_id=case['idea_id'], idea_version=case['idea_version'],
            brief_id='fixture-brief', brief_version=1, run_id='fixture-run', revision=1, created_by='local:buyer',
            request_key='ak3-fixture-shortlist', request_hash='fixture', entries=[{
                'candidate_id': 'fixture-supplier', 'name': 'Фабрика «Овсяная линия»', 'candidate_version': 1,
                'rationale': 'Линия батончиков и выпуск пробной партии', 'evidence': [],
            }]))
        db.commit()
    draft = get(client, API + '/meetings')['items'][0]
    meeting = action(client, action(client, draft, 'publish'), 'open')
    item_id = meeting['agenda'][0]['id']
    item_path = f'{API}/items/{item_id}'
    item = ballots(client, item_path)
    final = send(client, item_path + '/finalize', ticket(item['version']))
    plan_id = final['decision']['launch_id']
    plan_path = f'{API}/launches/{plan_id}'
    plan = set_estimate(client, plan_path, batch='180000')
    plan = send(client, plan_path + '/estimate/confirm', ticket(plan['version']), 'finance')
    sku = make_sku(client, plan)
    action(client, meeting, 'close')

    admitted(client, 'Гранола с малиной и семенами')
    draft = next(row for row in get(client, API + '/meetings')['items'] if row['state'] == 'draft')
    instant = now() + timedelta(days=1)
    draft = action(client, draft, 'reschedule', starts_at=instant.isoformat(), reason='Обновили время')
    scheduled = action(client, draft, 'publish')

with Session(engine) as db:
    identity = {'tenant_id': 'test', 'id': 'local:author', 'roles': ['product_manager']}
    day_zero = launch.local_today(db, 'test') - timedelta(days=65)
    dossier = DevelopmentDossier(tenant_id='test', title='Батончики', owner=identity['id'], creator=identity['id'],
        request_key='ak3-fixture-dossier', sku_id=sku, stage='launched', launched_on=str(day_zero))
    db.add(dossier)
    db.flush()
    plan = db.get(LaunchPlan, plan_id)
    plan.forecast = {f'wb:{days}': {'units': str(days * 12), 'revenue': str(days * 12 * 240),
                                    'margin': str(days * 12 * 75)} for days in (30, 60, 90)}
    launch.record_launch(db, identity, plan, dossier, day_zero=day_zero)
    for offset in range(52):
        db.add(FactSKUDay(tenant_id='test', sku_id=sku, day=day_zero + timedelta(days=offset), provider='wb',
            account_id='ak3-fixture', offer='AK3.NEW', grain='offer', units=10, revenue=2400, profit_known=750,
            complete_mask=sum(BITS[key] for key in ('units', 'revenue', 'profit_known'))))
    capture(db, identity, plan, 30, decision='improve', note='Уточнить план следующей партии')
    capture(db, identity, plan, 60)
    db.commit()


def warm_home():
    for subject in ('local:chair', 'local:manager'):
        with Session(engine) as db:
            user = platform_snapshots.current_actor(db, subject, 'test')
            params = insights_v3.parameters(db, user)
        analyses = {key: params[key] for key in ('since', 'until', 'provider')}
        for kind, query in [('insights', params), ('insight_analyses', {**analyses, 'threshold': 90})]:
            key = platform_snapshots.enqueue(engine, user, kind, query)
            platform_snapshots.refresh(engine, key)


warm_home()
(directory / 'routes.json').write_text(json.dumps({'item': item_id, 'plan': plan_id, 'meeting': scheduled['id']}))
engine.dispose()
base_lifespan = app.router.lifespan_context
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13241, log_level='warning',
    access_log=False, ws='none', timeout_graceful_shutdown=3))


@asynccontextmanager
async def lifespan(application):
    async with base_lifespan(application):
        async def watch_stop():
            while not (directory / 'stop').exists():
                await asyncio.sleep(0.2)
            server.should_exit = True

        stop = asyncio.create_task(watch_stop())
        try:
            yield
        finally:
            stop.cancel()


app.router.lifespan_context = lifespan
server.run()
