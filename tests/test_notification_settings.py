from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Approval, Audit, Notification
from apps.api.notification_models import NotificationPreference
from apps.api.domains.notification_settings import quiet_at
from apps.api.security import actor, ROLES
from test_api import client, login

AT = datetime(2030, 1, 15, 20, tzinfo=timezone.utc)


def prepare(client, monkeypatch, values=()):
    monkeypatch.setattr('apps.api.domains.notification_settings.now', lambda: AT)
    with Session(app.state.engine) as db:
        db.execute(delete(Notification))
        for i, extra in enumerate(values):
            if extra.get('kind') == 'approval.result':
                db.add(Approval(tenant_id='demo',id=f'o-{i}',title='Личный результат',requester='demo:buyer',
                                requester_roles=['buyer'],template_id='fixture',route=['head'],
                                mode='sequential',current_step=0,status='approved'))
            db.add(Notification(**{'tenant_id': 'demo', 'id': f'n-{i}', 'kind': 'event', 'object_ref': f'o-{i}',
                                   'role': 'buyer', 'title': f'Событие {i}', 'created_at': AT, **extra}))
        db.commit()


def test_preferences_virtual_creation_cas_subject_and_tenant(client):
    login(client, 'buyer')
    first = client.get('/notification-settings')
    assert first.status_code == 200 and first.headers['cache-control'] == 'no-store'
    assert first.json()['version'] == 0
    changed = {**first.json(), 'enabled': False, 'kinds': []}
    assert client.put('/notification-settings', json={**changed, 'version': 1}).status_code == 409
    assert client.put('/notification-settings', json=changed).json()['version'] == 1
    assert client.put('/notification-settings', json=changed).status_code == 409
    changed['version'] = 1
    assert client.put('/notification-settings', json=changed).json()['version'] == 2
    for identity in [('another-subject', 'demo'), ('demo:buyer', 'other')]:
        app.dependency_overrides[actor] = lambda identity=identity: {'id': identity[0], 'tenant_id': identity[1], 'roles': ['buyer']}
        settings = client.get('/notification-settings').json()
        assert settings['version'] == 0 and settings['enabled'] is True
        assert client.put('/notification-settings', json=settings).status_code == 200
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(NotificationPreference)).all()) == 3
        records = db.scalars(select(Audit).where(Audit.action == 'notification.preferences_updated')).all()
        assert len(records) == 4
        assert all(set(a.detail) == {'version', 'enabled'} for a in records)


@pytest.mark.parametrize('invalid', [
    {'quiet_start': 0}, {'quiet_end': 200}, {'quiet_start': 10, 'quiet_end': 10},
    {'quiet_start': -1, 'quiet_end': 10}, {'quiet_start': 10, 'quiet_end': 1440},
    {'kinds': ['smtp.send']}, {'kinds': ['event', 'event']}, {'timezone': 'Arbitrary/Zone'}, {'version': -1},
])
def test_preferences_invalid_config(client, invalid):
    login(client)
    assert client.put('/notification-settings', json={'version': 0, **invalid}).status_code == 422
    assert client.get('/notification-settings').json()['version'] == 0


@pytest.mark.parametrize('zone,start,end,utc_hour,utc_minute,expected', [
    ('UTC', 22*60, 7*60, 22, 0, True), ('UTC', 22*60, 7*60, 7, 0, False),
    ('UTC', 22*60, 7*60, 6, 59, True), ('UTC', 22*60, 7*60, 21, 59, False),
    ('Europe/Moscow', 22*60, 7*60, 20, 0, True), ('Europe/Moscow', 22*60, 7*60, 4, 0, False),
    ('UTC', 8*60, 12*60, 8, 0, True), ('UTC', 8*60, 12*60, 12, 0, False),
])
def test_quiet_boundaries_and_overnight(zone, start, end, utc_hour, utc_minute, expected):
    config = {'timezone': zone, 'quiet_start': start, 'quiet_end': end}
    assert quiet_at(config, AT.replace(hour=utc_hour, minute=utc_minute)) is expected
    assert quiet_at(config, AT.replace(hour=utc_hour, minute=utc_minute, tzinfo=None)) is expected


def test_digest_preferences_never_hide_critical_old_or_shared_reads(client, monkeypatch):
    login(client, 'buyer')
    prepare(client, monkeypatch, [
        {}, {'kind': 'task.overdue'}, {'kind': 'approval.waiting', 'created_at': AT-timedelta(days=200)},
        {'kind': 'approval.result', 'subject': 'demo:buyer'}, {'kind': 'task.escalation'}, {'kind': 'safety.new'},
        {'read_at': AT}, {'resolved_at': AT}, {'role': 'finance', 'title': 'PRIVATE FINANCE'},
        {'tenant_id': 'other', 'title': 'PRIVATE TENANT'},
    ])
    initial = client.get('/notification-settings/digest?days=7').json()
    assert initial['summary'] == {'unresolved': 7, 'unread': 6, 'highlighted_unread': 6}
    settings = initial['settings']
    assert client.put('/notification-settings', json={**settings, 'enabled': False, 'kinds': []}).status_code == 200
    response = client.get('/notification-settings/digest?days=7'); data = response.json()
    assert response.headers['cache-control'] == 'no-store' and 'PRIVATE' not in response.text
    assert data['summary'] == {'unresolved': 7, 'unread': 6, 'highlighted_unread': 4}
    assert len(data['rows']) == 7 and data['recent_count'] == 7
    assert len(data['by_role']) == 1 and data['by_role'][0]['role'] == 'buyer'
    assert data['limitations']['delivery_affected'] is False
    assert {r['kind'] for r in data['rows'] if r['highlighted']} == {'approval.waiting', 'approval.result', 'task.escalation', 'safety.new'}
    assert client.post('/notifications/n-2/read').status_code == 200
    assert client.get('/notification-settings/digest').json()['summary']['highlighted_unread'] == 3
    assert client.get('/notifications').json()  # Existing source is unchanged.
    current = client.get('/notification-settings').json()
    assert client.put('/notification-settings', json={**current, 'enabled': True, 'kinds': ['event'], 'quiet_start': 22*60, 'quiet_end': 7*60}).status_code == 200
    quiet = client.get('/notification-settings/digest').json()
    assert quiet['quiet_now'] is True and quiet['summary']['highlighted_unread'] == 3


@pytest.mark.parametrize('role', ROLES)
def test_digest_matches_existing_notification_visibility_all_roles(client, monkeypatch, role):
    prepare(client, monkeypatch, [{'role': name} for name in ROLES])
    login(client, role)
    existing = client.get('/notifications').json()
    data = client.get('/notification-settings/digest').json()
    assert {r['id'] for r in data['rows']} == {r['id'] for r in existing}
    assert data['summary']['unresolved'] == len(existing)
    assert client.put('/notification-settings', json=data['settings']).status_code == 200


def test_digest_empty_anonymous_invalid_days_and_truncated_full_counts(client, monkeypatch):
    assert client.get('/notification-settings').status_code == 401
    assert client.get('/notification-settings/digest').status_code == 401
    assert client.put('/notification-settings', json={'version': 0}).status_code == 401
    login(client, 'buyer')
    prepare(client, monkeypatch)
    empty = client.get('/notification-settings/digest').json()
    assert empty['summary'] == {'unresolved': 0, 'unread': 0, 'highlighted_unread': 0}
    assert empty['rows'] == [] and empty['by_kind'] == [] and empty['recent_count'] == 0
    for days in [0, 91, -1, 'bad']:
        assert client.get(f'/notification-settings/digest?days={days}').status_code == 422
    prepare(client, monkeypatch, [{} for _ in range(105)])
    data = client.get('/notification-settings/digest').json()
    assert data['truncated'] and len(data['rows']) == 100 and data['summary']['unread'] == 105
