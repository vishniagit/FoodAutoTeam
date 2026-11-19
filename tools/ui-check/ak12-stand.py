"""Offline AK12 browser stand. Usage: python tools/ui-check/ak12-stand.py /tmp/codex-AK12-*."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-AK12-'):
    raise SystemExit('Use a /tmp/codex-AK12-* directory')
directory.mkdir(exist_ok=True)
database = directory / 'stand.sqlite'
if database.exists():
    raise SystemExit('Use a new stand directory')
os.environ.update(DATABASE_URL='sqlite:///' + str(database), PLATFORM_MODE='true', AUTO_MIGRATE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', TELEGRAM_REPORT_MENU_ENABLED='false',
    DEMO_MODE='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13240',
    MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'), AI_PROVIDER='none', ASSORTMENT_COMMITTEE_TENANTS='')
for key in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN', 'MARKETPLACE_REPORTS_DATABASE_URL'):
    os.environ.pop(key, None)


def forbidden(*args, **kwargs):
    raise RuntimeError('External I/O is unavailable on the AK12 fixture')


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
from apps.api.connectors import codex_cli
from apps.api.database import migrate
from apps.api.domains.platform_v3.assortment_committee import router as committee_router
from apps.api.domains.platform_v3.new_products import router as products_router
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.security import actor
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee
from test_assortment_committee_ideas import (
    API, STAFF, action, admitted, get, person, scores, seed_staff, send, settings, ticket, triaged, vote,
)

codex_cli.complete = async_forbidden
engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
migrate(engine)
with Session(engine) as db:
    seed_staff(db)
    for key, roles in STAFF.items():
        db.get(Employee, key).subject = f'local:{key}'
        db.add(LocalAccount(id=key, tenant_id='test', login=f'ak12-{key}', roles=roles,
                            password_hash=hash_password('AK12-local-fixture'), active=True))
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
    admitted(client, 'Овсяные батончики с яблоком')
    draft = get(client, API + '/meetings')['items'][0]
    meeting = action(client, action(client, draft, 'publish'), 'open')
    closed_item = f"{API}/items/{meeting['agenda'][0]['id']}"
    scores(client, closed_item)
    for who in ('chair', 'finance', 'buyer'):
        item = vote(client, closed_item, who, 'introduce')
    send(client, closed_item + '/finalize', ticket(item['version']))
    closed = action(client, meeting, 'close')

    admitted(client, 'Гранола с ягодами, 250 г')
    draft = next(row for row in get(client, API + '/meetings')['items'] if row['state'] == 'draft')
    opened = action(client, action(client, draft, 'publish'), 'open')
    item_path = f"{API}/items/{opened['agenda'][0]['id']}"
    scores(client, item_path)
    vote(client, item_path, 'chair', 'introduce')
    vote(client, item_path, 'finance', 'rework', special_opinion='Проверить сезонность', include_opinion=True)

    admitted(client, 'Запечённая мюсли с орехами')
    _, pending = triaged(client, 'Порционная овсянка без сахара')
    (directory / 'routes.json').write_text(json.dumps({
        'meeting': opened['id'], 'item': opened['agenda'][0]['id'], 'closed': closed['id'],
        'case': pending['idea_id'],
    }))
engine.dispose()

base_lifespan = app.router.lifespan_context
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13241,
    log_level='warning', access_log=False, ws='none', timeout_graceful_shutdown=3))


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
