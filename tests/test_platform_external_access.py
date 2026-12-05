"""External access tests use a private database and in-process HTTP transports."""
import hashlib
import hmac
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from apps.api.ai_table_models import AITable, AITableColumn, AITableRow
from apps.api.database import migrate
from apps.api.domains import notifications
from apps.api.external_access_models import PushDevice, PushReceipt, ReadToken, Webhook, WebhookAttempt, WebhookDelivery
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceJob
from apps.api.models import Approval, Audit, Notification, NotificationRead, OIDCSession, Task, now
from apps.api.notification_models import NotificationPreference
from apps.api.report_models import BITS, FactSKUDay, SavedReport
from apps.api.services import external_exports, external_http, external_identity, external_push, external_tokens, external_webhooks
from apps.api.services import notification_inbox
from apps.api.services.audit import log
from apps.api.workspace_models import Employee, OutboxEvent
from fastapi.testclient import TestClient

SETTINGS = '/v3/settings'
EXPORT = '/v3/export'
TENANT = 'ext1-test'
HEAD = 'local:ext1-head'
MANAGER = 'local:ext1-manager'
ORIGIN = 'http://testserver'


def session(db, identity, roles, tenant=TENANT):
    cookie = uuid4().hex
    db.add(LocalAccount(id=identity[6:], tenant_id=tenant, login=identity[6:], password_hash='test', roles=roles, active=True))
    db.add(OIDCSession(token_hash=hashlib.sha256(cookie.encode()).hexdigest(), subject=identity,
                       tenant_id=tenant, roles=roles, expires_at=now() + timedelta(days=1)))
    return cookie


@pytest.fixture
def stand(tmp_path, monkeypatch):
    url = f'sqlite:///{tmp_path / "external.db"}'
    monkeypatch.setenv('DATABASE_URL', url)
    monkeypatch.setenv('WEB_ORIGIN', ORIGIN)
    monkeypatch.setenv('PLATFORM_MODE', 'true')
    monkeypatch.setenv('API_READ_REQUESTS_PER_MINUTE', '5000')
    monkeypatch.delenv('WEB_PUSH_VAPID_PUBLIC', raising=False)
    monkeypatch.delenv('WEB_PUSH_VAPID_PRIVATE', raising=False)
    monkeypatch.delenv('WEB_PUSH_SUBJECT', raising=False)
    with TestClient(app, headers={'Origin': ORIGIN}) as api:
        with Session(app.state.engine) as db:
            head = session(db, HEAD, ['head'])
            manager = session(db, MANAGER, ['marketplace_manager'])
            other = session(db, 'local:foreign-head', ['head'], 'other-tenant')
            db.commit()
        api.cookies.set('slim_session', head)
        yield api, app.state.engine, head, manager, other


def issue(api, scopes=('tasks',), days=90):
    response = api.post(SETTINGS + '/api-tokens', json={'name': 'Учебная выгрузка', 'scopes': scopes, 'days': days})
    assert response.status_code == 201, response.json().get('detail')
    return response.json()


def test_read_only_token_authority_revocation_and_safe_query(stand, capsys):
    api, engine, head, manager, other = stand
    assert api.get(SETTINGS + '/api-tokens').json() == []
    issued = issue(api)
    secret = issued['token']
    headers = {'Authorization': f'Bearer {secret}'}
    assert api.get('/v3/tasks', headers=headers).status_code == 200
    assert api.get('/v3/sales/overview', headers=headers).status_code == 403
    assert api.get(SETTINGS + '/api-tokens', headers=headers).status_code == 403
    for method in ('POST', 'PATCH', 'DELETE', 'OPTIONS'):
        assert api.request(method, '/v3/tasks', headers=headers).status_code == 403
    assert api.get('/v3/tasks', params={'token': secret}).status_code == 403
    assert api.get(EXPORT + '/tasks.json', params={'token': secret}).json()['rows'] == []
    assert api.head(EXPORT + '/tasks.csv', headers={'X-Api-Key': secret}).status_code == 200
    assert api.get(EXPORT + '/tasks.json', params=[('token', secret), ('token', secret)]).status_code == 401
    assert api.get(EXPORT + '/tasks.csv', headers=headers | {'X-Api-Key': secret}).status_code == 401
    assert api.get(EXPORT + '/pnl.json', params={'token': secret}).status_code == 403
    assert secret not in capsys.readouterr().err
    with Session(engine) as db:
        row = db.get(ReadToken, issued['id'])
        assert row.token_hash == hashlib.sha256(secret.encode()).hexdigest()
        assert row.prefix == secret[6:12]
        assert row.last_used_at is not None
        db.add(Task(id='own-task', tenant_id=TENANT, title='=Пример', role='head'))
        db.add(Task(id='foreign-task', tenant_id='other-tenant', title='Другой тенант', role='head'))
        db.commit()
    assert [row[0] for row in api.get(EXPORT + '/tasks.json', headers=headers).json()['rows']] == ['own-task']
    assert "'=Пример" in api.get(EXPORT + '/tasks.csv', headers=headers).text
    api.cookies.set('slim_session', manager)
    assert api.get(SETTINGS + '/api-tokens').status_code == 403
    assert api.post(SETTINGS + '/api-tokens', json={'name': 'a', 'scopes': ['tasks']}).status_code == 403
    assert api.delete(SETTINGS + '/api-tokens/' + issued['id']).status_code == 403
    api.cookies.set('slim_session', other)
    assert api.get(SETTINGS + '/api-tokens').json() == []
    assert api.delete(SETTINGS + '/api-tokens/' + issued['id']).status_code == 404
    api.cookies.set('slim_session', head)
    assert all('token' not in row for row in api.get(SETTINGS + '/api-tokens').json())
    assert api.delete(SETTINGS + '/api-tokens/' + issued['id']).status_code == 200
    assert api.get('/v3/tasks', headers=headers).status_code == 401
    with Session(engine) as db:
        events = db.scalars(select(Audit).where(Audit.action.like('api_token.%')).order_by(Audit.created_at)).all()
        assert [row.action for row in events] == ['api_token.created', 'api_token.revoked']
        assert all(secret not in str(row.detail) for row in events)


def test_token_rate_expiry_and_owner_role_change(stand, monkeypatch):
    api, engine, *_ = stand
    issued = issue(api, ('sales',))
    headers = {'X-Api-Key': issued['token']}
    instant = now()
    monkeypatch.setattr(external_tokens, 'now', lambda: instant)
    with Session(engine) as db:
        row = db.get(ReadToken, issued['id'])
        row.request_times = [instant.timestamp() - 3] * 59
        db.commit()
    assert api.get(EXPORT + '/sales.json', headers=headers).status_code == 200
    limit = api.get(EXPORT + '/sales.json', headers=headers)
    assert limit.status_code == 429 and limit.headers['Retry-After'] == '57'
    instant += timedelta(seconds=58)
    assert api.get(EXPORT + '/sales.json', headers=headers).status_code == 200
    with Session(engine) as db:
        first_use = db.get(ReadToken, issued['id']).last_used_at
        assert first_use == instant.replace(tzinfo=None) - timedelta(seconds=58)
        db.get(LocalAccount, HEAD[6:]).roles = ['designer']
        db.commit()
    assert api.get(EXPORT + '/sales.json', headers=headers).status_code == 403
    instant += timedelta(days=91)
    assert api.get(EXPORT + '/sales.json', headers=headers).status_code == 401


def test_unrelated_api_key_is_ignored_and_head_does_not_export(stand, monkeypatch):
    api, engine, *_ = stand
    unrelated = {'X-Api-Key': 'legacy-integration-key'}
    assert api.get('/v3/tasks', headers=unrelated).status_code == 200
    issued = issue(api)
    auth = {'Authorization': f'Bearer {issued["token"]}'}
    assert api.get('/v3/tasks', headers=auth | unrelated).status_code == 200
    assert api.get('/v3/tasks', headers={'X-Api-Key': 'sk_ro_invalid'}).status_code == 401
    assert api.get(EXPORT + '/tasks.json', headers=auth).status_code == 200
    monkeypatch.setattr(external_exports, 'tasks', lambda *_: pytest.fail('HEAD built the export'))
    for fmt in ('csv', 'json'):
        response = api.head(f'{EXPORT}/tasks.{fmt}', headers=auth)
        assert response.status_code == 200 and not response.content
        assert response.headers['Content-Disposition'] == f'attachment; filename="tasks.{fmt}"'
    with Session(engine) as db:
        events = db.scalars(select(Audit).where(Audit.action == 'external_data.exported')).all()
        assert [event.detail['token_id'] for event in events] == [issued['id']]


def test_local_role_upgrade_does_not_extend_token(stand):
    api, engine, *_ = stand
    issued = issue(api)
    headers = {'X-Api-Key': issued['token']}
    with Session(engine) as db:
        person = db.get(LocalAccount, HEAD[6:])
        person.roles = ['head', 'admin']
        db.commit()
        assert external_identity.current(db, TENANT, HEAD, ['head'], limit_local_roles=True)['roles'] == ['head']
    assert api.get(EXPORT + '/tasks.json', headers=headers).status_code == 200
    with Session(engine) as db:
        db.get(LocalAccount, HEAD[6:]).roles = ['admin']
        db.commit()
    assert api.get(EXPORT + '/tasks.json', headers=headers).status_code == 403


def test_all_export_adapters_empty_and_saved_object_errors(stand):
    api, _, *_ = stand
    issued = issue(api, ('tasks', 'catalog', 'finance', 'reports', 'tables', 'sales'))
    headers = {'Authorization': 'Bearer ' + issued['token']}
    for dataset in ('sales', 'tasks', 'stock', 'pnl'):
        assert api.get(f'{EXPORT}/{dataset}.json', headers=headers).status_code == 200
        assert api.get(f'{EXPORT}/{dataset}.csv', headers=headers).headers['content-type'].startswith('text/csv')
    for dataset in ('table', 'report'):
        assert api.get(f'{EXPORT}/{dataset}.json', headers=headers).status_code == 422
        assert api.get(f'{EXPORT}/{dataset}.json?id=missing', headers=headers).status_code == 404


def mock_dns(monkeypatch, *ips):
    monkeypatch.setattr(external_http.socket, 'getaddrinfo', lambda *_args, **_kwargs: [
        (None, None, None, None, (ip, 443)) for ip in ips
    ])


def make_hook(api, url='https://hook.example/receive'):
    return api.post(SETTINGS + '/webhooks', json={
        'name': 'Приёмник', 'url': url, 'enabled': True,
        'events': ['task.created', 'review.negative_received'],
    })


@pytest.mark.parametrize('ip', ['127.0.0.1', '10.0.0.2', '169.254.169.254', '::1', '::ffff:127.0.0.1', '168.63.129.16', '192.88.99.2'])
def test_webhook_rejects_private_dns_and_mixed_records(stand, monkeypatch, ip):
    api, *_ = stand
    mock_dns(monkeypatch, '1.1.1.1', ip)
    assert make_hook(api).status_code == 422
    assert make_hook(api, 'http://hook.example/receive').status_code == 422


def test_webhook_tries_other_valid_dns_addresses(stand, monkeypatch):
    api, engine, *_ = stand
    mock_dns(monkeypatch, '1.1.1.1', '8.8.8.8')
    hook = make_hook(api).json()
    base = SETTINGS + '/webhooks/' + hook['id']
    assert api.post(base + '/test').status_code == 202
    seen = []

    def receiver(req):
        seen.append(req.url.host)
        assert req.extensions['sni_hostname'] == 'hook.example'
        if req.url.host == '1.1.1.1':
            raise httpx.ConnectError('Unreachable')
        return httpx.Response(204)

    external_webhooks.tick(engine, transport=httpx.MockTransport(receiver))
    assert seen == ['1.1.1.1', '8.8.8.8']
    assert api.get(base + '/deliveries').json()[0]['status'] == 'delivered'


def test_webhook_transaction_signature_delivery_history_and_retry(stand, monkeypatch):
    api, engine, head, manager, other = stand
    mock_dns(monkeypatch, '1.1.1.1')
    created = make_hook(api)
    assert created.status_code == 201
    value = created.json()
    base = SETTINGS + '/webhooks/' + value['id']
    assert 'secret' not in api.get(SETTINGS + '/webhooks').json()[0]
    assert api.get(base + '/deliveries').json() == []
    user = {'id': HEAD, 'tenant_id': TENANT}
    with Session(engine) as db:
        log(db, user, 'task.created', {'id': 'rolled-back', 'title': 'secret task'})
        db.flush()
        db.rollback()
        log(db, user, 'task.created', {'id': 'task-id', 'title': 'secret task'})
        db.add(OutboxEvent(tenant_id=TENANT, event_type='review.negative_received',
                           payload={'review_id': 'review-id', 'text': 'customer data', 'name': 'Customer'}))
        db.commit()
    assert len(api.get(base + '/deliveries').json()) == 2
    test = api.post(base + '/test')
    assert test.status_code == 202
    test_id = test.json()['id']
    status = 503
    seen = []

    def receiver(request):
        assert request.url.host == '1.1.1.1'
        assert request.headers['Host'] == 'hook.example'
        assert request.extensions['sni_hostname'] == 'hook.example'
        signature = hmac.new(value['secret'].encode(), request.content, hashlib.sha256).hexdigest()
        assert request.headers['X-SlimTeam-Signature'] == 'sha256=' + signature
        assert request.headers['X-SlimTeam-Delivery']
        assert b'customer data' not in request.content and b'secret task' not in request.content
        seen.append(request.headers['X-SlimTeam-Event'])
        return httpx.Response(status, content=b'secret remote response')

    transport = httpx.MockTransport(receiver)
    at = now()
    assert external_webhooks.tick(engine, at, transport=transport)['processed'] == 3
    assert sorted(seen) == ['review.negative_received', 'task.created', 'webhook.test']
    item = next(row for row in api.get(base + '/deliveries').json() if row['id'] == test_id)
    assert item['status'] == 'retry' and item['code'] == 503 and item['history'][0]['code'] == 503
    assert 'secret remote response' not in str(item)
    assert external_webhooks.tick(engine, at + timedelta(seconds=30), transport=transport)['processed'] == 0
    assert api.post(base + '/deliveries/' + test_id + '/retry').status_code == 202
    status = 204
    assert external_webhooks.tick(engine, at + timedelta(seconds=30), transport=transport)['processed'] == 1
    api.cookies.set('slim_session', manager)
    assert api.get(SETTINGS + '/webhooks').status_code == 403
    assert api.patch(base, json={'enabled': False}).status_code == 403
    api.cookies.set('slim_session', other)
    assert api.get(base + '/deliveries').status_code == 404
    assert api.post(base + '/test').status_code == 404
    api.cookies.set('slim_session', head)
    assert api.patch(base, json={'enabled': False}).json()['enabled'] is False
    assert api.post(base + '/test').status_code == 409


def test_webhook_dns_recheck_backoff_disables_and_expires_log(stand, monkeypatch):
    api, engine, *_ = stand
    mock_dns(monkeypatch, '1.1.1.1')
    value = make_hook(api).json()
    base = SETTINGS + '/webhooks/' + value['id']
    delivery_ids = {api.post(base + '/test').json()['id'] for _ in range(20)}
    mock_dns(monkeypatch, '127.0.0.1')
    transport = httpx.MockTransport(lambda _: pytest.fail('A private IP must not be used by the transport'))
    at = now()
    for attempt in range(6):
        assert external_webhooks.tick(engine, at, transport=transport)['processed'] == 10
        assert external_webhooks.tick(engine, at, transport=transport)['processed'] == 10
        with Session(engine) as db:
            rows = db.scalars(select(WebhookDelivery)).all()
            hook = db.get(Webhook, value['id'])
            assert {row.id for row in rows} == delivery_ids
            assert all(row.attempts == attempt + 1 and row.error == 'unsafe_address' for row in rows)
            if attempt < 5:
                wait = (60, 300, 1800, 7200, 21600)[attempt]
                assert hook.enabled and hook.failures == 0
                assert all(row.status == 'retry' and external_tokens.utc(row.next_at) == at + timedelta(seconds=wait)
                           for row in rows)
                at += timedelta(seconds=wait)
            else:
                assert all(row.status == 'failed' for row in rows)
    with Session(engine) as db:
        assert db.get(Webhook, value['id']).enabled is False
        assert db.scalar(select(Notification).where(Notification.kind == 'webhook.disabled')).role == 'head'
        assert len(db.scalars(select(WebhookAttempt)).all()) == 120
    assert any(row['kind'] == 'webhook.disabled' for row in api.get('/notifications/inbox').json()['items'])
    assert api.patch(base, json={'enabled': True}).json()['failures'] == 0
    assert external_webhooks.tick(engine, at + timedelta(hours=6), transport=transport)['processed'] == 0
    retry = api.post(base + '/deliveries/' + next(iter(delivery_ids)) + '/retry').json()
    assert retry['status'] == 'pending' and retry['attempts'] == 0
    external_webhooks.tick(engine, at + timedelta(days=31), transport=transport)
    with Session(engine) as db:
        assert not db.scalars(select(WebhookAttempt)).all()
        assert not db.scalars(select(WebhookDelivery)).all()


def test_webhook_budget_and_api_actions_during_network_request(stand, monkeypatch):
    api, engine, *_ = stand
    mock_dns(monkeypatch, '1.1.1.1')
    base = SETTINGS + '/webhooks/' + make_hook(api).json()['id']
    delivery = api.post(base + '/test').json()['id']
    transport = httpx.MockTransport(lambda _: httpx.Response(503))
    at = now()
    assert external_webhooks.tick(engine, at, transport=transport)['processed'] == 1
    retry_path = base + '/deliveries/' + delivery + '/retry'
    assert api.post(retry_path).status_code == 202
    for _ in range(4):
        assert api.post(base + '/test').status_code == 202
    elapsed = 0
    seen = []
    monkeypatch.setattr(external_webhooks, 'monotonic', lambda: elapsed)

    def receiver(request):
        nonlocal elapsed
        if request.headers['X-SlimTeam-Delivery'] == delivery:
            assert api.patch(base, json={'enabled': False}).status_code == 200
            assert api.patch(base, json={'enabled': True}).status_code == 200
            assert api.post(base + '/test').status_code == 202
            response = api.post(retry_path)
            assert response.status_code == 409 and 'отправляется' in response.json()['detail']
        elapsed += 10
        seen.append(request.headers['X-SlimTeam-Delivery'])
        return httpx.Response(204)

    assert external_webhooks.tick(engine, at + timedelta(seconds=10), transport=httpx.MockTransport(receiver)) == {'processed': 3}
    assert delivery in seen


def configure_vapid(monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setenv('WEB_PUSH_VAPID_PRIVATE', external_push.encode(key.private_numbers().private_value.to_bytes(32, 'big')))
    monkeypatch.setenv('WEB_PUSH_VAPID_PUBLIC', external_push.public_key(key))
    monkeypatch.setenv('WEB_PUSH_SUBJECT', 'mailto:ops@example.test')
    return key


def push_body(key, endpoint='https://fcm.googleapis.com/device'):
    return {'endpoint': endpoint, 'p256dh': external_push.public_key(key),
            'auth': external_push.encode(b'sixteen byte key')}


def test_push_ownership_category_quiet_frequency_and_410(stand, monkeypatch):
    api, engine, head, manager, _ = stand
    assert api.get(SETTINGS + '/push').json()['available'] is False
    assert api.post(SETTINGS + '/push/devices', json={'endpoint': 'https://push.example/device',
                                                     'p256dh': 'key', 'auth': 'auth'}).status_code == 503
    key = configure_vapid(monkeypatch)
    mock_dns(monkeypatch, '1.1.1.1')
    assert api.get(SETTINGS + '/push').json()['public_key'] == external_push.public_key(key)
    start = datetime.now(timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(external_push, 'now', lambda: start)
    body = push_body(key)
    created = api.post(SETTINGS + '/push/devices', json=body)
    assert created.status_code == 201, created.json()
    device = created.json()
    assert 'endpoint' not in device and 'auth' not in device
    api.cookies.set('slim_session', manager)
    assert api.get(SETTINGS + '/push').json()['devices'] == []
    assert api.delete(SETTINGS + '/push/devices/' + device['id']).status_code == 404
    api.cookies.set('slim_session', head)
    with Session(engine) as db:
        preferences = NotificationPreference(tenant_id=TENANT, subject=HEAD, enabled=True, kinds=['system.health'],
                                             timezone='UTC', quiet_start=9*60, quiet_end=10*60)
        db.add(preferences)
        db.commit()
    at = start + timedelta(seconds=5)
    received = []
    code = 201

    def receiver(request):
        assert request.method == 'POST' and request.content == b''
        assert request.headers['TTL'] == '300'
        assert 'content-encoding' not in request.headers
        header = request.headers['Authorization']
        signed, public = header.removeprefix('vapid t=').split(', k=')
        claims = jwt.decode(signed, key.public_key(), algorithms=['ES256'], audience='https://fcm.googleapis.com',
                            options={'verify_exp': False})
        assert public == external_push.public_key(key)
        assert claims['sub'] == 'mailto:ops@example.test'
        assert claims['exp'] == int((at + timedelta(hours=12)).timestamp())
        received.append(True)
        return httpx.Response(code)

    def signal(kind, when):
        with Session(engine) as db:
            db.add(Notification(tenant_id=TENANT, kind=kind, role='head', title='Уведомление',
                                object_ref=uuid4().hex, last_event_at=when, created_at=when))
            db.commit()

    transport = httpx.MockTransport(receiver)
    signal('webhook.disabled', start + timedelta(seconds=1))
    assert external_push.tick(engine, at, transport=transport)['processed'] == 0
    assert api.put(SETTINGS + '/push/quiet', json={'enabled': False}).json()['quiet_enabled'] is False
    assert external_push.tick(engine, at, transport=transport)['processed'] == 1
    signal('system.health', at - timedelta(seconds=1))  # This older event committed after the first delivery.
    assert external_push.tick(engine, at + timedelta(seconds=59), transport=transport)['processed'] == 0
    code = 410
    at += timedelta(minutes=1)
    assert external_push.tick(engine, at, transport=transport)['processed'] == 1
    assert len(received) == 2 and api.get(SETTINGS + '/push').json()['devices'] == []
    with Session(engine) as db:
        assert db.get(PushDevice, device['id']) is None
        assert db.scalar(select(Audit).where(Audit.action == 'push.device_expired'))


def add_notice(db, at, *, subject=None, kind='webhook.disabled', ref=None):
    row = Notification(id=uuid4().hex, tenant_id=TENANT, role='head', subject=subject, kind=kind,
                       object_ref=ref or uuid4().hex, title='EXT1', last_event_at=at, created_at=at)
    db.add(row)
    return row.id


def register_device(api, key, endpoint='https://fcm.googleapis.com/device'):
    response = api.post(SETTINGS + '/push/devices', json=push_body(key, endpoint))
    assert response.status_code == 201, response.json()
    return response.json()['id']


def test_push_host_allowlist_limit_and_deactivated_owners(stand, monkeypatch):
    api, engine, *_ = stand
    key = configure_vapid(monkeypatch)
    mock_dns(monkeypatch, '1.1.1.1')
    for endpoint in ('http://fcm.googleapis.com/device', 'https://example.test/device',
                     'https://fcm.googleapis.com.attacker.test/device', 'https://push.apple.com/device',
                     'https://notpush.services.mozilla.com/device', 'https://fcm.googleapis.com:444/device'):
        response = api.post(SETTINGS + '/push/devices', json=push_body(key, endpoint))
        assert response.status_code == 422 and 'HTTPS' in response.json()['detail']
    hosts = ('fcm.googleapis.com', 'updates.push.services.mozilla.com', 'db5.notify.windows.com',
             'web.push.apple.com', 'a.push.apple.com')
    ids = [register_device(api, key, f'https://{hosts[i % len(hosts)]}/{i}') for i in range(10)]
    with Session(engine) as db:
        for index, identity in enumerate(ids):
            if index == 9:
                continue
            db.get(PushDevice, identity).last_delivered_at = now() - timedelta(days=30 if index == 3 else index)
        db.commit()
    latest = register_device(api, key, 'https://fcm.googleapis.com/latest')
    assert {row['id'] for row in api.get(SETTINGS + '/push').json()['devices']} == (set(ids) - {ids[3]}) | {latest}
    with Session(engine) as db:
        add_notice(db, now())
        db.get(LocalAccount, HEAD[6:]).active = False
        db.commit()
    assert external_push.tick(engine, transport=httpx.MockTransport(lambda _: pytest.fail('Inactive owner')))['processed'] == 0
    with Session(engine) as db:
        assert db.scalars(select(PushDevice)).all() == []


def test_push_device_inbox_matches_session_and_transfers_on_resubscribe(stand, monkeypatch):
    api, engine, head, manager, _ = stand
    key = configure_vapid(monkeypatch)
    mock_dns(monkeypatch, '1.1.1.1')
    at = now().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)
    monkeypatch.setattr(external_push, 'now', lambda: at)
    monkeypatch.setattr(notifications, 'now', lambda: at)
    monkeypatch.setattr(notification_inbox, 'now', lambda: at)
    previous = register_device(api, key)
    with Session(engine) as db:
        db.add(Task(id='manager-task', tenant_id=TENANT, title='Уведомление менеджера', role='marketplace_manager'))
        head_notice = add_notice(db, at + timedelta(seconds=1), subject=HEAD)
        manager_notice = add_notice(db, at + timedelta(seconds=1), subject=MANAGER, kind='task.mention', ref='manager-task')
        db.add(PushReceipt(device_id=previous, notification_id=head_notice, event_count=1))
        db.commit()
    at += timedelta(seconds=2)
    inbox_url = '/notifications/inbox'
    assert [row['id'] for row in api.get(inbox_url, params={'push': True, 'device_id': previous}).json()['items']] == [head_notice]
    api.cookies.set('slim_session', manager)
    assert [row['id'] for row in api.get(inbox_url).json()['items']] == [manager_notice]
    assert api.get(inbox_url, params={'push': True, 'device_id': previous}).json()['items'] == []
    assert api.get(inbox_url, params={'push': True}).json()['items'] == []
    current = register_device(api, key)
    assert current != previous
    at += timedelta(seconds=2)
    with Session(engine) as db:
        assert db.get(PushDevice, previous) is None
        assert db.get(PushReceipt, (previous, head_notice)) is None
        row = db.get(Notification, manager_notice)
        row.last_event_at = at - timedelta(seconds=1)
        row.event_count += 1
        db.commit()
    assert [row['id'] for row in api.get(inbox_url, params={'push': True, 'device_id': current}).json()['items']] == [manager_notice]
    api.cookies.set('slim_session', head)
    assert api.get(inbox_url, params={'push': True, 'device_id': current}).json()['items'] == []
    assert api.get(SETTINGS + '/push').json()['devices'] == []


def test_push_mandatory_kinds_switch_and_quiet_hours(stand, monkeypatch):
    api, engine, *_ = stand
    key = configure_vapid(monkeypatch)
    mock_dns(monkeypatch, '1.1.1.1')
    at = now().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)
    monkeypatch.setattr(external_push, 'now', lambda: at)
    monkeypatch.setattr(notifications, 'now', lambda: at)
    monkeypatch.setattr(notification_inbox, 'now', lambda: at)
    device = register_device(api, key)
    with Session(engine) as db:
        db.add(Employee(id='ext1-person', tenant_id=TENANT, name='Руководитель', subject=HEAD, roles=['head']))
        db.add(Task(id='ext1-task', tenant_id=TENANT, title='Задача', role='head', assignee_id='ext1-person'))
        db.add(Approval(id='ext1-approval', tenant_id=TENANT, title='На согласование', requester=HEAD,
                        requester_roles=['head'], template_id='test', route=['head']))
        pref = NotificationPreference(tenant_id=TENANT, subject=HEAD, enabled=False, kinds=[],
                                      timezone='UTC', quiet_start=11 * 60, quiet_end=13 * 60)
        db.add(pref)
        for kind in ('task.assigned', 'task.mention', 'task.escalation', 'task.overdue'):
            add_notice(db, at + timedelta(seconds=1), subject=HEAD, kind=kind, ref='ext1-task')
        add_notice(db, at + timedelta(seconds=1), kind='approval.waiting', ref='ext1-approval:0')
        add_notice(db, at + timedelta(seconds=1))  # inbox kind unknown to category settings
        db.commit()
        preference_id = pref.id
    at += timedelta(seconds=2)
    seen = []
    transport = httpx.MockTransport(lambda req: seen.append(req) or httpx.Response(201))
    url = f'/notifications/inbox?push=true&device_id={device}'
    assert external_push.tick(engine, at, transport=transport)['processed'] == 0
    assert api.get(url).json()['items'] == []
    with Session(engine) as db:
        db.get(NotificationPreference, preference_id).enabled = True
        db.commit()
    assert external_push.tick(engine, at, transport=transport)['processed'] == 0
    assert api.get(url).json()['items'] == []
    assert api.put(SETTINGS + '/push/quiet', json={'enabled': False}).status_code == 200
    assert external_push.tick(engine, at, transport=transport)['processed'] == 1
    assert len(seen) == 1
    assert {row['kind'] for row in api.get(url).json()['items']} == {
        'task.assigned', 'task.mention', 'task.escalation', 'approval.waiting', 'webhook.disabled'}


def test_push_visible_unread_cursor_drains_30_devices_in_two_ticks(stand, monkeypatch):
    api, engine, head, _, _ = stand
    key = configure_vapid(monkeypatch)
    mock_dns(monkeypatch, '1.1.1.1')
    start = now().replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(external_push, 'now', lambda: start)
    with Session(engine) as db:
        cookies = [head, *(session(db, f'local:ext1-reader-{i}', ['head']) for i in range(2))]
        db.commit()
    for group, cookie in enumerate(cookies):
        api.cookies.set('slim_session', cookie)
        for device in range(10):
            register_device(api, key, f'https://fcm.googleapis.com/{group}/{device}')
    at = start + timedelta(seconds=2)
    with Session(engine) as db:
        read = add_notice(db, at, subject=HEAD)
        db.add(NotificationRead(tenant_id=TENANT, subject=HEAD, notification_id=read, seen_event_count=1, read_at=at))
        db.add(Notification(tenant_id=TENANT, role='admin', kind='webhook.disabled', title='За пределами роли',
                            object_ref='outside', last_event_at=at))
        db.commit()
    sent = []
    transport = httpx.MockTransport(lambda request: sent.append(request.url.path) or httpx.Response(201))
    with monkeypatch.context() as patch:
        patch.setattr(external_push, 'claim', lambda *_: pytest.fail('Invisible and read notices must not select devices'))
        assert external_push.tick(engine, at, transport=transport)['processed'] == 0
    with Session(engine) as db:
        add_notice(db, at)
        db.commit()
    assert external_push.tick(engine, at, transport=transport)['processed'] == 25
    assert external_push.tick(engine, at + timedelta(minutes=1), transport=transport)['processed'] == 5
    monkeypatch.setattr(external_push, 'claim', lambda *_: pytest.fail('A third tick selected a device'))
    assert external_push.tick(engine, at + timedelta(minutes=2), transport=transport)['processed'] == 0
    assert len(sent) == len(set(sent)) == 30


def test_push_backoff_expiry_and_budget(stand, monkeypatch):
    api, engine, *_ = stand
    key = configure_vapid(monkeypatch)
    mock_dns(monkeypatch, '1.1.1.1')
    start = now().replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(external_push, 'now', lambda: start)
    for i in range(5):
        register_device(api, key, f'https://fcm.googleapis.com/{i}')
    assert api.put(SETTINGS + '/push/quiet', json={'enabled': False}).status_code == 200
    first = start + timedelta(seconds=5)
    with Session(engine) as db:
        add_notice(db, first)
        db.commit()
    elapsed = 0
    timeouts = []
    monkeypatch.setattr(external_push, 'monotonic', lambda: elapsed)
    original = external_http.post

    async def bounded(endpoint, headers, body, transport, timeout):
        timeouts.append(timeout)
        return await original(endpoint, headers, body, transport, timeout)

    def receiver(_):
        nonlocal elapsed
        elapsed += 5
        return httpx.Response(503)

    monkeypatch.setattr(external_push, 'post', bounded)
    transport = httpx.MockTransport(receiver)
    assert external_push.tick(engine, first, transport=transport)['processed'] == 4
    assert timeouts == [5, 5, 5, 5]
    with Session(engine) as db:
        failed = db.scalars(select(PushDevice).where(PushDevice.failures == 1)).all()
        assert len(failed) == 4
        for device in db.scalars(select(PushDevice).where(PushDevice.failures == 0)):
            db.delete(device)
        db.commit()
    next_at = first + timedelta(minutes=1)
    for wait in (300, 1800, 21600, 21600):
        assert external_push.tick(engine, next_at - timedelta(seconds=1), transport=transport)['processed'] == 0
        assert external_push.tick(engine, next_at, transport=transport)['processed'] == 4
        next_at += timedelta(seconds=wait)
    assert external_push.tick(engine, first + timedelta(days=3), transport=transport)['processed'] == 4
    with Session(engine) as db:
        assert db.scalars(select(PushDevice)).all() == []


@pytest.mark.parametrize('entry', ['telegram_poll', 'finance_sources_main', 'platform_snapshots'])
def test_webhook_listener_registered_in_standalone_worker(entry):
    subprocess.run([sys.executable, '-c', f'''
import apps.worker.{entry}
import sys
from sqlalchemy import event
from sqlalchemy.orm import Session
handler = sys.modules['apps.api.services.external_webhooks'].capture
assert event.contains(Session, 'before_flush', handler)
'''], check=True, timeout=30)


def test_ext1_migration_upgrade_downgrade_and_model_check(tmp_path, monkeypatch):
    url = f'sqlite:///{tmp_path / "migration.db"}'
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config('alembic.ini')
    engine = create_engine(url)
    migrate(engine)
    names = {ReadToken.__tablename__, Webhook.__tablename__, WebhookDelivery.__tablename__,
             WebhookAttempt.__tablename__, 'external_push_devices', 'external_push_preferences', 'external_push_receipts'}
    assert names <= set(inspect(engine).get_table_names())
    command.check(config)
    command.downgrade(config, 'aig1a1b2c3d4')
    assert not names & set(inspect(engine).get_table_names())
    command.upgrade(config, 'head')
    assert names <= set(inspect(engine).get_table_names())
    engine.dispose()


def test_saved_table_report_and_sale_projection(stand):
    api, engine, *_ = stand
    day = now().date()
    permissions = ('tables', 'reports', 'sales')
    issued = issue(api, permissions)
    headers = {'Authorization': 'Bearer ' + issued['token']}
    query = {'metrics': ['units'], 'dimensions': ['day'],
             'period': {'since': day.isoformat(), 'until': day.isoformat()}}
    with Session(engine) as db:
        db.add(AITable(id='table', tenant_id=TENANT, owner=HEAD, name='Рабочая таблица'))
        db.flush()
        db.add_all([
            AITableColumn(tenant_id=TENANT, table_id='table', key='price', type='money', title='Цена'),
            AITableRow(tenant_id=TENANT, table_id='table', cells={'price': '1234'}, created_by=HEAD, updated_by=HEAD),
            SavedReport(id='report', tenant_id=TENANT, owner=HEAD, name='Продажи по дням', query=query),
            SavedReport(id='unshared', tenant_id=TENANT, owner='local:someone-else', name='Другой владелец', query=query),
            FactSKUDay(tenant_id=TENANT, day=day, provider='wb', account_id='account', offer='sku-source',
                       sku_id='sku', grain='offer', units=3, revenue_operational=128, complete_mask=BITS['units']),
            FactSKUDay(tenant_id=TENANT, day=day, provider='wb', account_id='account', grain='provider',
                       units=0, complete_mask=BITS['units']),
        ])
        db.commit()
    assert api.get(EXPORT + '/table.json?id=table', headers=headers).json()['rows'] == [['12.34']]
    assert api.get(EXPORT + '/report.csv?id=report', headers=headers).status_code == 200
    assert api.get(EXPORT + '/report.json?id=unshared', headers=headers).status_code == 403
    response = api.get(EXPORT + '/sales.json', params={'period': f'{day}:{day}', 'provider': 'wb'}, headers=headers)
    assert response.status_code == 200
    result = response.json()
    assert len(result['rows']) == 1
    row = dict(zip(result['columns'], result['rows'][0]))
    assert row['sku_id'] == 'sku' and float(row['units']) == 3
    assert row['revenue_operational'] is None and 'права' in row['revenue_operational_reason']
    assert api.get('/v3/reports/schedule-options', headers=headers).status_code == 403


def test_outbox_captures_system_weekly_task_and_stream_events(stand, monkeypatch):
    api, engine, *_ = stand
    mock_dns(monkeypatch, '1.1.1.1')
    response = api.post(SETTINGS + '/webhooks', json={
        'name': 'Приёмник', 'url': 'https://hook.example/receive', 'enabled': True,
        'events': ['system.failed', 'system.recovered', 'report.weekly_sent',
                   'task.updated', 'task.closed', 'marketplace.sync_failed'],
    })
    assert response.status_code == 201
    user = {'id': HEAD, 'tenant_id': TENANT}
    at = now()
    with Session(engine) as db:
        log(db, user, 'system.health_updated', {'changes': [
            {'check': 'disk', 'from': 'ok', 'to': 'critical', 'detail': 'keep private'},
            {'check': 'queue', 'notice': 'recovered'},
        ]})
        log(db, user, 'task.status_changed', {'id': 't', 'from': 'open', 'to': 'done'})
        log(db, user, 'task.fields_changed', {'id': 'second', 'before': {'title': 'keep private'}})
        db.add(Audit(tenant_id=TENANT, actor='system:report', action='telegram.weekly_report_sent',
                     detail={'week': '2026-12-01', 'chat_id': 'keep private'}))
        job = MarketplaceJob(tenant_id=TENANT, id='job', stream_id='stock-stream', account_id='account',
                             kind='stocks', since=at.date(), until=at.date(), next_attempt_at=at, status='running')
        db.add(job)
        db.commit()
        job.status = 'failed'
        job.error = 'keep private'
        db.commit()
        rows = {row.event: row.payload for row in db.scalars(select(WebhookDelivery))}
    assert rows == {
        'system.failed': {'check': 'disk'}, 'system.recovered': {'check': 'queue'},
        'report.weekly_sent': {'week': '2026-12-01'}, 'task.updated': {'id': 'second'},
        'task.closed': {'id': 't', 'from': 'open', 'to': 'done'},
        'marketplace.sync_failed': {'job_id': 'job', 'stream_id': 'stock-stream', 'kind': 'stocks'},
    }


def test_webhook_unexpected_send_failure_is_recorded_as_an_attempt(monkeypatch):
    from apps.api.services import external_webhooks
    def broken(*args, **kwargs):
        raise ValueError('unexpected')
    monkeypatch.setattr(external_webhooks.anyio, 'run', broken)
    assert external_webhooks.send('https://example.org/hook', 'secret', 'd1', 'task.created', {}, None, 1) == (None, 'internal_error')
