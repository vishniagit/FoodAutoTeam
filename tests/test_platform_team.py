"""P13b contracts: no network, tenant/role/payroll boundaries, audited core writes."""
from datetime import date, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit, Task, now
from apps.api.workspace_models import Employee
from apps.api.security import actor
from apps.api.opex_models import CashPayrollGrant
from apps.api.services import platform_team
from test_platform_api_core import client, engine, offline, user  # noqa: F401


@pytest.fixture
def people(engine):
    with Session(engine) as db:
        for identity, subject, role, tenant in [('head', 'person', 'head', 'pa1'), ('manager', 'manager-login', 'marketplace_manager', 'pa1'), ('second', 'second-login', 'marketplace_manager', 'pa1'), ('designer', 'designer-login', 'designer', 'pa1'), ('foreign', 'foreign-login', 'head', 'other')]:
            db.add(Employee(id=identity, name='Сотрудник '+identity, subject=subject, roles=[role], tenant_id=tenant))
        for identity, role, assignee in [('task', 'marketplace_manager', 'manager'), ('design', 'designer', 'designer'), ('free', 'marketplace_manager', None)]:
            db.add(Task(id=identity, tenant_id='pa1', title='Проверка '+identity, role=role, source='manual', assignee_id=assignee, due_at=now()-timedelta(days=1)))
        db.commit()


READS = ['/v3/team/people', '/v3/team/knowledge', '/v3/team/processes', '/v3/team/maps', '/v3/team/chats']


@pytest.mark.parametrize('path', READS)
def test_read_auth_empty_and_roles(client, people, path):
    for role, identity in [('head', 'person'), ('marketplace_manager', 'manager-login'), ('designer', 'designer-login')]:
        client.app.dependency_overrides[actor] = lambda r=role, i=identity: user(r, identity=i)
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'no-store'
        assert 'foreign' not in response.text
    client.app.dependency_overrides.pop(actor)
    assert client.get(path).status_code == 401


def test_people_empty(client):
    data = client.get('/v3/team/people').json()
    assert data['items'] == [] and data['reason'] and data['unassigned'] == 0


def test_people_visible_tasks_weeks_and_no_payroll_even_head(client, people, engine):
    for role, identity in [('head', 'person'), ('marketplace_manager', 'manager-login'), ('designer', 'designer-login')]:
        client.app.dependency_overrides[actor] = lambda r=role, i=identity: user(r, identity=i)
        data = client.get('/v3/team/people?week=2026-11-15')
        assert data.status_code == 200, data.text
        assert data.json()['week'] == '2026-11-09'
        indexed = {p['id']: p for p in data.json()['items']}
        assert indexed['manager']['open_tasks'] == (0 if role == 'designer' else 1)
        assert indexed['designer']['open_tasks'] == (0 if role == 'marketplace_manager' else 1)
        assert indexed['manager']['overdue'] == indexed['manager']['open_tasks']
        for name in ('salary', 'payroll', 'wage', 'subject', 'compensation'):
            assert name not in data.text
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='pa1', subject_hash=sha256(b'person').hexdigest(), source_ref='Личный допуск'))
        db.commit()
    client.app.dependency_overrides[actor] = lambda: user()
    assert 'salary' not in client.get('/v3/team/people').text


def test_p3_assignment_is_audited_conflicts_and_role_restrictions(client, people, engine):
    response = client.patch('/v3/tasks/task', json={'version': 1, 'assignee_id': 'second'})
    assert response.status_code == 200, response.text
    assert response.json()['assignee_id'] == 'second'
    assert client.patch('/v3/tasks/task', json={'version': 1, 'assignee_id': 'manager'}).status_code == 409
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='manager-login')
    assert client.patch('/v3/tasks/task', json={'version': 2, 'assignee_id': 'manager'}).status_code == 403
    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'task.assigned')).detail['after'] == 'second'


def article_body(roles):
    return {'code': 'test-doc', 'title': 'Инструкция карточки', 'owner': 'Руководитель', 'source_ref': 'Решение команды', 'effective_from': '2026-01-01', 'review_on': '2027-01-01', 'access_roles': roles, 'sections': [{'key': 'start', 'title': 'Карточки', 'text': 'Проверить карточки перед запуском'}]}


def test_knowledge_search_detail_and_global_search_acl(client, engine):
    # Core authoring endpoint is used to prepare realistic version/ACL records.
    response = client.post('/v3/team/knowledge', json=article_body(['head', 'marketplace_manager']))
    assert response.status_code == 201, response.text
    identity = response.json()['document']['id']
    for role, visible in [('head', True), ('marketplace_manager', True), ('designer', False)]:
        client.app.dependency_overrides[actor] = lambda r=role: user(r)
        listing = client.get('/v3/team/knowledge?q=карточки')
        assert bool(listing.json()['data']['items']) == visible
        assert client.get(f'/v3/team/knowledge/{identity}').status_code == (200 if visible else 404)
        assert any(r['kind'] == 'knowledge' for r in client.get('/v3/search?q=карточки').json()['items']) == visible
    client.app.dependency_overrides[actor] = lambda: user('head', tenant='other')
    assert client.get(f'/v3/team/knowledge/{identity}').status_code == 404


def test_process_edit_empty_forbidden_and_audit(client, people, engine):
    body = {'title': 'Проверка карточек', 'owner_role': 'marketplace_manager', 'steps': [{'key': 's1', 'title': 'Проверить текст', 'role': 'designer', 'days': 1}]}
    response = client.post('/v3/team/processes', json=body)
    assert response.status_code == 201, response.text
    identity = response.json()['data']['id']
    assert client.put(f'/v3/team/processes/{identity}', json={**body, 'version': 1, 'title': 'Проверка контента'}).status_code == 200
    assert client.put(f'/v3/team/processes/{identity}', json={**body, 'version': 1}).status_code == 409
    assert client.put('/v3/team/processes/missing', json={**body, 'version': 1}).status_code == 404
    for role in ('designer', 'marketplace_manager'):
        client.app.dependency_overrides[actor] = lambda r=role: user(r)
        assert client.post('/v3/team/processes', json=body).status_code == 403
        assert client.get('/v3/team/processes').json()['data']['items'][0]['title'] == 'Проверка контента'
    with Session(engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action.in_(('process.created', 'process.updated')))))) == 2


def create_chat(client):
    response = client.post('/v3/team/chats', json={'title': 'Карточки команды', 'member_ids': ['manager', 'second'], 'request_key': str(uuid4())})
    assert response.status_code == 201, response.text
    return response.json()['data']['id']


def test_chat_replies_mentions_links_idempotency_and_private_sse(client, people, engine, monkeypatch):
    identity = create_chat(client)
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='manager-login')
    body = {'text': 'Посмотри @[Коллега](employee:second) [Задача](/tasks/task)', 'request_key': str(uuid4())}
    response = client.post(f'/v3/team/chats/{identity}/messages', json=body)
    assert response.status_code == 201, response.text
    first = response.json()['data']['id']
    assert client.post(f'/v3/team/chats/{identity}/messages', json=body).json()['data']['id'] == first
    assert client.post(f'/v3/team/chats/{identity}/messages', json={**body, 'text': 'Другое сообщение'}).status_code == 409
    assert client.post(f'/v3/team/chats/{identity}/messages', json={**body, 'text': '@[Чужой](employee:foreign)'}).status_code == 422
    assert client.post(f'/v3/team/chats/{identity}/messages', json={**body, 'text': '[Чужая задача](/tasks/design)'}).status_code == 404
    response = client.post(f'/v3/team/chats/{identity}/messages', json={'text': 'Готово', 'reply_to_id': first, 'request_key': str(uuid4())})
    assert response.status_code == 201 and response.json()['data']['reply']['id'] == first
    with Session(engine) as db:
        data = platform_team.live_events(db, user('marketplace_manager', identity='second-login'), now()-timedelta(minutes=1))
        assert any(e[0] == 'chat_changed' and e[3]['chat_id'] == identity for e in data)
        assert 'Посмотри' not in str(data)
        assert not platform_team.live_events(db, user('designer', identity='designer-login'), now()-timedelta(minutes=1))
        assert not platform_team.live_events(db, user('head', tenant='other'), now()-timedelta(minutes=1))
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'chat.message_sent')))) == 2
    client.app.dependency_overrides[actor] = lambda: user('designer', identity='designer-login')
    assert client.get(f'/v3/team/chats/{identity}/messages').status_code == 404
    assert client.get('/v3/team/chats').json()['data']['items'] == []


def test_chat_empty_missing_and_no_employee(client, people):
    identity = create_chat(client)
    assert client.get(f'/v3/team/chats/{identity}/messages').json()['data']['items'] == []
    assert client.get('/v3/team/chats/missing').status_code == 404
    assert client.post(f'/v3/team/chats/{identity}/messages', json={'text': ' ', 'request_key': str(uuid4())}).status_code == 422
    client.app.dependency_overrides[actor] = lambda: user(identity='unlinked')
    assert client.get('/v3/team/chats').status_code == 403


def test_discussion_uses_core_acl_audit_and_sse(client, people, engine):
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='manager-login')
    assert client.get('/v3/team/discussions/task/task').json()['data']['items'] == []
    body = {'text': 'Посмотри @[Коллега](employee:second)', 'request_id': str(uuid4())}
    response = client.post('/v3/team/discussions/task/task', json=body)
    assert response.status_code == 201, response.text
    assert len(client.get('/v3/team/discussions/task/task').json()['data']['items']) == 1
    with Session(engine) as db:
        assert any(e[0] == 'discussion_changed' for e in platform_team.live_events(db, user(), now()-timedelta(minutes=1)))
        assert not platform_team.live_events(db, user('designer', identity='designer-login'), now()-timedelta(minutes=1))
        assert db.scalar(select(Audit).where(Audit.action == 'discussion.message_created'))
    client.app.dependency_overrides[actor] = lambda: user('designer', identity='designer-login')
    assert client.get('/v3/team/discussions/task/task').status_code == 404
    assert client.post('/v3/team/discussions/task/task', json=body).status_code == 404


def test_maps_append_raci_permissions_conflicts_and_atomic_audit(client, engine):
    from test_process_maps import XML
    from apps.api.raci_models import RACIBase
    RACIBase.metadata.create_all(engine)
    from apps.api.domains import process_maps
    from apps.api.process_map_models import ProcessMap

    with Session(engine) as db:
        parent = ProcessMap(tenant_id=user()['tenant_id'], title='Тестовая карта', creator=user()['id'],
                            idempotency_key='map-test', fingerprint='fixture')
        db.add(parent)
        db.flush()
        body = process_maps.Import(source_note='Ручной пример для проверки', xml=XML, idempotency_key='map-test')
        process_maps.add_version(db, user(), parent, body, XML, 1)
        identity = parent.id
        db.commit()
    assert client.get('/v3/team/maps').json()['data']['items'][0]['id'] == identity
    assert client.get(f'/v3/team/maps/{identity}').json()['data']['version']['number'] == 1
    path = f'/v3/team/maps/{identity}/versions/1/raci'
    source = client.get(path).json()['data']
    payload = {'revision': 0, 'map_head_version': 1, 'source_hash': source['source_hash'], 'effective_on': '2026-11-15', 'source_note': 'Распределение по решению команды', 'idempotency_key': 'raci-key', 'assignments': [{'node_id': 'step', 'R': ['designer'], 'A': 'head', 'C': [], 'I': []}]}
    response = client.post(path, json=payload)
    assert response.status_code == 201, response.text
    assert response.json()['data']['state'] == 'complete'
    assert client.post(path, json=payload).json()['data']['unchanged']
    assert client.post(path, json={**payload, 'idempotency_key': 'stale-key'}).status_code == 409
    body = {'version': 1, 'source_note': 'Изменение ответственной роли', 'lane_roles': {'lane': 'designer'}, 'mappings': [], 'idempotency_key': 'map-edit'}
    response = client.post(f'/v3/team/maps/{identity}/versions', json=body)
    assert response.status_code == 200, response.text
    assert response.json()['data']['map']['version'] == 2
    assert client.post(f'/v3/team/maps/{identity}/versions', json={**body, 'idempotency_key': 'other-key'}).status_code == 409
    assert client.get('/v3/team/maps/missing').status_code == 404
    for role in ('designer', 'marketplace_manager'):
        client.app.dependency_overrides[actor] = lambda r=role: user(r)
        assert client.get(path).status_code == 200
        assert client.post(path, json=payload).status_code == 403
        assert client.post(f'/v3/team/maps/{identity}/versions', json=body).status_code == 403
    with Session(engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'process.raci_recorded')))) == 1


def test_result_projection_hides_other_roles_task_and_evidence(client, people, engine):
    from apps.api.workspace_v2_models import WorkspaceProcessRun
    body = {'title': 'Проверка карточек', 'owner_role': 'head', 'steps': [{'key': 's1', 'title': 'Проверить макет', 'role': 'designer', 'days': 0, 'result_required': True}]}
    process = client.post('/v3/team/processes', json=body).json()['data']
    launched = client.post('/v3/team/processes/'+process['id']+'/runs', json={'version': 1, 'title': 'Тестовый запуск', 'start_on': str(date.today())})
    assert launched.status_code == 201, launched.text
    run = launched.json()['data']
    with Session(engine) as db:
        task_id = db.get(WorkspaceProcessRun, run['id']).steps[0]['task_id']
        task = db.get(Task, task_id); task.assignee_id = 'designer'; task.version += 1; db.commit()
        task_version = task.version
    payload = {'version': 1, 'task_version': task_version, 'idempotency_key': str(uuid4()), 'outcome': 'confirmed', 'source_ref': 'Макет 42', 'note': 'Проверен размер и текст', 'observed_on': str(date.today())}
    path = f"/v3/team/process-runs/{run['id']}/steps/s1/results"
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.text
    assert client.post(path, json=payload).json()['data']['unchanged']
    assert client.post('/v3/team/process-runs/missing/steps/s1/results', json=payload).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='manager-login')
    response = client.get('/v3/team/processes')
    assert 'Макет 42' not in response.text and task_id not in response.text
    assert client.post(path, json=payload).status_code == 403
    client.app.dependency_overrides[actor] = lambda: user('designer', identity='designer-login')
    assert 'Макет 42' in client.get('/v3/team/processes').text
    with Session(engine) as db:
        assert db.get(WorkspaceProcessRun, run['id']).version == 2
        assert db.scalar(select(Audit).where(Audit.action == 'process.result_recorded'))
    client.app.dependency_overrides[actor] = lambda: user()
    assert client.post(f"/v3/team/process-runs/{run['id']}/cancel", json={'version': 2}).status_code == 200
    assert client.post('/v3/team/process-runs/missing/cancel', json={'version': 1}).status_code == 404
    assert client.post('/v3/team/processes/missing/runs', json={'version': 1, 'title': 'Тест', 'start_on': str(date.today())}).status_code == 404
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='manager-login')
    assert client.post(f"/v3/team/process-runs/{run['id']}/cancel", json={'version': 3}).status_code == 403
    assert client.post(f"/v3/team/processes/{process['id']}/runs", json={'version': 1, 'title': 'Тест', 'start_on': str(date.today())}).status_code == 403


def test_permissions_and_date_bounds_fail_closed(client):
    assert client.get('/v3/team/people?week=0001-01-01').status_code == 422
    assert client.get('/v3/team/people?week=9999-12-31').status_code == 422
    client.app.dependency_overrides[actor] = lambda: {'id': 'denied', 'tenant_id': 'pa1', 'roles': [], 'demo': False}
    for path in READS:
        assert client.get(path).status_code == 403


def test_chat_event_in_shell_snapshot_revoked_membership(client, people, engine, monkeypatch):
    from apps.api.domains.platform_v3 import events
    from apps.api.chat_models import ChatMember
    identity = create_chat(client)
    request = SimpleNamespace(app=client.app)
    monkeypatch.setattr(events, 'actor', lambda *_: user('marketplace_manager', identity='second-login'))
    assert any(e[0] == 'chat_changed' for e in events.snapshot(request, now()-timedelta(minutes=1)))
    with Session(engine) as db:
        db.scalar(select(ChatMember).where(ChatMember.chat_id == identity, ChatMember.employee_id == 'second')).active = False
        db.commit()
    assert not any(e[0] == 'chat_changed' for e in events.snapshot(request, now()-timedelta(minutes=1)))
