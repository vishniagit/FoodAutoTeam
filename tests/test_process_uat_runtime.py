from datetime import datetime, timedelta, timezone
from uuid import uuid4
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from apps.api.domains import process_maps, process_uat_workspace as api
from apps.api.domains.task_types import CATALOG
from apps.api.models import Base, Audit
from apps.api.process_map_models import ProcessMap, ProcessMapVersion
from apps.api.process_uat_models import ProcessUATPlan, ProcessUATEvidence
from apps.api.prompt_models import PromptFamily
from apps.api.security import actor, PERMISSIONS
from apps.api.services import process_uat_runtime as service
from apps.api.services.process_maps import MODEL

AT = datetime(2026, 10, 6, 12, tzinfo=timezone.utc)
XML = f'<b:definitions xmlns:b="{MODEL}"><b:process id="process"><b:laneSet id="lanes"><b:lane id="lane"><b:flowNodeRef>step</b:flowNodeRef></b:lane></b:laneSet><b:userTask id="step"/></b:process></b:definitions>'


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(service, 'now', lambda: AT)
    engine = create_engine('sqlite:///' + str(tmp_path / 'uat.db'), connect_args={'check_same_thread': False, 'timeout': 0.1})
    Base.metadata.create_all(engine)
    application = FastAPI(); application.state.engine = engine
    application.include_router(process_maps.router); application.include_router(api.router)
    user = {'id': 'subject', 'tenant_id': 'one', 'roles': ['head'], 'demo': True}
    application.dependency_overrides[actor] = lambda: user
    with TestClient(application) as client:
        yield client, engine, user
    engine.dispose()


def new_map(client, role='buyer', prompt=None):
    mapping = {'node_id': 'step', 'task_type_code': 'rfq_followup'}
    if prompt: mapping['prompt_family_id'] = prompt
    result = client.post('/process-maps', json={'title': 'Синтетическая тестовая карта', 'xml': XML,
        'source_note': 'Только тест, не процесс компании', 'lane_roles': {'lane': role},
        'mappings': [mapping], 'idempotency_key': str(uuid4())})
    assert result.status_code == 201, result.text
    return result.json()['map']


def plan_body(source, **changes):
    result = {'map_id': source['id'], 'map_number': source['current_version'], 'map_head_version': source['version'],
        'role': 'buyer', 'title': 'Ручной план тестирования', 'source_note': 'Ручные сценарии синтетического теста',
        'idempotency_key': str(uuid4()), 'scenarios': [{'case_id': 'case'+str(i), 'node_id': 'step',
            'action': 'Проверить локальный интерфейс', 'expected_outcome': 'Внешнее письмо не отправляется',
            'source_note': 'Ручной сценарий', 'prompt_source_ref': 'source14.2'} for i in range(5)]}
    return result | changes


def create_plan(client, source=None, **changes):
    source = source or new_map(client)
    request = plan_body(source, **changes)
    result = client.post('/process-uat/plans', json=request)
    assert result.status_code == 201, result.text
    return result.json(), request


def observation(plan, **changes):
    return {'case_id': 'case0', 'verdict': 'pass', 'observation': 'Проверено вручную в локальном интерфейсе',
        'source_note': 'Тестовые сведения', 'observed_at': AT.isoformat(), 'expected_sequence': 0,
        'expected_plan_hash': plan['plan_fingerprint'], 'idempotency_key': str(uuid4()), **changes}


def test_manual_plan_and_attestation_never_company_acceptance_or_automatic_tasks(app):
    client, engine, user = app
    plan, _ = create_plan(client)
    assert plan['coverage']['counts']['missing'] == 5 and plan['company_accepted'] is False
    source = client.get('/process-uat/maps/'+plan['map_id']+'/source?number=1').json()
    assert 'source_xml' not in source and source['role_basis'] == 'declared_lane_role_not_full_RACI'
    user['roles'] = ['buyer']
    result = client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan))
    assert result.status_code == 201, result.text
    evidence = result.json()['evidence']['evidence']
    assert evidence['actor_subject'] == 'subject' and evidence['demo'] is True
    assert evidence['company_accepted'] is False and evidence['effect_hours'] is None
    detail = client.get('/process-uat/plans/'+plan['id']).json()
    assert detail['coverage']['counts']['pass'] == 1
    assert detail['coverage']['counts']['missing'] == 4
    with Session(engine) as db:
        from apps.api.models import Task
        assert db.scalar(select(func.count()).select_from(Task)) == 0


def test_exact_key_replays_and_conflicting_payloads(app):
    client, engine, user = app
    plan, body = create_plan(client)
    replay = client.post('/process-uat/plans', json=body)
    assert replay.status_code == 201 and replay.json()['unchanged']
    assert client.post('/process-uat/plans', json=body | {'title': 'Другой план'}).status_code == 409
    user['roles'] = ['buyer']
    request = observation(plan)
    first = client.post('/process-uat/plans/'+plan['id']+'/attest', json=request)
    repeat = client.post('/process-uat/plans/'+plan['id']+'/attest', json=request)
    assert first.status_code == repeat.status_code == 201 and repeat.json()['unchanged']
    assert first.json()['evidence']['id'] == repeat.json()['evidence']['id']
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=request | {'verdict': 'fail'}).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ProcessUATPlan)) == 1
        assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 1


def test_corrective_append_and_stale_sequence(app):
    client, _, user = app
    plan, _ = create_plan(client)
    user['roles'] = ['buyer']
    first = client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan, verdict='fail')).json()['evidence']
    correction = client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan, expected_sequence=1))
    assert correction.status_code == 201 and correction.json()['evidence']['sequence'] == 2
    assert correction.json()['evidence']['evidence']['previous_fingerprint'] == first['evidence_fingerprint']
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 409
    page = client.get('/process-uat/plans/'+plan['id']+'/evidence?limit=1').json()
    assert len(page['items']) == 1 and page['has_more']
    second = client.get('/process-uat/plans/'+plan['id']+'/evidence', params={'limit': 1, 'cursor': page['next_cursor']}).json()
    assert second['items'][0]['id'] != page['items'][0]['id']


def test_roles_tenants_and_no_manager_impersonation(app):
    client, _, user = app
    plan, _ = create_plan(client)
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 403
    user['roles'] = ['designer']
    assert client.get('/process-uat/plans/'+plan['id']).status_code == 403
    assert client.get('/process-uat/plans/'+plan['id']+'/evidence').status_code == 403
    assert client.get('/process-uat/plans').json()['items'] == []
    user['roles'] = ['head']; user['tenant_id'] = 'two'
    assert client.get('/process-uat/plans/'+plan['id']).status_code == 404
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 404


def test_finance_role_notes_require_current_finance_permission_before_snapshot_select(app, monkeypatch):
    client, engine, user = app
    source = new_map(client, 'finance')
    plan, _ = create_plan(client, source, role='finance')
    rights = set(PERMISSIONS['head']) - {'finance.read'}
    monkeypatch.setitem(PERMISSIONS, 'head', rights)
    sql = []
    def capture(_conn, _cursor, statement, *_): sql.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        result = client.get('/process-uat/plans/'+plan['id'])
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert result.status_code == 403
    assert not any('process_uat_plans.snapshot' in item for item in sql)
    assert client.get('/process-uat/plans').json()['items'] == []
    user['roles'] = ['finance']
    assert client.get('/process-uat/plans/'+plan['id']).status_code == 200


@pytest.mark.parametrize('change', ['head', 'catalog', 'family', 'lane'])
def test_source_change_blocks_new_evidence_and_marks_old_coverage_stale(app, monkeypatch, change):
    client, engine, user = app
    prompt = None
    if change == 'family':
        with Session(engine) as db:
            db.add(PromptFamily(id='family', tenant_id='one', code='family', task_code='review_tagging', title='Fixture', data_class='internal'))
            db.commit()
        prompt = 'family'
    source = new_map(client, prompt=prompt)
    plan, _ = create_plan(client, source)
    user['roles'] = ['buyer']
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 201
    if change == 'catalog': monkeypatch.setitem(CATALOG, 'rfq_followup', CATALOG['rfq_followup'] | {'title': 'Changed'})
    elif change == 'family':
        with Session(engine) as db:
            db.get(PromptFamily, 'family').version = 2; db.commit()
    else:
        user['roles'] = ['head']
        request = {'version': 1, 'source_note': 'Новая тестовая версия', 'lane_roles': {'lane': 'finance' if change == 'lane' else 'buyer'},
            'mappings': [{'node_id': 'step', 'task_type_code': 'rfq_followup'}], 'idempotency_key': str(uuid4())}
        assert client.post('/process-maps/'+source['id']+'/versions', json=request).status_code == 200
        user['roles'] = ['buyer']
    result = client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan, expected_sequence=1))
    assert result.status_code == 409
    detail = client.get('/process-uat/plans/'+plan['id']).json()
    assert detail['source_current'] is False and detail['coverage']['counts']['stale'] == 1
    assert detail['coverage']['counts']['pass'] == 0


@pytest.mark.parametrize('extra', [{'observed_at': (AT+timedelta(seconds=1)).isoformat()}, {'observed_at': '2026-10-06T12:00:00'},
    {'observed_at': 1}, {'expected_sequence': True}, {'case_id': 'missing'}, {'observation': ' '}, {'actor_subject': 'another-person'}])
def test_attestation_invalid_data_no_writes(app, extra):
    client, engine, user = app
    plan, _ = create_plan(client)
    user['roles'] = ['buyer']
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan, **extra)).status_code == 422
    with Session(engine) as db: assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 0


def test_audit_failure_rolls_back_plan_and_attestation(app, monkeypatch):
    client, engine, user = app
    plan, _ = create_plan(client)
    def fail(*_args, **_kwargs): raise HTTPException(409, 'Synthetic audit failure')
    from fastapi import HTTPException
    monkeypatch.setattr(service, 'log', fail)
    user['roles'] = ['buyer']
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 409
    user['roles'] = ['head']
    assert client.post('/process-uat/plans', json=plan_body(new_map(client))).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ProcessUATPlan)) == 1
        assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 0


def test_history_cap_gives_unknown_counts_and_blocks_append(app, monkeypatch):
    client, _, user = app
    plan, _ = create_plan(client)
    user['roles'] = ['buyer']
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 201
    monkeypatch.setattr(service, 'MAX_CHAIN', 0)
    detail = client.get('/process-uat/plans/'+plan['id']).json()
    assert detail['coverage']['counts'] is None and detail['coverage']['reason'] == 'evidence_history_limit_exceeded'
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan, expected_sequence=1)).status_code == 409


def test_foreign_family_and_invalid_lane_or_node_fail_closed(app):
    client, _, _ = app
    source = new_map(client)
    request = plan_body(source)
    request['scenarios'][0]['node_id'] = 'missing'
    assert client.post('/process-uat/plans', json=request).status_code == 422
    source = new_map(client, 'finance')
    assert client.post('/process-uat/plans', json=plan_body(source)).status_code == 422


def test_plan_roles_history_cursor_and_bounds(app):
    client, _, user = app
    source = new_map(client)
    first, _ = create_plan(client, source)
    second, _ = create_plan(client, source)
    page = client.get('/process-uat/plans?limit=1').json()
    assert len(page['items']) == 1 and page['has_more']
    next_page = client.get('/process-uat/plans', params={'limit': 1, 'cursor': page['next_cursor']}).json()
    assert {page['items'][0]['id'], next_page['items'][0]['id']} == {first['id'], second['id']}
    user['roles'] = ['designer']
    assert client.get('/process-uat/plans', params={'limit': 1, 'cursor': page['next_cursor']}).status_code == 422
    assert client.get('/process-uat/maps?limit=101').status_code == 422


def test_orm_evidence_and_plan_immutable(app):
    client, engine, user = app
    plan, _ = create_plan(client)
    user['roles'] = ['buyer']
    result = client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).json()['evidence']
    for model, identity in ((ProcessUATPlan, plan['id']), (ProcessUATEvidence, result['id'])):
        with pytest.raises(ValueError):
            with Session(engine) as db:
                db.delete(db.get(model, identity)); db.commit()
    with Session(engine) as db: assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 1


def test_sqlite_initial_write_blocks_independent_source_update_before_evidence_append(app, monkeypatch):
    from sqlalchemy.exc import OperationalError
    client, engine, user = app
    plan, _ = create_plan(client)
    user['roles'] = ['buyer']
    original = service.pure.attest
    def interleave(*args, **kwargs):
        with pytest.raises(OperationalError):
            with Session(engine) as writer:
                writer.get(ProcessMap, plan['map_id']).version = 2
                writer.commit()
        return original(*args, **kwargs)
    monkeypatch.setattr(service.pure, 'attest', interleave)
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).status_code == 201
    with Session(engine) as db:
        assert db.get(ProcessMap, plan['map_id']).version == 1
        assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 1


def test_invalid_chain_and_source_byte_overflow_fail_unknown(app, monkeypatch):
    client, engine, user = app
    plan, _ = create_plan(client)
    user['roles'] = ['buyer']
    result = client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan)).json()
    with Session(engine) as db:
        previous = db.get(ProcessUATEvidence, result['evidence']['id'])
        # Corruption fixture direct SQL (real migration guards prohibit this).
        from sqlalchemy import text
        broken = dict(previous.snapshot); broken['previous_fingerprint'] = 'e' * 64; broken['sequence'] = 2
        db.execute(text('UPDATE process_uat_evidence SET sequence=2,snapshot=:snapshot WHERE id=:identity'),
            {'snapshot': json.dumps(broken), 'identity': previous.id})
        db.commit()
    detail = client.get('/process-uat/plans/'+plan['id']).json()
    assert detail['coverage']['counts'] is None and detail['coverage']['reason'] == 'invalid_evidence_chain'
    assert client.post('/process-uat/plans/'+plan['id']+'/attest', json=observation(plan, expected_sequence=2)).status_code == 409
    user['roles'] = ['head']
    monkeypatch.setattr(service, 'MAX_SOURCE_BYTES', 100)
    assert client.post('/process-uat/plans', json=plan_body(new_map(client))).status_code == 422


def test_read_options_and_plan_lists_do_not_select_raw_source_or_scenario_notes(app):
    client, engine, _ = app
    create_plan(client)
    sql = []
    def capture(_conn, _cursor, statement, *_): sql.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        assert client.get('/process-uat/maps').status_code == 200
        assert client.get('/process-uat/plans').status_code == 200
    finally: event.remove(engine, 'before_cursor_execute', capture)
    assert not any('source_xml' in item or 'process_uat_plans.snapshot' in item or 'process_uat_plans.source_note' in item for item in sql)


@pytest.mark.parametrize('shape', ['malformed', 'lane_cap'])
def test_legacy_malformed_or_oversized_lane_source_returns_422_not_500(app, shape):
    from sqlalchemy import text
    client, engine, _ = app
    source = new_map(client)
    with Session(engine) as db:
        version = db.scalar(select(ProcessMapVersion).where(ProcessMapVersion.map_id == source['id']))
        value = {'nodes': ['bad'], 'lanes': []} if shape == 'malformed' else {
            **version.normalized, 'lanes': [{'id': 'l'+str(i), 'node_ids': [], 'process_id': 'process'} for i in range(201)]}
        db.execute(text('UPDATE process_map_versions SET normalized=:value WHERE id=:identity'),
                   {'value': json.dumps(value), 'identity': version.id})
        db.commit()
    assert client.get('/process-uat/maps/'+source['id']+'/source?number=1').status_code == 422
    assert client.post('/process-uat/plans', json=plan_body(source)).status_code == 422
