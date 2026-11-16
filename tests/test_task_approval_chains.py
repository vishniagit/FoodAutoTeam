"""T1: ordered rounds, ACL, CAS, idempotency, audit and personal notices."""
from uuid import uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit, Notification, Task, TaskApproval
from apps.api.security import actor
from apps.api.workspace_models import Employee
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def steps(*roles):
    return [{'order': i+1, 'approver_role': role, 'label': 'Проверка '+str(i+1)} for i, role in enumerate(roles)]


def start(client, chain=None, **kwargs):
    return client.post('/v3/tasks/task/approval', json={
        'expected_version': client.get('/v3/tasks/task').json()['version'],
        'request_key': str(uuid4()), 'steps': chain or steps('marketplace_manager', 'head', 'marketplace_manager'), **kwargs})


def decide(client, step, decision='approved', **kwargs):
    return client.post(f"/v3/tasks/task/approval/{step['id']}/decision", json={
        'expected_version': step['version'], 'request_key': str(uuid4()), 'decision': decision, **kwargs})


def test_three_steps_and_personal_inbox(client, populated, engine):
    created = start(client)
    assert created.status_code == 200, created.text
    task = created.json()
    assert task['approval_state'] == 'in_review' and task['status'] == 'waiting'
    assert [s['status'] for s in task['approvals']] == ['pending', 'waiting', 'waiting']
    assert not task['can_complete'] and not task['allowed_transitions']
    assert client.patch('/v3/tasks/task', json={'version': task['version'], 'status': 'done'}).status_code == 409
    assert client.post('/v3/interaction/tasks/task', json={'version': task['version'], 'complete': True}).status_code == 409
    for index, role in enumerate(['marketplace_manager', 'head', 'marketplace_manager']):
        client.app.dependency_overrides[actor] = lambda role=role: user(role)
        assert client.get('/v3/tasks?view=approvals_mine').json()['total'] == 1
        if index == 0:
            inbox = client.get('/notifications/inbox?state=unread').json()
            assert any(n['kind'] == 'task.approval_waiting' for n in inbox['items'])
        response = decide(client, task['approvals'][index])
        assert response.status_code == 200, response.text
        task = response.json()
    assert task['approval_state'] == 'approved' and task['status'] == 'in_progress'
    reread = client.get('/v3/tasks/task').json()
    assert all(step['decided_at'].endswith('Z') for step in reread['approvals'])
    assert task['can_complete']  # Existing legacy waiting gate cannot block the approved executor.
    assert client.get('/v3/tasks?view=approvals_mine').json()['total'] == 0
    with Session(engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'task.approval_decided')))) == 3
        notice = db.scalar(select(Notification).where(Notification.kind == 'task.approval_result'))
        assert notice.subject == 'person' and notice.event_count == 3
        assert all(n.resolved_at for n in db.scalars(select(Notification).where(Notification.kind == 'task.approval_waiting')))


def test_rejection_reason_and_new_round_preserves_history(client, populated):
    task = start(client).json()
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert decide(client, task['approvals'][0], 'rejected').status_code == 422
    returned = decide(client, task['approvals'][0], 'rejected', comment='Исправьте текст').json()
    assert returned['approval_state'] == 'rejected' and returned['status'] == 'in_progress'
    assert [s['status'] for s in returned['approvals']] == ['rejected', 'skipped', 'skipped']
    assert returned['approvals'][0]['comment'] == 'Исправьте текст'
    new = start(client, steps('head')).json()
    assert len(new['approvals']) == 4 and new['approvals'][-1]['round_no'] == 2
    assert new['approvals'][0]['comment'] == 'Исправьте текст'


def test_cas_and_idempotency(client, populated):
    body = {'expected_version': 1, 'request_key': str(uuid4()), 'steps': steps('head')}
    first = client.post('/v3/tasks/task/approval', json=body)
    assert first.status_code == 200, first.text
    assert client.post('/v3/tasks/task/approval', json=body).json()['version'] == first.json()['version']
    assert client.post('/v3/tasks/task/approval', json={**body, 'steps': steps('admin')}).status_code == 409
    step = first.json()['approvals'][0]
    decision = {'expected_version': step['version'], 'request_key': str(uuid4()), 'decision': 'approved'}
    path = f"/v3/tasks/task/approval/{step['id']}/decision"
    agreed = client.post(path, json=decision)
    assert agreed.status_code == 200, agreed.text
    assert client.post(path, json=decision).json()['version'] == agreed.json()['version']
    assert client.post(path, json={**decision, 'request_key': str(uuid4())}).status_code == 409
    assert client.post(path, json={**decision, 'comment': 'Другой запрос'}).status_code == 409


def test_only_current_person_role_and_task_visibility(client, populated, engine):
    with Session(engine) as db:
        db.add(Employee(id='second', tenant_id='pa1', subject='second-user', name='Второй', roles=['marketplace_manager']))
        db.commit()
    task = start(client, [{'order': 1, 'approver_user_id': 'second-user', 'label': 'Лично'}, *[
        {**s, 'order': 2} for s in steps('head')]]).json()
    assert decide(client, task['approvals'][0]).status_code == 403
    assert decide(client, task['approvals'][1]).status_code == 409
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get('/v3/tasks/task').status_code == 404
    assert client.get('/v3/tasks?view=approvals_mine').json()['items'] == []
    assert decide(client, task['approvals'][0]).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert decide(client, task['approvals'][0]).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='second-user')
    assert client.get('/v3/tasks?view=approvals_mine').json()['total'] == 1
    assert decide(client, task['approvals'][0]).status_code == 200


def test_admin_skip_requires_reason_and_audit(client, populated, engine):
    task = start(client, steps('marketplace_manager')).json()
    assert decide(client, task['approvals'][0], 'skipped', comment='Замещение').status_code == 403
    client.app.dependency_overrides[actor] = lambda: user('admin')
    assert decide(client, task['approvals'][0], 'skipped').status_code == 422
    response = decide(client, task['approvals'][0], 'skipped', comment='Согласующий в отпуске')
    assert response.status_code == 200, response.text
    assert response.json()['approval_state'] == 'approved'
    with Session(engine) as db:
        audit = db.scalar(select(Audit).where(Audit.action == 'task.approval_decided'))
        assert audit.detail['decision'] == 'skipped' and audit.detail['comment'] == 'Согласующий в отпуске'


def test_templates_admin_cas_tenant_and_snapshot(client, populated, engine):
    body = {'name': 'Карточка', 'steps': steps('marketplace_manager', 'head')}
    assert client.post('/v3/tasks/approval-templates', json=body).status_code == 403
    client.app.dependency_overrides[actor] = lambda: user('admin')
    assert client.get('/v3/tasks/approval-templates').json() == []
    template = client.post('/v3/tasks/approval-templates', json=body).json()
    task = client.post('/v3/tasks/task/approval', json={'expected_version': 1, 'request_key': str(uuid4()), 'template_id': template['id']}).json()
    path = '/v3/tasks/approval-templates'
    patch = {**body, 'id': template['id'], 'expected_version': 1, 'steps': steps('admin'), 'active': False}
    assert client.patch(path, json=patch).status_code == 200
    assert client.patch(path, json=patch).status_code == 409
    assert len(client.get('/v3/tasks/task').json()['approvals']) == 2
    client.app.dependency_overrides[actor] = lambda: user('admin', tenant='other')
    assert client.get(path).json() == []
    assert client.patch(path, json=patch).status_code == 404


@pytest.mark.parametrize('chain', [steps('unknown'), steps('viewer'), steps('designer'),
    [{'order': 1, 'approver_user_id': 'missing', 'label': 'Нет'}],
    [{'order': 2, 'approver_role': 'head', 'label': 'Порядок'}], [], steps(*(['head']*7))])
def test_invalid_approvers_or_order(client, populated, chain):
    assert start(client, chain, steps=chain).status_code == 422


def test_empty_missing_and_unauthenticated(client):
    assert client.get('/v3/tasks?view=approvals_sent').json()['items'] == []
    assert client.post('/v3/tasks/missing/approval', json={'expected_version': 1, 'request_key': str(uuid4()), 'steps': steps('head')}).status_code == 404
    client.app.dependency_overrides.pop(actor)
    assert client.get('/v3/tasks/approval-templates').status_code == 401
