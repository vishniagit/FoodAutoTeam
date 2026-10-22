import hashlib
from datetime import timedelta
import pytest
from sqlalchemy import select, create_engine, text
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import OIDCSession, Task, now
from apps.api.security import actor, ROLES
from test_api import client, login


def employee(client, **changes):
    response = client.post('/employees', json={'name': 'Демо Закупщик', 'roles': ['buyer'], 'subject': 'demo:buyer', **changes})
    assert response.status_code == 201, response.text
    return response.json()


def task(client, **changes):
    response = client.post('/tasks', json={'title': 'Проверить образцы партии', 'role': 'buyer', **changes})
    assert response.status_code == 201, response.text
    return response.json()


def assigned_count(identity, role=None):
    with Session(app.state.engine) as db:
        rows = list(db.scalars(select(Task).where(Task.assignee_id == identity, Task.status.not_in(('done', 'cancelled')))))
        return sum(role is None or row.role == role for row in rows)


def test_assignment_role_and_version_checks(client):
    login(client)
    e, t = employee(client), task(client)
    initial = assigned_count(e['id'])
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 1, 'employee_id': e['id']}).status_code == 200
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 1, 'employee_id': None}).status_code == 409
    current = next(row for row in client.get('/tasks').json() if row['id'] == t['id'])
    assert current['assignee_name'] == 'Демо Закупщик'
    wrong = task(client, role='designer')
    assert client.put('/tasks/'+wrong['id']+'/assignment', json={'version': 1, 'employee_id': e['id']}).status_code == 422
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 2, 'employee_id': None}).status_code == 200
    assert client.get('/employees').json()[0]['open_tasks'] == initial


def test_self_claim_and_another_person_cannot_change_assigned_task(client):
    login(client)
    e = employee(client)
    other = employee(client, name='Другой закупщик', subject='other-buyer')
    t = task(client)
    login(client, 'buyer')
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 1, 'employee_id': other['id']}).status_code == 403
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 1, 'employee_id': e['id']}).status_code == 200
    assert client.patch('/tasks/'+t['id'], json={'version': 2, 'status': 'in_progress'}).status_code == 200
    app.dependency_overrides[actor] = lambda: {'id': 'other-buyer', 'tenant_id': 'demo', 'roles': ['buyer'], 'demo': False}
    row = next(row for row in client.get('/tasks').json() if row['id'] == t['id'])
    assert not row['can_update']
    assert client.patch('/tasks/'+t['id'], json={'version': 3, 'status': 'done'}).status_code == 403
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 3, 'employee_id': other['id']}).status_code == 403


def test_deactivation_releases_work_revokes_session_and_blocks_login_actor(client):
    login(client)
    e = employee(client)
    initial = assigned_count(e['id'])
    t = task(client, assignee_id=e['id'])
    with Session(app.state.engine) as db:
        db.add(OIDCSession(token_hash=hashlib.sha256(b'test').hexdigest(), subject='demo:buyer', tenant_id='demo', roles=['buyer'], expires_at=now()+timedelta(hours=1)))
        db.commit()
    edit = {'name': 'Демо Закупщик', 'roles': ['buyer'], 'subject': 'demo:buyer', 'active': False, 'version': 1}
    result = client.put('/employees/'+e['id'], json=edit)
    assert result.json()['released_tasks'] == initial + 1
    assert client.put('/employees/'+e['id'], json=edit).status_code == 409
    assert next(row for row in client.get('/tasks').json() if row['id'] == t['id'])['assignee_id'] is None
    with Session(app.state.engine) as db:
        assert db.scalar(select(OIDCSession).where(OIDCSession.subject == 'demo:buyer')) is None
    assert client.post('/tasks', json={'title': 'Новая задача', 'role': 'buyer', 'assignee_id': e['id']}).status_code == 422
    login(client, 'buyer')
    assert client.get('/me').status_code == 403
    assert client.get('/tasks').status_code == 403
    login(client)
    assert client.put('/employees/'+e['id'], json={**edit, 'active': True, 'version': 2}).status_code == 200
    login(client, 'buyer')
    assert client.get('/me').status_code == 200


def test_role_change_releases_only_incompatible_tasks(client):
    login(client)
    e = employee(client, roles=['buyer', 'designer'])
    initial = assigned_count(e['id'], 'designer')
    buyer, designer = task(client, assignee_id=e['id']), task(client, role='designer', assignee_id=e['id'])
    response = client.put('/employees/'+e['id'], json={'name': 'Демо Закупщик', 'roles': ['buyer'], 'subject': 'demo:buyer', 'active': True, 'version': 1})
    assert response.json()['released_tasks'] == initial + 1
    rows = {r['id']: r for r in client.get('/tasks').json()}
    assert rows[buyer['id']]['assignee_id'] == e['id']
    assert rows[designer['id']]['assignee_id'] is None


@pytest.mark.parametrize('role', list(ROLES))
def test_employee_management_and_subject_visibility(client, role):
    login(client)
    employee(client)
    login(client, role)
    rows = client.get('/employees').json()
    can_edit = role in ('head', 'admin')
    assert ('subject' in rows[0]) == can_edit
    response = client.post('/employees', json={'name': 'Сотрудник', 'roles': ['designer']})
    assert response.status_code == (201 if can_edit else 403)


def test_employee_validation_self_protection_and_tenant_isolation(client):
    login(client)
    e = employee(client, name='Руководитель', subject='demo:head', roles=['head'])
    assert client.post('/employees', json={'name': 'Повтор', 'roles': ['buyer'], 'subject': 'demo:head'}).status_code == 409
    assert client.post('/employees', json={'name': 'Ошибка', 'roles': ['viewer']}).status_code == 422
    assert client.post('/employees', json={'name': 'Ошибка', 'roles': ['buyer', 'buyer']}).status_code == 422
    assert client.put('/employees/'+e['id'], json={'name': 'Руководитель', 'subject': 'demo:head', 'roles': ['head'], 'active': False, 'version': 1}).status_code == 422
    t = task(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get('/employees').json() == []
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 1, 'employee_id': e['id']}).status_code == 404
    assert client.put('/employees/'+e['id'], json={'name': 'Другой', 'roles': ['head'], 'active': True, 'version': 1}).status_code == 404


def test_rebinding_releases_work_and_closed_tasks_cannot_be_reassigned(client):
    login(client)
    e = employee(client)
    initial = assigned_count(e['id'])
    t = task(client, assignee_id=e['id'])
    result = client.put('/employees/'+e['id'], json={'name': 'Закупщик', 'roles': ['buyer'], 'subject': 'replacement-buyer', 'active': True, 'version': 1})
    assert result.json()['released_tasks'] == initial + 1
    assert client.patch('/tasks/'+t['id'], json={'version': 1, 'status': 'in_progress'}).status_code == 409
    assert client.patch('/tasks/'+t['id'], json={'version': 2, 'status': 'in_progress'}).status_code == 200
    assert client.patch('/tasks/'+t['id'], json={'version': 3, 'status': 'done'}).status_code == 200
    assert client.put('/tasks/'+t['id']+'/assignment', json={'version': 4, 'employee_id': e['id']}).status_code == 422


def test_employee_migration_keeps_old_tasks_and_refuses_lossy_downgrade(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, '897768f6e85b')
        connection.execute(text("INSERT INTO tasks (id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES ('old','demo','Old task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config, 'head')
        assert connection.execute(text("SELECT assignee_id FROM tasks WHERE id='old'")).scalar() is None
        connection.execute(text("INSERT INTO employees (id,tenant_id,name,subject,roles,active,version,created_at,updated_at) VALUES ('employee','demo','Demo',NULL,'[\"buyer\"]',1,1,'2026-01-01','2026-01-01')"))
        with pytest.raises(RuntimeError, match='Cannot downgrade employee directory'):
            command.downgrade(config, '897768f6e85b')
        assert connection.execute(text('SELECT COUNT(*) FROM employees')).scalar() == 1
        assert connection.execute(text("SELECT title FROM tasks WHERE id='old'")).scalar() == 'Old task'
    engine.dispose()
