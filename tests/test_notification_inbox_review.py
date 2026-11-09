"""Independent integration checks for personal notification state and navigation."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import Notification, Task, now
from apps.api.security import actor
from test_api import client


TENANT = 'notification-review'


def identity(subject='reader-a', roles=None):
    app.dependency_overrides[actor] = lambda: {
        'id': subject, 'tenant_id': TENANT, 'roles': roles or ['head'], 'demo': False,
    }


def notice(number='one', count=1, *, task_role='head', notice_role='head', kind='task.discussion'):
    with Session(app.state.engine) as db:
        task = Task(id='review-task-' + number, tenant_id=TENANT, title='Проверить поставку ' + number,
                    role=task_role, source='manual', status='open', due_at=now() + timedelta(days=1))
        row = Notification(id='review-notice-' + number, tenant_id=TENANT, role=notice_role,
                           kind=kind, title='Новое обсуждение ' + number, object_ref=task.id,
                           event_count=count)
        db.add_all([task, row])
        db.commit()
        return row.id


def read(client, identity, count):
    return client.post('/notifications/inbox/read', json={'items': [{'id': identity, 'seen_event_count': count}]})


def test_reading_an_old_card_cannot_acknowledge_a_newer_event(client):
    identity()
    identity_id = notice(count=3)
    old = client.get('/notifications/inbox').json()['items'][0]
    with Session(app.state.engine) as db:
        row = db.get(Notification, identity_id)
        row.event_count = 4
        row.last_event_at = now()
        db.commit()
    response = read(client, identity_id, old['event_count'])
    assert response.status_code == 200, response.text
    assert response.json()['unread_count'] == 1
    current = client.get('/notifications/inbox?state=unread').json()['items']
    assert len(current) == 1 and current[0]['event_count'] == 4 and current[0]['unread']
    assert read(client, identity_id, 4).json()['unread_count'] == 0
    assert read(client, identity_id, 3).json()['unread_count'] == 0


def test_a_shared_ack_does_not_read_the_personal_feed_or_reorder_the_event(client):
    identity()
    identity_id = notice()
    with Session(app.state.engine) as db:
        before = db.get(Notification, identity_id).last_event_at
    response = client.post('/notifications/' + identity_id + '/read')
    assert response.status_code == 200
    assert client.get('/notifications/inbox/summary').json()['unread_count'] == 1
    with Session(app.state.engine) as db:
        row = db.get(Notification, identity_id)
        assert row.last_event_at == before and row.read_by == 'reader-a'
    assert read(client, identity_id, 1).json()['unread_count'] == 0
    identity('reader-b')
    assert client.get('/notifications/inbox/summary').json()['unread_count'] == 1


def test_cursor_cannot_be_replayed_by_a_colleague_or_with_another_filter(client):
    identity()
    for number in range(3):
        notice(str(number))
    page = client.get('/notifications/inbox?state=all&limit=1').json()
    assert page['has_more'] and page['next_cursor']
    cursor = page['next_cursor']
    identity('reader-b')
    assert client.get('/notifications/inbox', params={'state': 'all', 'limit': 1, 'cursor': cursor}).status_code == 422
    identity()
    assert client.get('/notifications/inbox', params={'state': 'unread', 'limit': 1, 'cursor': cursor}).status_code == 422


def test_role_visible_notice_cannot_expose_a_foreign_task_title(client):
    identity('buyer-user', ['buyer'])
    identity_id = notice(task_role='finance', notice_role='buyer')
    assert client.get('/notifications/inbox/summary').json()['unread_count'] == 0
    assert client.get('/notifications/inbox?state=all').json()['items'] == []
    assert read(client, identity_id, 1).status_code in (403, 404)


def test_personal_read_cannot_claim_an_event_that_has_not_happened(client):
    identity()
    identity_id = notice(count=2)
    response = read(client, identity_id, 999)
    assert response.status_code in (409, 422)
    assert client.get('/notifications/inbox/summary').json()['unread_count'] == 1
    with Session(app.state.engine) as db:
        assert db.scalar(select(Notification).where(Notification.id == identity_id)).read_at is None


def test_seen_versions_and_identity_are_validated_by_server(client):
    identity()
    identity_id = notice()
    for version in (True, 1.0, '1', 0, -1):
        response = client.post('/notifications/inbox/read', json={'items': [{'id': identity_id, 'seen_event_count': version}]})
        assert response.status_code == 422, response.text
    response = client.post('/notifications/inbox/read', json={
        'items': [{'id': identity_id, 'seen_event_count': 1}], 'subject': 'reader-b',
    })
    assert response.status_code == 422
