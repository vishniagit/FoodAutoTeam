import hashlib
import secrets
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import DemoSession, now
from apps.api.services.audit import log

ORIGIN = {'Origin': 'http://127.0.0.1:3000'}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('DEMO_MODE', 'true')
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + str(tmp_path / 'test.db'))
    with TestClient(app, headers=ORIGIN) as client:
        yield client
    app.dependency_overrides.clear()


def login(client, role='head'):
    """Issue a synthetic role session for shared API tests."""
    previous = client.cookies.get('slim_session')
    token = secrets.token_urlsafe(32)
    with Session(client.app.state.engine) as db:
        if previous:
            row = db.get(DemoSession, hashlib.sha256(previous.encode()).hexdigest())
            if row:
                db.delete(row)
        db.add(DemoSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), role=role,
                           expires_at=now() + timedelta(hours=8)))
        db.commit()
    host = client.base_url.host
    cookie_domain = host if '.' in host else host + '.local'
    client.cookies.set('slim_session', token, domain=cookie_domain, path='/')


def test_audit_immutable(client):
    with Session(app.state.engine) as db:
        log(db, {'id': 'test', 'tenant_id': 'demo'}, 'test.audit', {})
        db.commit()
    with app.state.engine.begin() as conn:
        with pytest.raises(Exception, match='append-only'):
            conn.execute(text("UPDATE audit SET actor = 'fake'"))
        with pytest.raises(Exception, match='append-only'):
            conn.execute(text('DELETE FROM audit'))


def test_csrf_logout_expiration_and_rotation(client):
    login(client)
    old_hash = hashlib.sha256(client.cookies['slim_session'].encode()).hexdigest()
    assert client.post('/auth/logout', headers={'Origin': 'https://evil.example'}).status_code == 403
    login(client, 'buyer')
    with Session(app.state.engine) as db:
        assert db.get(DemoSession, old_hash) is None
        session = db.get(DemoSession, hashlib.sha256(client.cookies['slim_session'].encode()).hexdigest())
        session.expires_at = now() - timedelta(seconds=1)
        db.commit()
    assert client.get('/v3/me').status_code == 401
    login(client)
    assert client.post('/auth/logout').status_code == 200
    assert client.get('/v3/me').status_code == 401


def test_demo_route_removed_and_bearer_fail_closed(client, monkeypatch):
    assert client.post('/auth/demo', json={'role': 'head'}).status_code == 404
    login(client)
    monkeypatch.setenv('DEMO_MODE', 'false')
    assert client.get('/v3/me').status_code == 401
    assert client.get('/v3/me', headers={'Authorization': 'Bearer fake'}).status_code == 503
