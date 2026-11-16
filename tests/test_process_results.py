"""Manual process results are evidence, separate from task completion and external verification."""
from datetime import date, timedelta
from apps.api.services.marketplace_reports import today as business_today
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import Task
from apps.api.workspace_models import Employee
from apps.api.security import actor


def setup_run(client, *, required=True, assigned=True):
    login(client)
    process = client.post('/v2/team/processes', json={
        'title': 'Передача кодов и УПД', 'owner_role': 'head',
        'steps': [{'key': 's1', 'title': 'Получить УПД от склада', 'role': 'logistician', 'days': 0,
                   'result_required': required, 'result_label': 'УПД и коды партии'}]}).json()
    response = client.post('/v2/team/processes/'+process['id']+'/runs', json={
        'version': process['version'], 'title': 'Партия учебного товара', 'start_on': business_today().isoformat()})
    assert response.status_code == 201, response.text
    run = response.json()
    if assigned:
        with Session(app.state.engine) as db:
            person = Employee(tenant_id='demo', name='Учебный логист', subject='observed-worker', roles=['logistician'], active=True)
            db.add(person); db.flush()
            task = db.get(Task, run['tasks'][0]); task.assignee_id = person.id; task.version += 1; db.commit()
    return process['id'], run['id'], run['tasks'][0]


def view(client, process_id):
    process = next(p for p in client.get('/v2/team/processes').json()['items'] if p['id'] == process_id)
    return [*process['running'], *process['finished']][0]


def payload(client, process_id, **extra):
    run = view(client, process_id)
    return {'version': run['version'], 'task_version': run['steps'][0]['task_version'], 'idempotency_key': str(uuid4()),
            'outcome': 'confirmed', 'source_ref': 'УПД 42, партия учебного товара',
            'note': 'Человек сверил документ и коды партии', 'observed_on': business_today().isoformat(), **extra}


def complete_task(client, task_id):
    row = client.get('/v2/tasks/'+task_id).json()
    for status in ['in_progress', 'done']:
        response = client.patch('/tasks/'+task_id, json={'version': row['version'], 'status': status})
        assert response.status_code == 200, response.text
        row = response.json()


def test_done_task_requires_document_and_replay_is_one_receipt(client):
    process_id, run_id, task_id = setup_run(client)
    complete_task(client, task_id)
    before = view(client, process_id)
    assert before['state'] == 'running' and before['done'] == 0 and before['steps'][0]['result_state'] == 'missing'
    body = payload(client, process_id)
    path = '/v2/team/process-runs/'+run_id+'/steps/s1/results'
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['result']['basis'] == 'manual_attestation' and result['result']['external_verified'] is False
    assert result['result']['responsible_name'] == 'Учебный логист'
    assert client.post(path, json=body).json()['unchanged'] is True
    final = view(client, process_id)
    assert final['state'] == 'done' and final['done'] == 1 and len(final['steps'][0]['result_history']) == 1
    assert client.post(path, json={**body, 'note': 'Другой результат под прежним ключом'}).status_code == 409


def test_disputed_result_is_not_completion_and_history_is_retained(client):
    process_id, run_id, task_id = setup_run(client)
    complete_task(client, task_id)
    path = '/v2/team/process-runs/'+run_id+'/steps/s1/results'
    response = client.post(path, json=payload(client, process_id, outcome='needs_review'))
    assert response.status_code == 200, response.text
    current = view(client, process_id)
    assert current['state'] == 'running' and current['steps'][0]['result_state'] == 'needs_review'
    assert client.post(path, json=payload(client, process_id, source_ref='Исправленный УПД 43')).status_code == 200
    current = view(client, process_id)
    assert current['state'] == 'done' and [r['outcome'] for r in current['steps'][0]['result_history']] == ['needs_review', 'confirmed']


def test_result_needs_assignment_real_date_and_explicit_fields(client):
    process_id, run_id, _ = setup_run(client, assigned=False)
    path = '/v2/team/process-runs/'+run_id+'/steps/s1/results'
    assert client.post(path, json=payload(client, process_id)).status_code == 422
    process_id, run_id, _ = setup_run(client)
    path = '/v2/team/process-runs/'+run_id+'/steps/s1/results'
    assert client.post(path, json=payload(client, process_id, observed_on=(business_today()+timedelta(days=1)).isoformat())).status_code == 422
    assert client.post(path, json=payload(client, process_id, external_verified=True)).status_code == 422
    assert client.post(path, json=payload(client, process_id, source_ref='   ')).status_code == 422


def test_stale_task_version_rolls_back_run_claim_and_keeps_input_retryable(client):
    process_id, run_id, task_id = setup_run(client)
    body = payload(client, process_id)
    with Session(app.state.engine) as db:
        task = db.get(Task, task_id); task.version += 1; db.commit()
    response = client.post('/v2/team/process-runs/'+run_id+'/steps/s1/results', json=body)
    assert response.status_code == 409, response.text
    current = view(client, process_id)
    assert current['version'] == body['version'] and current['steps'][0]['result_history'] == []


def test_assignee_can_record_but_other_role_and_tenant_cannot(client):
    process_id, run_id, _ = setup_run(client)
    body = payload(client, process_id)
    path = '/v2/team/process-runs/'+run_id+'/steps/s1/results'
    app.dependency_overrides[actor] = lambda: {'id': 'another-worker', 'tenant_id': 'demo', 'roles': ['logistician']}
    assert client.post(path, json=body).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'observed-worker', 'tenant_id': 'demo', 'roles': ['logistician']}
    assert client.post(path, json=body).status_code == 200
    app.dependency_overrides[actor] = lambda: {'id': 'foreign-manager', 'tenant_id': 'elsewhere', 'roles': ['head']}
    assert client.post(path, json=body).status_code == 404


def test_cancelled_step_is_not_success_and_cannot_attest(client):
    process_id, run_id, task_id = setup_run(client)
    task = client.get('/v2/tasks/'+task_id).json()
    assert client.patch('/tasks/'+task_id, json={'version': task['version'], 'status': 'cancelled'}).status_code == 200
    current = view(client, process_id)
    assert current['state'] != 'done' and current['done'] == 0
    assert client.post('/v2/team/process-runs/'+run_id+'/steps/s1/results', json=payload(client, process_id)).status_code == 422


def test_old_process_does_not_gain_new_completion_requirement(client):
    process_id, run_id, task_id = setup_run(client, required=False)
    complete_task(client, task_id)
    assert view(client, process_id)['state'] == 'done'
    assert client.post('/v2/team/process-runs/'+run_id+'/steps/s1/results', json=payload(client, process_id)).status_code == 422


def test_unactivated_personal_account_cannot_be_named_as_confirmed_responsible(client):
    process_id, run_id, task_id = setup_run(client)
    with Session(app.state.engine) as db:
        task = db.get(Task, task_id)
        person = db.get(Employee, task.assignee_id); person.subject = 'local:unactivated-entry'; db.commit()
    current = view(client, process_id)
    assert current['steps'][0]['can_record_result'] is False
    response = client.post('/v2/team/process-runs/'+run_id+'/steps/s1/results', json=payload(client, process_id))
    assert response.status_code == 422, response.text


def test_changed_task_identity_makes_old_receipt_preliminary(client):
    process_id, run_id, task_id = setup_run(client)
    complete_task(client, task_id)
    response = client.post('/v2/team/process-runs/'+run_id+'/steps/s1/results', json=payload(client, process_id))
    assert response.status_code == 200, response.text
    with Session(app.state.engine) as db:
        task = db.get(Task, task_id); task.title = 'Другая работа по тому же идентификатору'; task.version += 1; db.commit()
    current = view(client, process_id)
    assert current['state'] == 'running' and current['done'] == 0
    assert current['steps'][0]['result_state'] == 'stale' and len(current['steps'][0]['result_history']) == 1
