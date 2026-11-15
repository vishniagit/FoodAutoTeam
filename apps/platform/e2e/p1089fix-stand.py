"""P1089fix checks: named stand only, no outbound networking or general worker."""
import base64
import io
import json
import os
from pathlib import Path
import shlex
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
WORK = Path('/tmp/codex-P1089fix-work')
WORK.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/factory'))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = shlex.split(value)[0] if value else ''
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, with_loader_criteria
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand')
os.environ.update(AUTO_MIGRATE='false', WEB_ORIGIN='http://127.0.0.1:13112', COOKIE_SECURE='false',
    AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', MP_CATALOG_SYNC_ENABLED='false',
    DEMO_MODE='false', DEMO_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false',
    TMPDIR=str(WORK), PACKAGING_CODEX_TMPDIR=str(WORK / 'codex-tmp'))
original_connect = socket.socket.connect


def loopback_only(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P1089fix forbids external connections')
    return original_connect(self, address)


socket.socket.connect = loopback_only
from apps.api.main import app  # noqa: F401
from apps.api.local_account_models import LocalAccount
from apps.api.services import platform_factory as factory, platform_editor as editor
from apps.api.services.platform_snapshots import current_actor
from apps.api.services.audit import log


def actor(db, original=False):
    prefix = 'stand' if original else os.environ.get('P1089FIX_LOGIN_PREFIX', 'stand')
    account = db.scalar(select(LocalAccount).where(LocalAccount.login == prefix + '-head'))
    return current_actor(db, 'local:' + account.id, account.tenant_id)


if sys.argv[1] == '--serve':
    import threading
    import time
    import uvicorn
    stop = WORK / 'stop-api'
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13113, access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
else:
    engine = create_engine(url, hide_parameters=True)
    try:
        if sys.argv[1] == '--accounts':
            from apps.api.workspace_models import Employee
            from apps.api.services.local_auth import hash_password
            values = {}
            for line in Path('/home/vishnia/Foodautoteam-stand/accounts.env').read_text().splitlines():
                if '=' in line and not line.startswith('#'):
                    key, value = line.split('=', 1)
                    values[key] = shlex.split(value)[0] if value else ''
            with Session(engine) as db:
                user = actor(db, original=True)
                for role in ('head', 'manager', 'designer'):
                    login = 'stand-p1089fix-' + role
                    row = db.scalar(select(LocalAccount).where(LocalAccount.login == login))
                    if row is None:
                        source = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-' + role))
                        row = LocalAccount(tenant_id=source.tenant_id, login=login, roles=source.roles,
                            password_hash=hash_password(values['STAND_' + role.upper() + '_PASSWORD']), active=True)
                        db.add(row)
                        db.flush()
                        db.add(Employee(tenant_id=row.tenant_id, subject='local:' + row.id,
                            name='Проверка P1089fix · ' + role, roles=row.roles, active=True))
                        log(db, user, 'platform.stand_account_created', {'id': row.id, 'package': 'P1089fix'})
                    elif not row.active:
                        row.active = True
                        row.password_hash = hash_password(values['STAND_' + role.upper() + '_PASSWORD'])
                        row.version += 1
                        employee = db.scalar(select(Employee).where(Employee.subject == 'local:' + row.id, Employee.tenant_id == row.tenant_id))
                        if employee: employee.active = True
                        log(db, user, 'platform.stand_account_enabled', {'id': row.id, 'package': 'P1089fix'})
                db.commit()
            print('Three isolated stand role accounts ready; shared account preferences unchanged')
        elif sys.argv[1] == '--cleanup-accounts':
            from apps.api.workspace_models import Employee
            from apps.api.services.platform_users import revoke
            from apps.api.services.mp_actions import mutate
            from apps.api.mp_action_models import MPAction
            from apps.api.ai_job_models import AIJob
            from apps.api.models import now
            with Session(engine) as db:
                user = actor(db, original=True)
                for role in ('head', 'manager', 'designer'):
                    row = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-p1089fix-' + role))
                    if row:
                        subject = 'local:' + row.id
                        test_actor = {'id': subject, 'tenant_id': row.tenant_id, 'roles': row.roles}
                        for action in db.scalars(select(MPAction).where(MPAction.tenant_id == row.tenant_id,
                                MPAction.created_by == subject, MPAction.status.in_(('draft', 'confirmed')))):
                            mutate(db, test_actor, action, action.version, 'cancelled')
                        for job in db.scalars(select(AIJob).where(AIJob.tenant_id == row.tenant_id,
                                AIJob.requested_by == subject, AIJob.status == 'queued')):
                            job.status, job.finished_at = 'failed', now()
                            job.error = 'Приёмка P1089fix завершена; тестовый запрос закрыт'
                            log(db, user, 'platform.stand_job_closed', {'job_id': job.id, 'package': 'P1089fix'})
                        row.active = False
                        row.password_hash = None
                        row.version += 1
                        revoke(db, row)
                        employee = db.scalar(select(Employee).where(Employee.subject == 'local:' + row.id, Employee.tenant_id == row.tenant_id))
                        if employee: employee.active = False
                        log(db, user, 'platform.stand_account_disabled', {'id': row.id, 'package': 'P1089fix'})
                db.commit()
            print('Isolated stand accounts disabled; sessions revoked; shared accounts unchanged')
        elif sys.argv[1] == '--seed':
            from PIL import Image
            from catalog_fixture import install
            with Session(engine) as db:
                user = actor(db)
                output = []
                for sku in factory.products.catalog(db, user):
                    snapshots = factory.snapshots(db, user, sku)
                    if {a.provider for a, _, raw in snapshots if raw} != {'wb', 'ozon', 'ym'}:
                        continue
                    for account, offer, raw in snapshots:
                        if raw:
                            form = factory.listing_form(account.provider, offer, raw, sku)
                            install(db, user, account.provider, form.category_id)
                    # Reuse the recorded photograph of this exact SKU, never a substitute.
                    photo = ROOT / 'apps/platform/src/lab/fixtures/real/photos' / (sku.code + '.webp')
                    if not editor.assets(db, user, sku.id) and photo.is_file():
                        buffer = io.BytesIO()
                        with Image.open(photo) as image:
                            image.convert('RGB').save(buffer, 'PNG')
                        asset, _, _ = editor.make_asset(db, user, sku.id, sku.name[:200],
                            'Сохранённое фото этого SKU из P1', 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode())
                        log(db, user, 'editor.stand_source', {'asset_id': asset.id, 'sku_id': sku.id})
                    output.append({'id': sku.id, 'code': sku.code, 'name': sku.name})
                    if len(output) == 3:
                        break
                assert len(output) == 3
                db.commit()
                (WORK / 'products.json').write_text(json.dumps(output, ensure_ascii=False, indent=2))
            print('Three stand SKUs; cached own photos; fixture dictionaries; external_requests=0')
        elif sys.argv[1] == '--dry-run':
            from apps.api.mp_action_models import MPAction
            from apps.api.connectors.mp_actions import has_editor_media
            from apps.api.services.mp_action_worker import step
            identity = sys.argv[2]
            with Session(engine) as db:
                row = db.get(MPAction, identity)
                assert row and row.status == 'confirmed' and row.created_by == actor(db)['id'] and has_editor_media(row.payload)
                provider = row.provider
                # Fence the worker's reads to this one explicitly selected acceptance draft.
                @event.listens_for(db, 'do_orm_execute')
                def scoped(execute):
                    if execute.is_select:
                        execute.statement = execute.statement.options(with_loader_criteria(MPAction, MPAction.id == identity))
                def forbidden(*args, **kwargs):
                    raise AssertionError('No marketplace transport may be constructed')
                assert step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
                db.refresh(row)
                print(json.dumps({'id': row.id, 'status': row.status, **row.response}, ensure_ascii=False))
        elif sys.argv[1] == '--alembic-check':
            from alembic import command
            from alembic.config import Config
            with engine.connect() as connection:
                connection.execute(text('SET TRANSACTION READ ONLY'))
                config = Config(str(ROOT / 'alembic.ini'))
                config.attributes['connection'] = connection
                command.check(config)
                connection.rollback()
        else:
            raise SystemExit('Unknown check')
    finally:
        engine.dispose()
