"""Regression checks for the legacy site's shared loopback Next proxy."""
from datetime import timedelta
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from apps.api.local_account_models import LocalAccount
from apps.api.models import Audit, now
from apps.api.platform_models import PlatformLoginAttempt as Attempt
from apps.api.services import local_auth, platform_auth

ORIGIN = 'https://slimteam.planner-rm.test'
PASSWORD = 'synthetic-login-limits-password'
WRONG_PASSWORD = 'synthetic-incorrect-password'


@pytest.fixture
def client(tmp_path, monkeypatch, request):
    from apps.api.main import app
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + str(tmp_path / 'login-limits.db'))
    monkeypatch.setenv('PLATFORM_MODE', 'false')
    monkeypatch.setenv('DEMO_MODE', 'false')
    monkeypatch.setenv('WEB_ORIGIN', ORIGIN)
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    # Isolate the durable 15-minute failure budget from the existing, separate
    # per-minute transport limit (which is still tested in test_local_auth).
    monkeypatch.setenv('REQUEST_LIMIT_LOGIN_REQUESTS', '1000')
    ip = getattr(request, 'param', '127.0.0.1')
    with TestClient(app, headers={'Origin': ORIGIN}, client=(ip, 50100)) as client:
        yield client


def seed_accounts(client, *logins):
    encoded = local_auth.hash_password(PASSWORD)
    with Session(client.app.state.engine) as db:
        for login in logins:
            db.add(LocalAccount(tenant_id='login-tests', login=login, roles=['viewer'], password_hash=encoded, active=True))
        db.commit()


def post_login(client, login, password=PASSWORD):
    return client.post('/auth/local/login', json={'login': login, 'password': password})


def counts(client):
    with Session(client.app.state.engine) as db:
        return (db.scalar(select(func.count()).select_from(Attempt)),
                db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'auth.local.attempt')),
                db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'auth.local.login')))


@pytest.mark.parametrize('client', ['127.0.0.1', '127.42.0.2', '::1', '::ffff:127.0.0.1'], indirect=True)
def test_nine_users_can_sign_in_behind_legacy_loopback_proxy(client):
    users = ['member-' + str(index) for index in range(9)]
    seed_accounts(client, *users)
    assert [post_login(client, login).status_code for login in users] == [200] * 9
    # Successful attempts also never exhaust the same login's own budget.
    assert [post_login(client, users[0]).status_code for _ in range(6)] == [200] * 6
    assert counts(client) == (0, 0, 15)


@pytest.mark.parametrize('client', ['127.0.0.1', '127.42.0.2', '::1'], indirect=True)
def test_five_failures_lock_only_that_login_behind_loopback(client):
    seed_accounts(client, 'target-user', 'other-user')
    assert [post_login(client, ' TARGET-USER ', WRONG_PASSWORD).status_code for _ in range(5)] == [401] * 5
    limited = post_login(client, 'target-user', WRONG_PASSWORD)
    assert limited.status_code == 429 and limited.headers['Retry-After'] == '900'
    assert post_login(client, 'target-user').status_code == 429
    assert post_login(client, 'other-user').status_code == 200
    assert counts(client) == (5, 5, 1)
    with Session(client.app.state.engine) as db:
        audits = list(db.scalars(select(Audit).where(Audit.action == 'auth.local.attempt')))
        assert all(row.tenant_id == '__auth__' and row.detail == {} for row in audits)


def test_loopback_has_no_shared_failure_budget(client):
    assert [post_login(client, 'unknown-' + str(index), WRONG_PASSWORD).status_code for index in range(36)] == [401] * 36
    seed_accounts(client, 'valid-user')
    assert post_login(client, 'valid-user').status_code == 200
    assert counts(client) == (36, 36, 1)


@pytest.mark.parametrize('client', ['198.51.100.7', '2001:db8::7'], indirect=True)
def test_external_ip_rejects_all_attempts_before_password_work_after_thirty_failures(client, monkeypatch):
    seed_accounts(client, 'valid-user')
    # Different logins ensure it is the shared IP budget that fills up.
    assert [post_login(client, 'unknown-' + str(index), WRONG_PASSWORD).status_code for index in range(30)] == [401] * 30
    limited = post_login(client, 'another-unknown', WRONG_PASSWORD)
    assert limited.status_code == 429 and limited.headers['Retry-After'] == '900'
    # Untrusted forwarded headers cannot turn the external peer into loopback.
    assert client.post('/auth/local/login', headers={'X-Forwarded-For': '127.0.0.1'},
                       json={'login': 'another-unknown', 'password': WRONG_PASSWORD}).status_code == 429
    def forbidden(*args, **kwargs): pytest.fail('An exhausted IP must not run the password KDF')
    monkeypatch.setattr(local_auth, 'login', forbidden)
    assert post_login(client, 'valid-user').status_code == 429
    assert counts(client) == (30, 30, 0)


def test_exhausted_external_ip_does_not_run_or_charge_password_checks(client):
    seed_accounts(client, 'valid-user')
    ip = '203.0.113.7'
    with Session(client.app.state.engine) as db:
        for index in range(30):
            platform_auth.record_attempt(db, 'unknown-' + str(index), ip)
        for _ in range(5):
            with pytest.raises(HTTPException) as failure:
                platform_auth.login(db, 'valid-user', WRONG_PASSWORD, ip)
            assert failure.value.status_code == 429
        with pytest.raises(HTTPException) as failure:
            platform_auth.login(db, 'valid-user', PASSWORD, ip)
        assert failure.value.status_code == 429
    assert counts(client) == (30, 30, 0)


def test_successes_do_not_spend_or_reset_existing_login_failures(client):
    seed_accounts(client, 'valid-user')
    assert [post_login(client, 'valid-user', WRONG_PASSWORD).status_code for _ in range(4)] == [401] * 4
    assert [post_login(client, 'valid-user').status_code for _ in range(6)] == [200] * 6
    assert counts(client) == (4, 4, 6)
    assert post_login(client, 'valid-user', WRONG_PASSWORD).status_code == 401
    assert post_login(client, 'valid-user', WRONG_PASSWORD).status_code == 429
    assert counts(client) == (5, 5, 6)


def test_failure_window_expires_and_login_budget_spans_client_ips(client):
    seed_accounts(client, 'valid-user')
    with Session(client.app.state.engine) as db:
        for index in range(5):
            with pytest.raises(HTTPException) as failure:
                platform_auth.login(db, ' VALID-USER ', WRONG_PASSWORD, '198.51.100.' + str(index + 1))
            assert failure.value.status_code == 401
    assert post_login(client, 'valid-user').status_code == 429
    with Session(client.app.state.engine) as db:
        for row in db.scalars(select(Attempt)):
            row.created_at = now() - timedelta(minutes=16)
        db.commit()
    assert post_login(client, 'valid-user').status_code == 200
    assert post_login(client, 'valid-user', WRONG_PASSWORD).status_code == 401
    assert counts(client) == (1, 6, 1)


def test_other_login_errors_are_not_counted_as_invalid_credentials(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise HTTPException(503, 'Личный вход временно недоступен')
    monkeypatch.setattr(local_auth, 'login', unavailable)
    assert post_login(client, 'valid-user').status_code == 503
    assert counts(client) == (0, 0, 0)
