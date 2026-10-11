from decimal import Decimal
from types import SimpleNamespace
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit
from apps.api.norm_models import TaskTimeNorm
from apps.api.domains.time_norms import planning
from apps.api.security import actor, ROLES
from test_api import client, login

BODY = {'version': 0, 'minutes': '12.35', 'source_note': 'Замер команды', 'enabled': True}


@pytest.mark.parametrize('role', ROLES)
def test_norm_rights(client, role):
    login(client, role)
    listed = client.get('/time-norms')
    assert listed.status_code == 200 and listed.headers['cache-control'] == 'no-store'
    assert all(row['norm'] is None for row in listed.json()['rows'])
    result = client.put('/time-norms/stock_low', json=BODY)
    assert result.status_code == (200 if role in {'head', 'admin'} else 403)


def test_cas_precision_tenant_and_audit(client):
    login(client)
    path = '/time-norms/stock_low'
    assert client.put(path, json={**BODY, 'version': 1}).status_code == 409
    first = client.put(path, json=BODY).json()
    assert first['minutes'] == '12.35' and first['version'] == 1
    assert client.put(path, json=BODY).status_code == 409
    second = client.put(path, json={**BODY, 'version': 1, 'minutes': '0.01', 'enabled': False}).json()
    assert second['minutes'] == '0.01' and second['version'] == 2
    assert client.put('/time-norms/unknown', json=BODY).status_code == 404
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    assert all(row['norm'] is None for row in client.get('/time-norms').json()['rows'])
    assert client.put(path, json=BODY).status_code == 200
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(TaskTimeNorm)).all()) == 2
        audits = db.scalars(select(Audit).where(Audit.action == 'task_time_norm.updated')).all()
        assert len(audits) == 3
        assert audits[0].detail['minutes'] == '12.35'


@pytest.mark.parametrize('invalid', [
    {'minutes': '0'}, {'minutes': '-1'}, {'minutes': '100000.01'}, {'minutes': '0.001'},
    {'minutes': 'NaN'}, {'minutes': 'Infinity'}, {'minutes': True}, {'enabled': 'false'},
    {'source_note': '   '}, {'version': True}, {'version': -1},
])
def test_invalid_norms_leave_no_rows(client, invalid):
    login(client)
    assert client.put('/time-norms/stock_low', json={**BODY, **invalid}).status_code == 422
    assert all(row['norm'] is None for row in client.get('/time-norms').json()['rows'])


def test_planning_active_precision_and_no_historical_savings():
    def task(status='open', type_code=None, source='stock_low'):
        return SimpleNamespace(status=status, type_code=type_code, source=source)
    norms = {'stock_low': SimpleNamespace(minutes=Decimal('0.10'), enabled=True),
             'card_approve': SimpleNamespace(minutes=Decimal('55.50'), enabled=False)}
    result = planning([task(), task('waiting'), task('done'), task(type_code='card_approve'),
                       task(type_code='unknown'), task(source='manual')], norms)
    assert result['planned_minutes'] == '0.20'
    assert result['tasks_with_norm'] == 2 and result['tasks_without_norm'] == 3
    assert result['saved_labour_hours'] is None


def test_workload_current_norm_recalculates_without_deadline_mutation(client):
    login(client)
    task = client.post('/task-types/stock_low/create', json={}).json()
    before = client.get('/tasks').json()
    assert client.put('/time-norms/stock_low', json=BODY).status_code == 200
    report = client.get('/workload').json()
    assert report['summary']['effort']['planned_minutes'] == '12.35'
    assert report['summary']['effort']['saved_labour_hours'] is None
    assert client.put('/time-norms/stock_low', json={**BODY, 'version': 1, 'minutes': '20'}).status_code == 200
    assert client.get('/workload').json()['summary']['effort']['planned_minutes'] == '20.00'
    assert client.get('/tasks').json() == before
    login(client, 'designer')
    assert client.get('/workload').json()['summary']['effort']['planned_minutes'] == '0.00'


def test_foreign_norm_does_not_estimate_visible_workload(client):
    login(client)
    assert client.post('/task-types/stock_low/create', json={}).status_code == 201
    with Session(app.state.engine) as db:
        db.add(TaskTimeNorm(tenant_id='foreign', code='stock_low', minutes=Decimal('500'),
                            source_note='Foreign private source', enabled=True))
        db.commit()
    result = client.get('/workload').json()['summary']['effort']
    assert result['planned_minutes'] == '0.00' and result['tasks_with_norm'] == 0
    assert 'Foreign private source' not in client.get('/time-norms').text
    assert client.put('/time-norms/stock_low', json=BODY).status_code == 200
    report = client.get('/workload').json()
    assert report['summary']['effort']['planned_minutes'] == '12.35'
    assert next(row for row in report['by_role'] if row['role']=='buyer')['effort']['planned_minutes'] == '12.35'
