"""Run only on a disposable P0-owned loopback cluster, never the main server."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from scripts.stand_refresh import sanitize


@pytest.fixture(scope='module')
def engine():
    raw = os.getenv('P0_TEST_DATABASE_URL')
    data = os.getenv('P0_TEST_CLUSTER_DIR')
    if not raw or not data:
        pytest.skip('P0-owned disposable PostgreSQL not configured')
    url = make_url(raw)
    expected = Path(data).resolve()
    root = Path(__file__).resolve().parents[1] / 'artifacts/platform/P0-validation'
    assert expected.is_relative_to(root) and expected.name == 'data'
    assert url.host == '127.0.0.1' and url.port != 5432 and url.database == 'slimteam_stand' and url.username == 'p0_validator'
    engine = create_engine(url)
    with engine.connect() as connection:
        assert Path(connection.scalar(text('SHOW data_directory'))).resolve() == expected
    yield engine
    engine.dispose()


def test_migration_metadata_is_clean_on_restored_stand_and_prefs_is_jsonb(engine):
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.check(config)
        assert connection.scalar(text("SELECT data_type FROM information_schema.columns WHERE table_schema='public' AND table_name='platform_user_prefs' AND column_name='prefs'")) == 'jsonb'


def test_restored_copy_has_no_reusable_credentials_or_live_queues(engine):
    with engine.connect() as connection:
        for statement in (
            'SELECT count(*) FROM local_accounts WHERE password_hash IS NOT NULL OR setup_token_hash IS NOT NULL',
            'SELECT count(*) FROM oidc_sessions', 'SELECT count(*) FROM demo_sessions', 'SELECT count(*) FROM login_states',
            'SELECT count(*) FROM marketplace_sync_streams WHERE enabled', 'SELECT count(*) FROM rules WHERE enabled',
            "SELECT count(*) FROM ai_jobs WHERE status IN ('queued','running')",
            "SELECT count(*) FROM marketplace_sync_jobs WHERE status IN ('queued','running','retry')",
        ):
            assert connection.scalar(text(statement)) == 0


def test_login_limit_is_atomic_across_postgres_connections(engine):
    from sqlalchemy.orm import Session
    from apps.api.services.platform_auth import login
    from threading import Barrier
    start = Barrier(8)
    def attempt(index):
        with Session(engine) as db:
            start.wait(timeout=10)
            try:
                login(db, 'concurrency-platform-test', 'synthetic-incorrect-password', '198.51.100.' + str(index + 1))
                return 200
            except HTTPException as error:
                return error.status_code
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert sorted(results) == [401] * 5 + [429] * 3


def test_ip_failure_limit_is_atomic_across_postgres_connections(engine):
    from sqlalchemy.orm import Session
    from apps.api.services.platform_auth import login
    def attempt(index):
        with Session(engine) as db:
            try:
                login(db, 'concurrent-ip-test-' + str(index), 'synthetic-incorrect-password', '203.0.113.7')
                return 200
            except HTTPException as error:
                return error.status_code
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(36)))
    assert sorted(results) == [401] * 30 + [429] * 6


def test_sanitize_audit_and_reset_rollback_together(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        before = connection.scalar(text("SELECT count(*) FROM audit WHERE action='platform.stand.sanitized'"))
        sanitize(connection)
        assert connection.scalar(text("SELECT count(*) FROM audit WHERE action='platform.stand.sanitized'")) == before + 1
        transaction.rollback()
        assert connection.scalar(text("SELECT count(*) FROM audit WHERE action='platform.stand.sanitized'")) == before
