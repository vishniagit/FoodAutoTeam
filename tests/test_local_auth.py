from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
import hashlib
import json
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.role_policy_models import RolePolicy
from apps.api.local_account_models import LocalAccount
from apps.api.models import Audit, Base, DemoSession, OIDCSession, Task, now
from apps.api.workspace_models import Employee
from apps.api.opex_models import CashPayrollGrant
from apps.api.services import local_auth
from apps.api.services.cash_ledger import can_payroll
from scripts.provision_local_admin import provision

PASSWORD = 'synthetic-private-password'


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'local.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[LocalAccount.__table__, OIDCSession.__table__, DemoSession.__table__, Audit.__table__, CashPayrollGrant.__table__, Employee.__table__, Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__, RolePolicy.__table__])
    yield engine
    engine.dispose()


def invitation(engine, **kwargs):
    with Session(engine) as db:
        result = provision(db, login='administrator', tenant='demo', hours=24, **kwargs)
        db.commit()
        return result


def test_one_time_setup_stores_only_hashes_and_uses_real_private_identity(engine):
    entry = invitation(engine, payroll=True)
    with Session(engine) as db:
        account = db.scalar(select(LocalAccount))
        assert account.password_hash is None
        assert account.setup_token_hash == hashlib.sha256(entry['token'].encode()).hexdigest()
        session_cookie = local_auth.setup(db, entry['token'], PASSWORD)
    with Session(engine) as db:
        account = db.scalar(select(LocalAccount))
        assert account.setup_token_hash is None and account.setup_expires_at is None
        assert account.password_hash != PASSWORD and PASSWORD not in account.password_hash
        session = db.scalar(select(OIDCSession))
        assert session.token_hash == hashlib.sha256(session_cookie.encode()).hexdigest()
        assert session.subject == entry['subject'] and session.roles == ['admin']
        assert can_payroll(db, {'id': entry['subject'], 'tenant_id': 'demo', 'demo': False})
        assert not can_payroll(db, {'id': entry['subject'], 'tenant_id': 'other', 'demo': False})
        assert not can_payroll(db, {'id': 'demo:head', 'tenant_id': 'demo', 'demo': True})
        audit = json.dumps([row.detail for row in db.scalars(select(Audit))])
        assert PASSWORD not in audit and entry['token'] not in audit and session_cookie not in audit
        with pytest.raises(HTTPException, match=local_auth.SETUP_ERROR):
            local_auth.setup(db, entry['token'], 'another-synthetic-password')


def test_expired_and_rotated_links_do_not_set_password(engine):
    first = invitation(engine)
    second = invitation(engine)
    with Session(engine) as db:
        with pytest.raises(HTTPException):
            local_auth.setup(db, first['token'], PASSWORD)
        account = db.scalar(select(LocalAccount))
        account.setup_expires_at = now() - timedelta(seconds=1)
        db.commit()
        with pytest.raises(HTTPException):
            local_auth.setup(db, second['token'], PASSWORD)
        assert account.password_hash is None


def test_setup_cas_has_a_single_winner(engine, monkeypatch):
    entry = invitation(engine)
    barrier = Barrier(2)
    real_hash = local_auth.hash_password
    def hash_together(password):
        result = real_hash(password)
        barrier.wait(timeout=10)
        return result
    monkeypatch.setattr(local_auth, 'hash_password', hash_together)
    def attempt(password):
        with Session(engine) as db:
            try:
                return ('ok', local_auth.setup(db, entry['token'], password))
            except HTTPException as error:
                return ('denied', error.status_code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt, password) for password in (PASSWORD, 'other-synthetic-password')]
        results = [future.result(timeout=15) for future in futures]
    assert sorted(result[0] for result in results) == ['denied', 'ok']
    with Session(engine) as db:
        assert len(list(db.scalars(select(OIDCSession)))) == 1


def test_login_salts_passwords_and_cannot_reset_an_existing_account(engine):
    assert local_auth.hash_password(PASSWORD) != local_auth.hash_password(PASSWORD)
    entry = invitation(engine)
    with Session(engine) as db:
        local_auth.setup(db, entry['token'], PASSWORD)
        for login, password in [('unknown', PASSWORD), ('administrator', 'wrong-password-value')]:
            with pytest.raises(HTTPException, match=local_auth.LOGIN_ERROR):
                local_auth.login(db, login, password)
        local_auth.login(db, ' ADMINISTRATOR ', PASSWORD)
        with pytest.raises(ValueError):
            provision(db, login='administrator', tenant='demo', hours=24)


@pytest.mark.parametrize('password', ['', 'short', 'a'*257])
def test_password_bounds_never_consume_the_setup_link(engine, password):
    entry = invitation(engine)
    with Session(engine) as db:
        with pytest.raises(HTTPException):
            local_auth.setup(db, entry['token'], password)
        assert db.scalar(select(LocalAccount)).setup_token_hash is not None


@pytest.fixture
def client(tmp_path, monkeypatch):
    from apps.api.main import app
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + str(tmp_path / 'http.db'))
    monkeypatch.setenv('DEMO_MODE', 'false')
    monkeypatch.setenv('WEB_ORIGIN', 'http://127.0.0.1:3000')
    with TestClient(app, headers={'Origin': 'http://127.0.0.1:3000'}) as client:
        yield client, app.state.engine


def test_http_setup_login_logout_and_cookie_flags(client, caplog):
    client, engine = client
    entry = invitation(engine, payroll=True)
    result = client.post('/v3/auth/accept-invite', json={'token': entry['token'], 'password': PASSWORD})
    assert result.status_code == 200
    assert 'HttpOnly' in result.headers['set-cookie'] and 'SameSite=strict' in result.headers['set-cookie']
    assert result.headers['cache-control'] == 'no-store'
    identity = client.get('/v3/me').json()
    assert identity['id'] == entry['subject'] and identity['roles'] == ['admin']
    assert 'finance.write' in identity['permissions'] and 'team.write' in identity['permissions']
    assert client.post('/auth/logout').status_code == 200
    assert client.get('/v3/me').status_code == 401
    assert client.post('/auth/local/login', json={'login': 'administrator', 'password': PASSWORD}).status_code == 200
    assert client.get('/v3/me').json()['id'] == entry['subject']
    assert PASSWORD not in caplog.text and entry['token'] not in caplog.text


def test_http_rejects_csrf_and_never_echoes_secrets(client):
    client, engine = client
    entry = invitation(engine)
    body = {'token': entry['token'], 'password': PASSWORD}
    assert client.post('/v3/auth/accept-invite', headers={'Origin': 'https://untrusted.test'}, json=body).status_code == 403
    client.headers.pop('Origin')
    assert client.post('/v3/auth/accept-invite', json=body).status_code == 403
    client.headers['Origin'] = 'http://127.0.0.1:3000'
    for invalid in [{'token': entry['token'], 'password': PASSWORD, 'unknown': 'secret'}, {'password': PASSWORD}, [PASSWORD]]:
        result = client.post('/v3/auth/accept-invite', json=invalid)
        assert result.status_code == 400
        assert PASSWORD not in result.text and entry['token'] not in result.text
    assert client.get('/v3/auth/accept-invite?token='+entry['token']).status_code == 405


def test_login_is_subject_to_existing_request_limits(client):
    client, _ = client
    from apps.api.services.request_limits import RequestLimiter, config_from_env
    client.app.state.request_limiter = RequestLimiter(config_from_env({'REQUEST_LIMIT_LOGIN_REQUESTS': '1'}))
    body = {'login': 'administrator', 'password': PASSWORD}
    assert client.post('/auth/local/login', json=body).status_code == 401
    limited = client.post('/auth/local/login', json=body)
    assert limited.status_code == 429 and 'Retry-After' in limited.headers


def test_offline_cli_writes_only_a_private_fragment_file(client, tmp_path, monkeypatch, capsys):
    from scripts.provision_local_admin import main
    _, engine = client
    output = tmp_path / 'private-invitation.json'
    monkeypatch.setenv('DATABASE_URL', str(engine.url))
    monkeypatch.setattr(sys, 'argv', ['provision_local_admin.py', '--web-origin', 'https://workspace.example.test',
        '--output', str(output), '--grant-payroll', '--apply'])
    main()
    invitation = json.loads(output.read_text())
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert invitation['url'].startswith('https://workspace.example.test/login#setup=')
    assert invitation['url'] not in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main()


def test_deactivation_blocks_an_existing_local_session_immediately(client):
    client, engine = client
    entry = invitation(engine)
    assert client.post('/v3/auth/accept-invite', json={'token': entry['token'], 'password': PASSWORD}).status_code == 200
    assert client.get('/v3/me').status_code == 200
    with Session(engine) as db:
        db.scalar(select(LocalAccount)).active = False
        db.commit()
    assert client.get('/v3/me').status_code == 403
    assert client.post('/auth/local/login', json={'login': 'administrator', 'password': PASSWORD}).status_code == 401
