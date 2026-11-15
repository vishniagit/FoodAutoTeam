"""PA3 PostgreSQL checks, restricted to the disposable validation cluster."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from threading import Event

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from apps.api.local_account_models import LocalAccount
from apps.api.models import Audit
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
from apps.api.services import platform_snapshots as service


@pytest.fixture
def engine():
    raw = os.getenv('PA3_TEST_DATABASE_URL')
    if not raw:
        pytest.skip('PA3 disposable PostgreSQL not configured')
    url = make_url(raw)
    assert url.host == '127.0.0.1' and url.port == 5543 and url.database == 'slimteam_stand'
    assert url.username == 'pa3_validator'
    engine = create_engine(url)
    with engine.connect() as c:
        assert Path(c.scalar(text('SHOW data_directory'))) == Path('/tmp/codex-PA3-pg/data')
    yield engine
    engine.dispose()


def test_snapshot_migration_metadata_and_jsonb(engine):
    with engine.begin() as c:
        config = Config('alembic.ini')
        config.attributes['connection'] = c
        command.check(config)
        assert c.scalar(text("SELECT data_type FROM information_schema.columns WHERE table_schema='public' "
                             "AND table_name='platform_read_snapshots' AND column_name='payload'")) == 'jsonb'


def test_concurrent_claim_and_failed_publish_are_atomic(engine, monkeypatch):
    with Session(engine) as db:
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = service.current_actor(db, 'local:'+account.id, account.tenant_id)
    params = {'month': '2099-01'}
    pk = service.enqueue(engine, user, 'pnl_month', params)
    entered, release = Event(), Event()
    def blocking(*args):
        entered.set()
        assert release.wait(10)
        return {'canary': 'complete'}
    monkeypatch.setattr(service, 'compute', blocking)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(service.refresh, engine, pk)
            assert entered.wait(5)
            second = pool.submit(service.refresh, engine, pk)
            assert second.result(timeout=5) is False
            release.set()
            assert first.result(timeout=10)
        with Session(engine) as db:
            assert db.get(Snapshot, pk).payload == {'canary': 'complete'}
        original_log = service.log
        def failing_log(db, actor, action, detail):
            if action == 'platform.snapshot_updated':
                raise ValueError('synthetic publish failure')
            original_log(db, actor, action, detail)
        monkeypatch.setattr(service, 'log', failing_log)
        monkeypatch.setattr(service, 'compute', lambda *_: {'canary': 'must roll back'})
        with pytest.raises(ValueError):
            service.refresh(engine, pk)
        with Session(engine) as db:
            row = db.get(Snapshot, pk)
            assert row.payload == {'canary': 'complete'}
            assert row.lease_token is None
    finally:
        release.set()
        with Session(engine) as db:
            row = db.get(Snapshot, pk)
            if row:
                db.delete(row)
                db.add(Audit(tenant_id=user['tenant_id'], actor=user['id'], action='platform.snapshot_test_cleaned', detail={}))
                db.commit()
