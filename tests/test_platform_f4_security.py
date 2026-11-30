"""F4 security regressions on isolated SQLite, with no external I/O."""
import socket
from hashlib import sha256
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from apps.api import platform_main
from apps.api.main import app
from apps.api.models import OIDCSession, Notification
from apps.api.platform_models import PlatformLoginAttempt as Attempt
from apps.api.local_account_models import LocalAccount
from apps.api.security import actor
from apps.api.services import local_auth, platform_auth, platform_users, ai_tables
from apps.api.ai_table_schemas import ACL
from test_api import client, login  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **kw):
        raise AssertionError('F4 must not connect to external services')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)


def test_download_csp_and_hardening_headers(tmp_path, client):
    from starlette.responses import Response
    outer = platform_main.create_app(tmp_path)
    @outer.get('/f4-download')
    def download():
        return Response(b'x'*4000, headers={'Content-Security-Policy': "default-src 'none'; sandbox"})
    # Register before the catch-all SPA mount.
    outer.router.routes.insert(0, outer.router.routes.pop())
    c = TestClient(outer)
    response = c.get('/f4-download', headers={'Accept-Encoding': 'gzip'})
    assert response.headers['Content-Security-Policy'] == "default-src 'none'; sandbox"
    assert response.headers['Content-Encoding'] == 'gzip'
    assert response.headers['Strict-Transport-Security'].startswith('max-age=31536000')
    assert response.headers['Cross-Origin-Opener-Policy'] == 'same-origin'
    assert response.headers['Permissions-Policy']
    for path in ('/api/docs', '/api/redoc', '/api/openapi.json', '/docs', '/redoc', '/openapi.json'):
        # Outer extensionless paths use SPA fallback; inner docs must be unavailable.
        if path.startswith('/api/'):
            assert c.get(path).status_code == 404
    assert '/v3/products' in app.openapi()['paths']


def test_default_table_is_owner_only_and_cost_binding_overrides_owner(client):
    assert ACL().model_dump() == {'read': [], 'write': []}
    login(client)
    row = client.post('/v3/tables', json={'name': 'Личная таблица'}).json()
    assert row['acl'] == {'read': [], 'write': []}
    login(client, 'designer')
    for suffix in ('', '/rows', '/history', '/export.xlsx'):
        assert client.get('/v3/tables/'+row['id']+suffix).status_code == 403
    obj = type('Table', (), dict(tenant_id='demo', owner='designer', source_kind='user',
        binding={'target': 'product_costs'}, acl={'read': ['designer'], 'write': ['designer']}))()
    assert not ai_tables.can_access(obj, {'id': 'designer', 'tenant_id': 'demo', 'roles': ['designer']})


def test_binding_restricts_acl_money_and_confirmation(client):
    login(client)
    obj = client.post('/v3/tables', json={'name': 'Себестоимость', 'acl': {'read': ['designer'], 'write': ['designer']}}).json()
    for key, kind in [('sku', 'text'), ('purchase', 'money'), ('delivery', 'money'), ('packaging', 'money'), ('confirmed', 'checkbox')]:
        assert client.post(f"/v3/tables/{obj['id']}/columns", json={'key': key, 'title': key, 'type': kind}).status_code == 201
    current = client.get(f"/v3/tables/{obj['id']}").json()
    r = client.put(f"/v3/tables/{obj['id']}/binding", json={
        'version': current['version'], 'target': 'product_costs',
        'columns': {k: k for k in ('sku', 'purchase', 'delivery', 'packaging', 'confirmed')}})
    assert r.status_code == 200, r.text
    current = client.get(f"/v3/tables/{obj['id']}").json()
    assert set(current['acl']['read']) == {'finance', 'head', 'admin'}
    for col in current['columns']:
        if col['key'] != 'sku':
            assert col['config']['permission'] == 'finance.read'
    login(client, 'designer')
    assert client.get(f"/v3/tables/{obj['id']}/rows").status_code == 403


def test_ip_bucket_is_checked_before_kdf(client, monkeypatch):
    keys = platform_auth.buckets('unknown-user', '198.51.100.20')
    with Session(app.state.engine) as db:
        for i in range(platform_auth.IP_LIMIT):
            db.add(Attempt(id=str(i), login_hash=sha256(str(i).encode()).hexdigest(), ip_hash=keys[1]))
        db.commit()
        monkeypatch.setattr(local_auth, 'verify_password', lambda *_: pytest.fail('KDF must not run for a full IP bucket'))
        with pytest.raises(HTTPException) as error:
            platform_auth.login(db, 'unknown-user', 'unknown-password', '198.51.100.20')
        assert error.value.status_code == 429


def test_kdf_concurrency_is_bounded():
    assert local_auth._KDF_SLOTS.acquire(False)
    assert local_auth._KDF_SLOTS.acquire(False)
    try:
        with pytest.raises(HTTPException) as error:
            local_auth.verify_password('unknown-password', None)
        assert error.value.status_code == 429
    finally:
        local_auth._KDF_SLOTS.release(); local_auth._KDF_SLOTS.release()


def test_wrong_old_password_consumes_budget_and_sessions_are_capped(client):
    user = {'id': 'local:f4', 'tenant_id': 'demo', 'roles': ['head']}
    with Session(app.state.engine) as db:
        account = LocalAccount(id='f4', tenant_id='demo', login='f4-user', roles=['head'],
                               password_hash=local_auth.hash_password('synthetic-password'))
        db.add(account); db.commit()
        for _ in range(5):
            with pytest.raises(HTTPException) as error:
                platform_users.change_password(db, user, 'incorrect-password', 'new-synthetic-password', None, '198.51.100.21')
            assert error.value.status_code == 400
        with pytest.raises(HTTPException) as error:
            platform_users.change_password(db, user, 'incorrect-password', 'new-synthetic-password', None, '198.51.100.21')
        assert error.value.status_code == 429
        for _ in range(12):
            local_auth.issue_session(db, account); db.commit()
        assert db.scalar(select(func.count()).select_from(OIDCSession).where(OIDCSession.subject == user['id'])) == local_auth.MAX_ACTIVE_SESSIONS


def test_onec_key_metadata_and_durable_rotation_notices(client):
    login(client)
    assert client.post('/v3/settings/onec-stock/key').status_code == 200
    assert client.post('/v3/settings/onec-stock/key').status_code == 200
    assert client.delete('/v3/settings/onec-stock/key').status_code == 200
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind.like('integration.key_%'))) == 6
    login(client, 'designer')
    assert client.get('/v3/settings/onec-stock').json()['key'] is None
    assert client.get('/v3/settings/onec-stock').json()['key'] is None
    assert client.post('/v3/settings/onec-stock/key').status_code == 403


@pytest.mark.parametrize('file_ref', ['javascript:alert(1)', 'data:text/html,x', 'http://example.test/x', '//example.test/x'])
def test_document_rejects_unsafe_url(file_ref):
    from pydantic import ValidationError
    from apps.api.domains.product_documents import DocumentInput
    with pytest.raises(ValidationError):
        DocumentInput(sku_id='sku', kind='certificate', number='12', valid_from='2026-01-01',
                      valid_until='2026-12-31', file_ref=file_ref, request_id='f4-request')
