"""Isolated browser acceptance server. Reads only login hashes from the stand.

Run through apps/platform/e2e/p13c-stand.py --mode fixture.
Generated marketplace data lives in its /tmp/codex-P13c-* directory.
The executor fails closed, and neither API nor schema writes reach the stand.
"""
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import shlex
import sqlite3

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


def stand_environment():
    values = {}
    for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, raw = line.removeprefix('export ').split('=', 1)
            parts = shlex.split(raw)
            values[key] = parts[0] if parts else ''
    return values


def create_app():
    from apps.api.main import app
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee, ProductPolicy
    from apps.api.autopilot_models import AutopilotEconomics
    from apps.api.services import mp_action_worker
    from tests.test_autopilot import engine as fixture_engine
    patch = pytest.MonkeyPatch()
    generator = fixture_engine.__wrapped__(patch)
    original = next(generator)
    target = Path(os.getenv('P13C_BROWSER_DATABASE', '/tmp/codex-P13c-work/browser.db'))
    target.unlink(missing_ok=True)
    with original.connect() as connection, sqlite3.connect(target) as destination:
        connection.connection.driver_connection.backup(destination)
    generator.close()
    patch.undo()
    # These are process-local test settings, never .env or unit changes.
    os.environ['AUTOPILOT_LIVE_WRITES'] = 'false'
    os.environ['AUTOPILOT_LIVE_KINDS'] = ''
    engine = create_engine('sqlite:///'+str(target), connect_args={'check_same_thread': False})
    stand = create_engine(stand_environment()['DATABASE_URL'])
    with stand.connect() as connection:
        from sqlalchemy import text
        connection.execute(text('SET TRANSACTION READ ONLY'))
        with Session(bind=connection) as source, Session(engine) as db:
            for account in source.scalars(select(LocalAccount).where(LocalAccount.login.in_(['stand-head', 'stand-manager', 'stand-designer']))):
                values = {column.name: getattr(account, column.name) for column in LocalAccount.__table__.columns}
                values['tenant_id'] = 'one'
                db.add(LocalAccount(**values))
                db.add(Employee(tenant_id='one', subject='local:'+account.id, name=account.login, roles=account.roles, active=True))
            policy = db.scalar(select(ProductPolicy))
            policy.price_floor = 52
            economics = db.scalar(select(AutopilotEconomics))
            economics.unit_cost, economics.logistics, economics.storage = 20, 1, 1
            db.commit()
    stand.dispose()
    def no_executor(*args):
        raise AssertionError('Browser acceptance forbids transport')
    async def worker():
        while True:
            mp_action_worker.tick(engine, executor_factory=no_executor)
            await asyncio.sleep(.25)
    @asynccontextmanager
    async def lifespan(application):
        application.state.engine = engine
        # Keep production lifespan initialization, but never its migration path.
        from apps.api.services.request_limits import RequestLimiter, config_from_env
        from apps.api.services.request_metrics import RequestMetrics
        from apps.api.services.request_body_limit import body_limit_from_env
        application.state.request_limiter = RequestLimiter(config_from_env(os.environ))
        application.state.request_metrics = RequestMetrics()
        application.state.request_body_limit = body_limit_from_env(os.environ)
        application.state.document_upload_body_limit = body_limit_from_env(os.environ)
        task = asyncio.create_task(worker())
        try:
            yield
        finally:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
            engine.dispose()
    app.router.lifespan_context = lifespan
    return app
