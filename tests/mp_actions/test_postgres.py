"""Opt-in restored-copy checks guarded by process-owned data_directory."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.mp_action_models import MPAction
from apps.api.services import mp_actions
from apps.api.services.mp_action_worker import provider_session
from apps.api.domains.platform_v3.actions import Draft
from .samples import body


@pytest.fixture(scope='module')
def pg_engine():
    raw, directory = os.getenv('P7_TEST_DATABASE_URL'), os.getenv('P7_TEST_CLUSTER_DIR')
    if not raw or not directory:
        pytest.skip('P7-owned restored PostgreSQL not configured')
    url = make_url(raw)
    expected = Path(directory).resolve()
    assert expected == Path('/tmp/codex-P7-postgres/data')
    assert url.host == '127.0.0.1' and url.port != 5432 and url.database == 'slimteam_stand' and url.username == 'p7_validator'
    engine = create_engine(url)
    with engine.connect() as connection:
        assert Path(connection.scalar(text('SHOW data_directory'))).resolve() == expected
    yield engine
    engine.dispose()


def test_restored_migration_check_jsonb_and_empty_downgrade(pg_engine):
    config = Config('alembic.ini')
    with pg_engine.begin() as connection:
        config.attributes['connection'] = connection
        command.check(config)
        for table, column in [('mp_actions', 'payload'), ('mp_actions', 'request'), ('mp_categories', 'data')]:
            assert connection.scalar(text('SELECT data_type FROM information_schema.columns WHERE table_name=:t AND column_name=:c'), {'t': table, 'c': column}) == 'jsonb'
        command.downgrade(config, 'z2d6f8b0c4e5')
        command.upgrade(config, 'head')
        command.check(config)


def test_provider_lock_fences_parallel_connections_and_releases(pg_engine):
    def acquire():
        with provider_session(pg_engine, 'wb') as db:
            return db is not None
    with provider_session(pg_engine, 'wb') as db:
        assert db is not None
        db.commit()  # Session advisory lock survives intermediate commits.
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert list(pool.map(lambda _: acquire(), range(2))) == [False, False]
        with provider_session(pg_engine, 'ozon') as other:
            assert other is not None
    assert acquire()


def test_confirmation_and_audit_are_atomic_on_postgres(pg_engine):
    user = {'id': 'p7-postgres', 'tenant_id': 'p7-test', 'roles': ['head']}
    with pg_engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection) as db:
            rows = mp_actions.create(db, user, [Draft.model_validate(body()), Draft.model_validate(body('ozon', 'price'))])
            versions = {r['id']: r['version'] for r in rows['items']}
            result = mp_actions.confirm_batch(db, user, rows['batch_id'], versions)
            assert all(r['status'] == 'confirmed' for r in result['items'])
            assert len(list(db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'mp_action.confirmed')))) == 2
        transaction.rollback()
    with Session(pg_engine) as db:
        assert not list(db.scalars(select(MPAction).where(MPAction.tenant_id == 'p7-test')))
        assert not list(db.scalars(select(Audit).where(Audit.tenant_id == 'p7-test')))


def test_stand_sanitization_cancels_copied_confirmations_in_same_transaction(pg_engine):
    from scripts.stand_refresh import sanitize
    user = {'id': 'p7-copy', 'tenant_id': 'p7-copy', 'roles': ['head']}
    with pg_engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection) as db:
            row = mp_actions.create(db, user, [Draft.model_validate(body())])['items'][0]
            mp_actions.confirm(db, user, row['id'], 1)
        sanitize(connection)
        assert connection.scalar(text('SELECT status FROM mp_actions WHERE id=:id'), {'id': row['id']}) == 'cancelled'
        assert connection.scalar(text("SELECT count(*) FROM audit WHERE tenant_id='p7-copy' AND action='mp_action.cancelled'")) == 1
        transaction.rollback()


def test_concurrent_confirm_only_one_status_and_audit_change(pg_engine):
    from fastapi import HTTPException
    from threading import Barrier
    user = {'id': 'p7-concurrent', 'tenant_id': 'p7-concurrent', 'roles': ['head']}
    with Session(pg_engine) as db:
        row = mp_actions.create(db, user, [Draft.model_validate(body())])['items'][0]
    start = Barrier(2)
    def confirm():
        with Session(pg_engine) as db:
            start.wait(timeout=10)
            try:
                return mp_actions.confirm(db, user, row['id'], 1)['status']
            except HTTPException as error:
                db.rollback()
                return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: confirm(), range(2)))
    assert set(outcomes) == {'confirmed', 409}
    with Session(pg_engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'mp_action.confirmed')))) == 1
