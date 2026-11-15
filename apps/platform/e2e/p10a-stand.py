"""P10a commands are confined to the named stand; never start a general worker."""
import asyncio
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/factory'))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Only the P0 stand is allowed'
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MP_CATALOG_SYNC_ENABLED='false', AUTO_MIGRATE='false',
    WEB_ORIGIN='http://127.0.0.1:13114', COOKIE_SECURE='false', DEMO_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false',
    ASSISTANT_CODEX_TMPDIR='/tmp/codex-P10a-work/codex')
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P10a Python processes forbid external connections')
    return connect(self, address)


socket.socket.connect = local
from apps.api.main import app
from apps.api.models import now
from apps.api.local_account_models import LocalAccount
from apps.api.services.platform_snapshots import current_actor
from apps.api.services import platform_factory as factory
from apps.api.services.audit import log


def actor(db):
    account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
    return current_actor(db, 'local:'+account.id, account.tenant_id)


def selected_products(db, user):
    result = []
    for sku in factory.products.catalog(db, user):
        snapshots = factory.snapshots(db, user, sku)
        if {a.provider for a, _, raw in snapshots if raw} != {'wb', 'ozon', 'ym'}: continue
        result.append(sku)
        if len(result) == 3: break
    assert len(result) == 3, 'Need three products with complete local catalog snapshots'
    return result


if sys.argv[1] == '--serve':
    import threading
    import time
    import uvicorn
    stop = Path('/tmp/codex-P10a-work/stop-api')
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config('apps.api.main:app', host='127.0.0.1', port=13115, access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
elif sys.argv[1] == '--seed':
    from catalog_fixture import install
    engine = create_engine(url)
    with Session(engine) as db:
        user = actor(db); output = []
        for sku in selected_products(db, user):
            categories = {}
            for account, offer, raw in factory.snapshots(db, user, sku):
                if raw is None: continue
                form = factory.listing_form(account.provider, offer, raw, sku)
                assert form.category_id, 'Category must come from a stored marketplace mapping'
                install(db, user, account.provider, form.category_id)
                categories[account.provider] = form.category_id
            output.append({'id': sku.id, 'code': sku.code, 'name': sku.name, 'categories': categories})
        db.commit()
        Path('/tmp/codex-P10a-work/products.json').write_text(json.dumps(output, ensure_ascii=False, indent=2)+'\n')
    engine.dispose()
    print('Three real products; dictionaries marked source=fixture; external_requests=0')
elif sys.argv[1] == '--acceptance':
    from types import SimpleNamespace
    from apps.api.services import mp_actions
    from apps.api.services.mp_action_worker import provider_session, step
    from apps.api.mp_action_models import MPAction
    engine = create_engine(url); output = []
    with Session(engine) as db:
        user = actor(db)
        for sku in selected_products(db, user):
            product = factory.product(db, user, sku.id)
            for listing in product['listings']:
                form = listing['form'].model_copy(deep=True)
                form.attributes = {**form.attributes, '9001': sku.name, '9002': '100' if form.provider == 'wb' else '9003'}
                checked = factory.validate(db, user, sku.id, form)
                if not checked['valid']:
                    output.append({'sku': sku.code, 'provider': form.provider, 'valid': False, 'errors': checked['errors']}); continue
                draft = checked['draft']
                created = mp_actions.create(db, user, [SimpleNamespace(**draft)])['items'][0]
                confirmed = mp_actions.confirm(db, user, created['id'], created['version'])
                output.append({'sku': sku.code, 'sku_id': sku.id, 'provider': form.provider, 'valid': True, 'action_id': confirmed['id']})
    for item in output:
        if not item['valid']: continue
        with provider_session(engine, item['provider']) as db:
            assert db is not None
            pending = list(db.scalars(select(MPAction).where(MPAction.provider == item['provider'], MPAction.status.in_(('confirmed', 'running')))))
            # Only our explicitly created actions may be advanced. Refuse a shared queue.
            own = {i['action_id'] for i in output if i.get('valid')}
            assert all(a.id in own for a in pending), 'Another package has pending actions; do not advance them'
            def forbidden(*a, **k): raise AssertionError('No marketplace executor may be created')
            for _ in pending: assert step(db, item['provider'], executor_factory=forbidden) == 'dry_run_ok'
        with Session(engine) as db:
            action = db.get(MPAction, item['action_id']); item.update(status=action.status, external_requests=action.response['external_requests'])
    Path('/tmp/codex-P10a-work/acceptance.json').write_text(json.dumps(output, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(output, ensure_ascii=False, indent=2)); engine.dispose()
elif sys.argv[1] == '--alembic-check':
    from alembic import command
    from alembic.config import Config
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        config = Config(str(ROOT / 'alembic.ini')); config.attributes['connection'] = connection
        command.check(config); connection.rollback()
    engine.dispose()
elif sys.argv[1] == '--real-ai':
    from apps.api.connectors import codex_cli
    from apps.api.services import ai_jobs
    from apps.api.services.ai_codex import CodexProvider
    from apps.api.ai_models import AIRouteConfig
    if codex_cli.binary() is None:
        print('Codex unavailable'); sys.exit(0)
    engine = create_engine(url); sessions = sessionmaker(bind=engine)
    route_id = None
    try:
        with sessions() as db:
            user = actor(db); sku = selected_products(db, user)[0]
            config = ai_jobs.route(db, user['tenant_id'], ai_jobs.spec('content_draft'))
            if config is not None and not config.enabled:
                print('content_draft disabled by administrator; not changing existing configuration'); sys.exit(0)
            if config is None:
                config = AIRouteConfig(tenant_id=user['tenant_id'], task_code='content_draft', data_class='internal', provider='codex', model='codex', region='foreign', enabled=True, timeout_seconds=150, retries=0)
                db.add(config); db.flush(); route_id = config.id
                log(db, user, 'factory.stand_ai_route_created', {'task_code': 'content_draft'})
            job = ai_jobs.enqueue(db, user, 'content_draft', sku.id, 'P10a-acceptance-content-draft')
            assert job.status == 'queued', 'Do not rerun an existing accepted job'
            job.status = 'running'; job.attempts = 1; job.lease_until = now()+ai_jobs.LEASE
            log(db, user, 'factory.stand_ai_requested', {'job_id': job.id, 'sku_id': sku.id})
            db.commit(); job_id = job.id
        asyncio.run(ai_jobs.run(sessions, {'codex': CodexProvider()}, job_id))
        with sessions() as db:
            job = db.get(ai_jobs.AIJob, job_id)
            result = {'job_id': job.id, 'sku_id': job.subject_id, 'task_code': job.task_code, 'status': job.status, 'error': job.error, 'result': job.result, 'external_marketplace_requests': 0}
            Path('/tmp/codex-P10a-work/real-ai.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
            print('content_draft:', job.status, '; job_id:', job.id, '; error:', job.error)
    finally:
        if route_id:
            with sessions() as db:
                config = db.get(AIRouteConfig, route_id)
                if config is not None:
                    db.delete(config); log(db, actor(db), 'factory.stand_ai_route_restored', {'task_code': 'content_draft'}); db.commit()
        engine.dispose()
