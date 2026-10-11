from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from apps.api.domains.workload_reads import router
from apps.api.models import Audit, Base, Task
from apps.api.norm_models import TaskTimeNorm
from apps.api.workspace_models import Employee
from apps.api.security import actor, PERMISSIONS, ROLES
from test_postgres import postgres  # noqa: F401

AT = datetime(2030, 1, 15, 12, tzinfo=timezone.utc)


def application(engine):
    app = FastAPI(); app.state.engine = engine; app.include_router(router)
    user = {'id': 'subject', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    return app, user


def task(db, identity, **values):
    data = dict(id=identity, tenant_id='one', title='Задача '+identity, role='buyer', source='manual',
        status='open', due_at=AT-timedelta(hours=1), created_at=AT-timedelta(days=10), updated_at=AT)
    data.update(values); db.add(Task(**data))


def transition(db, identity, at, previous='in_progress', following='done', **values):
    data = dict(tenant_id='one', actor='PRIVATE-SUBJECT', action='task.status_changed',
        detail={'id': identity, 'from': previous, 'to': following, 'private_note': 'PRIVATE-NOTE'}, created_at=at)
    data.update(values); db.add(Audit(**data))


@pytest.fixture
def workload(tmp_path, monkeypatch):
    monkeypatch.setattr('apps.api.domains.workload_reads.now', lambda: AT)
    engine = create_engine('sqlite:///'+str(tmp_path/'workload.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    app, user = application(engine)
    with TestClient(app) as client: yield client, engine, user
    engine.dispose()


def seed_events(engine):
    with Session(engine) as db:
        task(db, 'boundary', status='done'); transition(db, 'boundary', AT-timedelta(days=7))
        task(db, 'outside', status='done'); transition(db, 'outside', AT-timedelta(days=7, seconds=1))
        task(db, 'unknown', status='done')
        task(db, 'future', status='done'); transition(db, 'future', AT+timedelta(seconds=1))
        task(db, 'cancelled', status='cancelled'); transition(db, 'cancelled', AT-timedelta(days=1), following='cancelled')
        task(db, 'changed-after-close', status='done', updated_at=AT+timedelta(days=3))
        transition(db, 'changed-after-close', AT-timedelta(days=1))
        task(db, 'contradiction', status='done'); transition(db, 'contradiction', AT-timedelta(days=2))
        transition(db, 'contradiction', AT-timedelta(days=1), previous='done', following='open')
        task(db, 'tie', status='done'); transition(db, 'tie', AT-timedelta(days=1))
        transition(db, 'tie', AT-timedelta(days=1), previous='done', following='open')
        task(db, 'before-created', status='done'); transition(db, 'before-created', AT-timedelta(days=11))
        task(db, 'bad-from', status='done'); transition(db, 'bad-from', AT-timedelta(days=1), previous='open')
        task(db, 'not-active', status='done'); transition(db, 'not-active', AT-timedelta(days=1), tenant_id='two')
        task(db, 'waiting', status='waiting', due_at=AT)
        task(db, 'active', assignee_id='person', type_code='custom', sla_snapshot={'basis': 'business_minutes', 'private': 'PRIVATE'})
        db.add(Employee(id='person', tenant_id='one', name='Исполнитель', roles=['buyer'], active=False, subject='PRIVATE-SSO'))
        db.add(TaskTimeNorm(tenant_id='one', code='custom', minutes=Decimal('12.25'), source_note='PRIVATE-NORM'))
        db.commit()


def test_events_replace_updated_proxy_and_unknown_stays_unknown(workload):
    client, engine, _ = workload; seed_events(engine)
    response = client.get('/workload/summary?days=7'); assert response.status_code == 200, response.text
    result = response.json(); summary = result['summary']
    assert response.headers['cache-control'] == 'no-store'
    assert summary['done_in_period'] == 2 and summary['cancelled_in_period'] == 1
    assert summary['closed_without_event_basis'] == 7
    assert summary['observed_close_hours'] == 144
    assert summary['active'] == 2 and summary['overdue'] == 1
    assert summary['effort'] == {'planned_minutes':'12.25', 'tasks_with_norm':1, 'tasks_without_norm':1,
        'basis':'current_configured_norms', 'saved_labour_hours':None}
    assert summary['business_sla_tasks'] == 1
    assert result['limitations']['missing_event_dates'] == 'unknown_not_inferred_from_updated_at'
    assert client.get('/workload/summary?days=30').json()['summary']['done_in_period'] == 3
    assert 'PRIVATE' not in response.text


def test_bounded_groups_overdue_equal_keys_and_foreign_people(workload):
    client, engine, _ = workload
    with Session(engine) as db:
        for i in range(32):
            identity = f'p{i:02}'
            db.add(Employee(id=identity, tenant_id='one', name='Исполнитель '+identity, roles=['buyer'], subject='PRIVATE-'+identity))
            task(db, f't{i:02}', assignee_id=identity, source=f'type{i:02}')
        db.add(Employee(id='foreign', tenant_id='two', name='FOREIGN', roles=['buyer']))
        task(db, 'broken', assignee_id='foreign'); task(db, 'foreign-task', tenant_id='two')
        db.commit()
    for group in ('person', 'type'):
        first = client.get('/workload/groups-page', params={'group':group}).json()
        second = client.get('/workload/groups-page', params={'group':group, 'cursor':first['next_cursor']}).json()
        rows = first['items'] + second['items']
        assert len(first['items']) == 25 and len(rows) == 33
        assert len({row['key'] for row in rows}) == 33 and not second['has_more']
        assert 'FOREIGN' not in str(rows) and 'PRIVATE' not in str(rows)
    first = client.get('/workload/overdue-page').json()
    second = client.get('/workload/overdue-page', params={'cursor':first['next_cursor']}).json()
    assert len(first['items']) == 25 and len(second['items']) == 8
    assert [row['id'] for row in first['items']+second['items']] == ['broken']+[f't{i:02}' for i in range(32)]


@pytest.mark.parametrize('role', ROLES)
def test_visibility_matches_shared_task_predicates(workload, role):
    client, engine, user = workload; user['roles'] = [role]
    with Session(engine) as db:
        for value in ROLES: task(db, value, role=value)
        db.commit()
    data = client.get('/workload/summary').json()
    expected = len(ROLES) if role in ('head', 'admin', 'viewer') else 1
    assert data['summary']['active'] == expected
    assert len(client.get('/workload/groups-page?group=role').json()['items']) == expected


def test_cursor_scope_permissions_period_and_invalid_arguments(workload, monkeypatch):
    client, engine, user = workload
    with Session(engine) as db:
        for i in range(30): task(db, str(i), source=f'type{i}')
        db.commit()
    token = client.get('/workload/groups-page?group=type').json()['next_cursor']
    for params in ({'group':'role'}, {'group':'type','days':7}):
        assert client.get('/workload/groups-page', params={**params,'cursor':token}).status_code == 422
    user['id'] = 'new-subject'
    assert client.get('/workload/groups-page', params={'group':'type','cursor':token}).status_code == 422
    for path in ('/workload/summary?days=8', '/workload/groups-page?limit=101', '/workload/groups-page?group=bad',
        '/workload/overdue-page?cursor=bad'):
        assert client.get(path).status_code == 422
    monkeypatch.setitem(PERMISSIONS, 'head', PERMISSIONS['head']-{'team.read'})
    for path in ('summary', 'groups-page', 'overdue-page'):
        assert client.get('/workload/'+path).status_code == 403


def test_empty_is_known_zero_but_duration_unknown(workload):
    client, _, _ = workload
    summary = client.get('/workload/summary').json()['summary']
    assert summary['active'] == summary['done_in_period'] == summary['closed_without_event_basis'] == 0
    assert summary['observed_close_hours'] is None
    assert client.get('/workload/groups-page').json()['items'] == []


def test_sql_projection_no_full_task_employee_or_audit_json(workload):
    client, engine, _ = workload; seed_events(engine); reads = []
    def record(conn, cursor, statement, parameters, context, executemany): reads.append(statement.lower())
    event.listen(engine, 'before_cursor_execute', record)
    try:
        for path in ('summary', 'groups-page', 'overdue-page'): assert client.get('/workload/'+path).status_code == 200
    finally: event.remove(engine, 'before_cursor_execute', record)
    assert len(reads) == 3
    assert not any('employees.subject' in text or 'tasks.checklist' in text or 'audit.actor' in text for text in reads)
    assert not any('select audit.detail,' in text or 'select tasks.sla_snapshot,' in text for text in reads)


def test_postgres_registered_event_precision_projection_and_groups(postgres, monkeypatch):
    monkeypatch.setattr('apps.api.domains.workload_reads.now', lambda: AT)
    seed_events(postgres); app, _ = application(postgres)
    with TestClient(app) as client:
        data = client.get('/workload/summary?days=7'); assert data.status_code == 200, data.text
        assert data.json()['summary']['done_in_period'] == 2
        assert data.json()['summary']['observed_close_hours'] == 144
        assert data.json()['summary']['effort']['planned_minutes'] == '12.25'
        groups = client.get('/workload/groups-page?group=person'); assert groups.status_code == 200, groups.text
        assert len(groups.json()['items']) == 2
        overdue = client.get('/workload/overdue-page'); assert overdue.status_code == 200, overdue.text
        assert [row['id'] for row in overdue.json()['items']] == ['active']
