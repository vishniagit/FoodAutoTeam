import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit, OIDCSession, now
from apps.api.local_account_models import LocalAccount
from apps.api.platform_models import PlatformLoginAttempt, PlatformUserPrefs
from scripts.provision_local_admin import provision

ORIGIN = 'https://platform.slimteam.test'
OLD_ORIGIN = 'https://old.slimteam.test'
PASSWORD = 'synthetic-platform-password'


@pytest.fixture
def client(tmp_path, monkeypatch):
    from apps.api.platform_main import create_app
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + str(tmp_path / 'platform.db'))
    monkeypatch.setenv('PLATFORM_MODE', 'true')
    monkeypatch.setenv('DEMO_MODE', 'true')
    monkeypatch.setenv('WEB_ORIGIN', OLD_ORIGIN + ', ' + ORIGIN)
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    app = create_app(tmp_path / 'dist')
    with TestClient(app, headers={'Origin': ORIGIN}) as client:
        yield client


def login_owner(client, tenant='demo', login='owner'):
    with Session(client.app.state.engine) as db:
        invitation = provision(db, login=login, tenant=tenant, hours=72)
        db.commit()
    response = client.post('/api/v3/auth/accept-invite', json={'token': invitation['token'], 'password': PASSWORD})
    assert response.status_code == 200, response.text
    return invitation


def create_user(client, login='manager', roles=None):
    return client.post('/api/v3/admin/users', json={'name': 'Тестовый сотрудник', 'login': login, 'roles': roles or ['marketplace_manager']})


def token(invitation):
    return parse_qs(urlsplit(invitation['setup_path']).fragment)['setup'][0]


def test_me_prefs_are_personal_tenant_scoped_and_audited(client):
    assert client.get('/api/v3/me').status_code == 401
    assert client.put('/api/v3/me/prefs', json={}).status_code == 401
    assert client.get('/api/v3/events').status_code == 401
    assert client.post('/api/v3/auth/password', json={'old_password': PASSWORD, 'password': PASSWORD}).status_code == 401
    login_owner(client)
    me = client.get('/api/v3/me').json()
    from apps.api.domains.platform_v3.schemas import Prefs
    assert me['prefs'] == Prefs().model_dump()
    assert me['available_roles']['designer'] == 'Дизайнер'
    assert 'admin' in me['domain_roles']['sales'] and 'finance' in me['sections']
    value = {**Prefs().model_dump(), 'theme': 'dark', 'density': 'compact', 'pinned_sections': ['products', 'tasks']}
    assert client.put('/api/v3/me/prefs', json=value).json() == value
    assert client.get('/api/v3/me').json()['prefs'] == value
    assert client.put('/api/v3/me/prefs', json={'theme': 'invented'}).status_code == 422
    login_owner(client, tenant='other', login='other-owner')
    assert client.get('/api/v3/me').json()['prefs']['theme'] == 'system'
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(PlatformUserPrefs)))) == 1
        assert db.scalar(select(Audit).where(Audit.action == 'platform.prefs.updated')).detail == value


def test_user_invite_accept_password_roles_block_reset_and_audit(client):
    assert client.get('/api/v3/admin/users').status_code == 401
    login_owner(client)
    result = create_user(client)
    assert result.status_code == 201, result.text
    invitation = result.json()
    identity = invitation['user']['id']
    assert invitation['user']['name'] == 'Тестовый сотрудник'
    with Session(client.app.state.engine) as db:
        account = db.get(LocalAccount, identity)
        assert account.setup_token_hash == hashlib.sha256(token(invitation).encode()).hexdigest()
        assert account.setup_expires_at.replace(tzinfo=now().tzinfo) > now() + timedelta(hours=71)
    assert create_user(client).status_code == 409
    assert create_user(client, 'invalid-role', ['unknown_role']).status_code == 422
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': PASSWORD}).status_code == 200
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': PASSWORD}).status_code == 400
    assert client.get('/api/v3/admin/users').status_code == 403
    assert create_user(client, 'forbidden').status_code == 403
    assert client.put('/api/v3/admin/users/' + identity, json={'roles': ['admin'], 'active': True, 'version': 2}).status_code == 403
    assert client.post('/api/v3/admin/users/' + identity + '/reset-password', json={'version': 2}).status_code == 403
    old_cookie = client.cookies.get('slim_session')
    assert client.post('/api/v3/auth/password', json={'old_password': 'wrong-password', 'password': PASSWORD + '-new'}).status_code == 400
    assert client.post('/api/v3/auth/password', json={'old_password': PASSWORD, 'password': PASSWORD + '-new'}).status_code == 200
    assert client.cookies.get('slim_session') != old_cookie
    with Session(client.app.state.engine) as db:
        assert db.get(OIDCSession, hashlib.sha256(old_cookie.encode()).hexdigest()) is None
    assert client.post('/api/auth/local/login', json={'login': 'owner', 'password': PASSWORD}).status_code == 200
    users = client.get('/api/v3/admin/users').json()['items']
    account = next(u for u in users if u['id'] == identity)
    body = {'version': account['version'], 'roles': ['designer'], 'active': False}
    updated = client.put('/api/v3/admin/users/' + identity, json=body)
    assert updated.status_code == 200
    assert client.put('/api/v3/admin/users/' + identity, json=body).status_code == 409
    assert client.post('/api/auth/local/login', json={'login': 'manager', 'password': PASSWORD + '-new'}).status_code == 401
    body.update(version=updated.json()['version'], active=True)
    active = client.put('/api/v3/admin/users/' + identity, json=body).json()
    reset = client.post('/api/v3/admin/users/' + identity + '/reset-password', json={'version': active['version']})
    assert reset.status_code == 200
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(reset.json()), 'password': PASSWORD + '-reset'}).status_code == 200
    assert client.get('/api/v3/me').json()['roles'] == ['designer']
    with Session(client.app.state.engine) as db:
        audit = json.dumps([r.detail for r in db.scalars(select(Audit))])
        assert token(invitation) not in audit and PASSWORD not in audit and token(reset.json()) not in audit


def test_users_empty_tenant_cross_tenant_and_head_access(client):
    from apps.api.main import app as api
    from apps.api.domains.platform_v3.users import owner
    api.dependency_overrides[owner] = lambda: {'id': 'oidc:synthetic', 'tenant_id': 'empty', 'roles': ['head']}
    try:
        assert client.get('/api/v3/admin/users').json() == {'items': []}
    finally:
        api.dependency_overrides.pop(owner)
    login_owner(client)
    invited = create_user(client, 'head-user', ['head']).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invited), 'password': PASSWORD}).status_code == 200
    assert client.get('/api/v3/admin/users').status_code == 200
    assert create_user(client, 'by-head').status_code == 201
    login_owner(client, tenant='other', login='other-owner')
    assert len(client.get('/api/v3/admin/users').json()['items']) == 1
    assert client.put('/api/v3/admin/users/' + invited['user']['id'], json={'roles': ['viewer'], 'active': False, 'version': 3}).status_code == 404
    owner = client.get('/api/v3/admin/users').json()['items'][0]
    assert client.put('/api/v3/admin/users/' + owner['id'], json={'roles': ['viewer'], 'active': False, 'version': owner['version']}).status_code == 422


def test_expired_invitation_and_password_errors_do_not_echo_secrets(client):
    login_owner(client)
    invitation = create_user(client).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': 'short'}).status_code == 400
    with Session(client.app.state.engine) as db:
        db.get(LocalAccount, invitation['user']['id']).setup_expires_at = now() - timedelta(seconds=1)
        db.commit()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': PASSWORD}).status_code == 400
    response = client.post('/api/v3/auth/password', json={'old_password': PASSWORD, 'password': {'secret': PASSWORD}})
    assert response.status_code == 400 and PASSWORD not in response.text


@pytest.mark.parametrize('origin', [ORIGIN, OLD_ORIGIN])
def test_both_origins_login_logout_and_csrf(client, origin):
    client.headers['Origin'] = origin
    login_owner(client)
    assert client.post('/api/auth/logout').status_code == 200
    assert client.post('/api/auth/local/login', json={'login': 'owner', 'password': PASSWORD}).status_code == 200
    assert client.get('/api/v3/me').status_code == 200
    assert client.put('/api/v3/me/prefs', json={'theme': 'dark'}, headers={'Origin': 'https://evil.test'}).status_code == 403
    assert client.post('/api/auth/logout', headers={'Origin': 'https://evil.test'}).status_code == 403
    client.headers.pop('Origin')
    assert client.post('/api/auth/logout').status_code == 403


def test_platform_mode_disables_demo_even_when_demo_mode_is_true(client):
    for path in ('/api/auth/demo', '/api/demo/login', '/api/demo/anything'):
        assert client.post(path, json={'role': 'head'}).status_code == 404
    assert client.get('/api/health').json()['demo'] is False


def test_mounted_api_preserves_core_login_and_upload_limits(client):
    from apps.api.main import app as api
    from apps.api.services.request_limits import RequestLimiter, config_from_env
    api.state.request_limiter = RequestLimiter(config_from_env({'REQUEST_LIMIT_LOGIN_REQUESTS': '1'}))
    body = {'login': 'unknown', 'password': PASSWORD}
    assert client.post('/api/auth/local/login', json=body).status_code == 401
    assert client.post('/api/auth/local/login', json=body).status_code == 429
    api.state.request_body_limit = 1024
    api.state.document_upload_body_limit = 2048
    upload_path = '/api/v3/products/catalog/documents/does-not-exist'
    assert client.post(upload_path, content=b'x' * 1500).status_code != 413
    assert client.post(upload_path, content=b'x' * 2500).status_code == 413
    assert client.post('/api/does-not-exist', content=b'x' * 1500).status_code == 413


def test_durable_limits_per_login_and_ip_and_window(client):
    body = {'login': 'unknown', 'password': PASSWORD}
    for _ in range(5):
        assert client.post('/api/auth/local/login', json=body).status_code == 401
    assert client.post('/api/auth/local/login', json=body).status_code == 429
    assert client.post('/api/auth/local/login', json={**body, 'login': 'another'}).status_code == 401
    with Session(client.app.state.engine) as db:
        attempts = list(db.scalars(select(PlatformLoginAttempt)))
        assert len(attempts) == 6 and all(a.login_hash != 'unknown' for a in attempts)
        for row in attempts:
            row.created_at = now() - timedelta(minutes=16)
        db.commit()
    assert client.post('/api/auth/local/login', json=body).status_code == 401
    from apps.api.services.platform_auth import record_attempt
    from fastapi import HTTPException
    with Session(client.app.state.engine) as db:
        for ip in ('ip2', 'ip3', 'ip4', 'ip5'):
            record_attempt(db, ' UNKNOWN ', ip)
        with pytest.raises(HTTPException) as error:
            record_attempt(db, 'unknown', 'ip6')
        assert error.value.status_code == 429


def test_health_empty_and_existing_data(client):
    assert client.get('/api/v3/health').status_code == 401
    login_owner(client)
    result = client.get('/api/v3/health')
    assert result.status_code == 200, result.text
    assert result.json()['ai']['state'] == 'no_data'
    assert all(row['last_success_at'] is None and row['reason'] for row in result.json()['marketplaces'])
    from apps.api.ai_job_models import AIJob
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceStream
    with Session(client.app.state.engine) as db:
        account = MarketplaceAccount(tenant_id='demo', provider='wb', account_key='one', label='WB', secret_ref='unused')
        db.add(account); db.flush()
        db.add(MarketplaceStream(tenant_id='demo', account_id=account.id, kind='orders', interval_minutes=60, last_success_at=now()))
        db.add(AIJob(tenant_id='demo', requested_by='someone', task_code='day_summary', subject_type='day', subject_id='today', idempotency_key='one-job', status='running', lease_until=now() - timedelta(seconds=1)))
        db.commit()
    data = client.get('/api/v3/health').json()
    assert data['marketplaces'][0]['last_success_at'] is not None
    assert data['ai']['state'] == 'lease_expired'


def test_spa_placeholder_asset_cache_security_and_api_404(client, tmp_path):
    result = client.get('/')
    assert result.status_code == 200 and 'SlimTeam' in result.text
    assert result.headers['cache-control'] == 'no-cache'
    assert client.get('/products/123').status_code == 200
    assert client.get('/assets/missing.js').status_code == 404
    assert client.get('/api/v3/typo').status_code == 404
    dist = tmp_path / 'dist'
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').write_text('<html>real-index</html>')
    (dist / 'assets/app-a1.js').write_text('const ok = true;')
    assert client.get('/tasks/123').text == '<html>real-index</html>'
    assert 'immutable' in client.get('/assets/app-a1.js').headers['cache-control']
    assert client.get('/index.html').headers['cache-control'] == 'no-cache'
    assert result.headers['x-frame-options'] == 'DENY' and "frame-ancestors 'none'" in result.headers['content-security-policy']


def test_openapi_v3_contract(client):
    assert client.get('/api/openapi.json').status_code == 404
    from apps.api.main import app
    schema = app.openapi()
    paths = schema['paths']
    for path in ('/v3/me', '/v3/me/prefs', '/v3/health', '/v3/events', '/v3/admin/users', '/v3/auth/accept-invite', '/v3/auth/password'):
        assert path in paths
    assert paths['/v3/me']['get']['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/Me')
    assert paths['/v3/auth/accept-invite']['post']['requestBody']['content']['application/json']['schema']['properties']['password']['writeOnly']


def test_sse_snapshot_is_private_and_rechecks_session(client):
    from fastapi import HTTPException
    from starlette.requests import Request
    from apps.api.main import app as api
    from apps.api.domains.platform_v3.events import snapshot
    from apps.api.ai_job_models import AIJob
    from apps.api.models import Notification, Task
    login_owner(client)
    subject = client.get('/api/v3/me').json()['id']
    with Session(client.app.state.engine) as db:
        for tenant, owner, key in [('demo', subject, 'own'), ('demo', 'other-person', 'private'), ('other', subject, 'other-tenant')]:
            db.add(AIJob(tenant_id=tenant, requested_by=owner, task_code='day_summary', subject_type='day', subject_id='today', idempotency_key=key, status='queued'))
        task = Task(tenant_id='demo', title='Synthetic task', role='admin', due_at=now())
        db.add(task); db.flush()
        db.add(Notification(tenant_id='demo', kind='task.overdue', object_ref=task.id, role='admin', title='Allowed'))
        db.add(Notification(tenant_id='other', kind='task.overdue', object_ref=task.id, role='admin', title='Hidden'))
        db.commit()
    request = Request({'type': 'http', 'method': 'GET', 'path': '/v3/events', 'app': api,
                       'headers': [(b'cookie', ('slim_session=' + client.cookies.get('slim_session')).encode())],
                       'client': ('127.0.0.1', 1), 'query_string': b''})
    rows = snapshot(request, now() - timedelta(minutes=1))
    assert [r[0] for r in rows].count('ai_job') == 1
    assert [r[0] for r in rows].count('notification') == 1
    with Session(client.app.state.engine) as db:
        db.scalar(select(LocalAccount).where(LocalAccount.login == 'owner')).active = False
        db.commit()
    with pytest.raises(HTTPException) as error:
        snapshot(request, now() - timedelta(minutes=1))
    assert error.value.status_code == 403


def test_sse_emits_ready_changes_heartbeat_and_closes_on_auth_failure(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from fastapi import HTTPException
    from apps.api.domains.platform_v3 import events as module
    clock = iter([0, 21, 21])
    monkeypatch.setattr(module, 'time', SimpleNamespace(monotonic=lambda: next(clock)))
    monkeypatch.setattr(module, 'POLL_SECONDS', 0)
    def snapshot(request, since):
        if getattr(request, 'polled', False):
            raise HTTPException(401)
        request.polled = True
        return [('ai_job', 'one', 'version', {'id': 'one', 'status': 'done'})]
    monkeypatch.setattr(module, 'snapshot', snapshot)
    class Request:
        async def is_disconnected(self):
            return False
    async def collect():
        return [frame async for frame in module.events(Request())]
    frames = asyncio.run(collect())
    assert frames[0].startswith('event: ready')
    assert frames[1].startswith('event: ai_job') and 'done' in frames[1]
    assert frames[2] == ': heartbeat\n\n'
    assert frames[3].startswith('event: auth_required')
