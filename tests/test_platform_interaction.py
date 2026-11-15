"""P24 receipts use synthetic SQLite, no network or real credentials."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit, Task, now
from apps.api.security import actor
from apps.api.task_transition_models import TaskTransitionFact
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def change(client, **patch):
    return client.post('/v3/interaction/tasks/task', json={'version': 1, **patch})


def test_auth_empty_tenant_and_permissions(client, populated):
    assert client.post('/v3/interaction/tasks/missing', json={'version': 1, 'status': 'in_progress'}).status_code == 404
    assert client.post('/v3/interaction/undo/missing').status_code == 404
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert change(client, status='in_progress').status_code in (403, 404)
    client.app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert change(client, status='in_progress').status_code == 404
    client.app.dependency_overrides.pop(actor)
    assert change(client, status='in_progress').status_code == 401
    assert client.post('/v3/interaction/undo/missing').status_code == 401


def test_status_undo_records_fact_audit_and_cannot_replay(client, populated, engine):
    response = change(client, status='in_progress')
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt['undo_id'] and receipt['undo_until'] and receipt['item']['version'] == 2
    assert response.headers['cache-control'] == 'no-store'
    undone = client.post('/v3/interaction/undo/' + receipt['undo_id'])
    assert undone.status_code == 200, undone.text
    assert undone.json()['status'] == 'open' and undone.json()['version'] == 3
    assert client.post('/v3/interaction/undo/' + receipt['undo_id']).status_code == 409
    with Session(engine) as db:
        facts = list(db.scalars(select(TaskTransitionFact).order_by(TaskTransitionFact.new_version)))
        assert [f.to_status for f in facts] == ['in_progress', 'open']
        assert facts[1].source_kind == 'task.interaction_undo'
        assert db.scalar(select(Audit).where(Audit.action == 'interaction.task.undone'))


def test_cas_conflict_does_not_overwrite_later_change(client, populated):
    receipt = change(client, status='in_progress').json()
    assert change(client, status='waiting').status_code == 409
    assert client.patch('/v3/tasks/task', json={'version': 2, 'status': 'waiting'}).status_code == 200
    assert client.post('/v3/interaction/undo/' + receipt['undo_id']).status_code == 409
    assert client.get('/v3/tasks/task').json()['status'] == 'waiting'


def test_receipt_is_actor_scoped_and_expired(client, populated, engine):
    receipt = change(client, status='in_progress').json()
    client.app.dependency_overrides[actor] = lambda: user(identity='colleague')
    assert client.post('/v3/interaction/undo/' + receipt['undo_id']).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user()
    with Session(engine) as db:
        db.get(Audit, receipt['undo_id']).created_at = now() - timedelta(seconds=11)
        db.commit()
    assert client.post('/v3/interaction/undo/' + receipt['undo_id']).status_code == 409


def test_assignment_and_deadline_undo_and_terminal_confirmation(client, populated):
    receipt = change(client, assignee_id=None, due_on='2026-12-10').json()
    assert receipt['item']['assignee_id'] is None
    reverted = client.post('/v3/interaction/undo/' + receipt['undo_id'])
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()['assignee_id'] == 'employee'
    version = reverted.json()['version']
    closed = client.post('/v3/interaction/tasks/task', json={'version': version, 'status': 'cancelled'}).json()
    assert closed['undo_id'] and closed['undo_until']
    assert client.post('/v3/interaction/undo/'+closed['undo_id']).json()['status']=='open'


def test_manager_receipt_does_not_expand_assignment_permissions(client, populated):
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert change(client, assignee_id=None).status_code == 403
    assert change(client, assignee_id='employee').json()['undo_id'] is None


def test_undo_rechecks_current_work_rights(client, populated, engine):
    receipt = change(client, status='in_progress').json()
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='colleague')
    # Same actor is necessary, and current ACL is independently necessary.
    with Session(engine) as db:
        db.get(Audit, receipt['undo_id']).actor = 'colleague'
        db.commit()
    assert client.post('/v3/interaction/undo/' + receipt['undo_id']).status_code == 403
    assert client.get('/v3/tasks/task').json()['status'] == 'in_progress'


def test_manual_order_undo_preserves_checklist_content(client, populated, engine):
    with Session(engine) as db:
        db.get(Task, 'task').checklist = [{'key': 'a', 'label': 'Первый', 'done': False}, {'key': 'b', 'label': 'Второй', 'done': False}]
        db.commit()
    before = client.get('/v3/tasks/task').json()['checklist']
    receipt = change(client, checklist=list(reversed(before))).json()
    assert receipt['undo_id']
    restored = client.post('/v3/interaction/undo/' + receipt['undo_id'])
    assert restored.status_code == 200, restored.text
    assert restored.json()['checklist'] == before


def test_feedback_link_reuses_feed_visibility_and_handles_missing(client, populated, engine):
    from apps.api.workspace_models import Review
    with Session(engine) as db:
        db.add(Review(tenant_id='pa1', source_id='p24-feedback', channel='WB', sku_id='sku', text='Проверка ссылки', rating=5, safety_flag=False))
        db.commit()
    item = client.get('/v3/feedback').json()['items'][0]
    path = '/v3/interaction/feedback/' + item['id']
    assert client.get(path).json() == item
    assert client.get('/v3/interaction/feedback/review:missing').status_code == 404
    client.app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get(path).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get(path).status_code == 403
    client.app.dependency_overrides.pop(actor)
    assert client.get(path).status_code == 401


def test_expense_link_preserves_payroll_and_tenant_scope(client, engine):
    from datetime import date
    from apps.api.opex_models import OpexEntry
    with Session(engine) as db:
        db.add_all([OpexEntry(id='ordinary', tenant_id='pa1', day=date(2026, 11, 1), amount=100, category='Аренда', created_by='person'),
                    OpexEntry(id='private', tenant_id='pa1', day=date(2026, 11, 1), amount=100, category='Зарплата', kind='salary', created_by='person')])
        db.commit()
    path = '/v3/interaction/expenses/ordinary'
    assert client.get(path).status_code == 200
    assert client.get('/v3/interaction/expenses/private').status_code == 404
    assert client.get('/v3/interaction/expenses/missing').status_code == 404
    client.app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get(path).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get(path).status_code == 403
    client.app.dependency_overrides.pop(actor)
    assert client.get(path).status_code == 401
