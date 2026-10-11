from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api import security
from apps.api.domains import process_maps, process_uat_workspace, process_uat_export
from apps.api.models import Audit, Base, Task
from apps.api.process_map_models import ProcessMap
from apps.api.process_uat_models import ProcessUATPlan, ProcessUATEvidence
from apps.api.services import process_uat_runtime as runtime, process_uat_export as service
from apps.api.services.process_maps import MODEL

AT = datetime(2026, 10, 6, 12, tzinfo=timezone.utc)
XML = f'<b:definitions xmlns:b="{MODEL}"><b:process id="process"><b:laneSet id="lanes"><b:lane id="lane"><b:flowNodeRef>step</b:flowNodeRef></b:lane></b:laneSet><b:userTask id="step" name="XML_PRIVATE_LABEL"/></b:process></b:definitions>'


@pytest.fixture
def export_app(monkeypatch):
    monkeypatch.setattr(runtime, 'now', lambda: AT)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = FastAPI(); app.state.engine = engine
    app.include_router(process_maps.router); app.include_router(process_uat_workspace.router)
    app.include_router(process_uat_export.router)
    actor = {'id': 'ACTOR_PRIVATE_SUBJECT', 'tenant_id': 'one', 'roles': ['head'], 'demo': True}
    app.dependency_overrides[security.actor] = lambda: actor
    with TestClient(app) as client:
        yield client, engine, actor
    engine.dispose()


def create(client, role='buyer', **changes):
    response = client.post('/process-maps', json={'title': 'Тестовая карта', 'xml': XML,
        'source_note': 'Синтетические данные', 'lane_roles': {'lane': role},
        'mappings': [{'node_id': 'step', 'task_type_code': 'sample_evaluation'}], 'idempotency_key': str(uuid4())})
    assert response.status_code == 201, response.text
    source = response.json()['map']
    body = {'map_id': source['id'], 'map_number': 1, 'map_head_version': source['version'], 'role': role,
        'title': 'Ручные сценарии', 'source_note': 'Источник только синтетического теста', 'idempotency_key': str(uuid4()),
        'scenarios': [{'case_id': 'case'+str(index), 'node_id': 'step', 'action': 'Ручное действие',
            'expected_outcome': 'Ручной ожидаемый результат', 'source_note': 'Источник сценария',
            'prompt_source_ref': 'source14.4'} for index in range(5)]}
    body.update(changes)
    response = client.post('/process-uat/plans', json=body)
    assert response.status_code == 201, response.text
    return response.json(), source


def attest(client, plan, **changes):
    body = {'case_id': 'case0', 'verdict': 'not_checked', 'observation': 'Проверка не выполнялась',
        'source_note': 'Фактический источник теста', 'observed_at': AT.isoformat(), 'expected_sequence': 0,
        'expected_plan_hash': plan['plan_fingerprint'], 'idempotency_key': str(uuid4()), **changes}
    response = client.post('/process-uat/plans/'+plan['id']+'/attest', json=body)
    assert response.status_code == 201, response.text
    return response.json()['evidence']


def url(plan):
    return '/process-uat/plans/'+plan['id']+'/markdown'


def test_export_manual_plan_missing_cases_uses_frozen_source_no_actor_xml_or_writes(export_app):
    client, engine, actor = export_app
    plan, _ = create(client)
    actor['roles'] = ['buyer']
    attest(client, plan)
    before = []
    with Session(engine) as db:
        for model in (Audit, Task, ProcessUATPlan, ProcessUATEvidence):
            before.append(db.scalar(select(func.count()).select_from(model)))
    statements = []
    def observe(_connection, _cursor, statement, _parameters, _context, _many):
        statements.append(statement.lstrip().upper())
    event.listen(engine, 'before_cursor_execute', observe)
    try:
        first = client.get(url(plan)); second = client.get(url(plan))
    finally:
        event.remove(engine, 'before_cursor_execute', observe)
    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    text = first.text
    assert 'company_accepted=false' in text and 'effect_hours=null' in text
    assert '| Не проверено | 1 |' in text and '| Нет свидетельства | 4 |' in text
    assert text.count('### Сценарий case') == 5
    assert 'source14.4' in text and r'sample\_evaluation' in text
    assert 'ACTOR_PRIVATE_SUBJECT' not in text and 'XML_PRIVATE_LABEL' not in text
    assert 'actor_subject' not in text and 'payload_hash' not in text and 'idempotency_key' not in text
    assert not any(statement.startswith(('INSERT', 'UPDATE', 'DELETE')) for statement in statements)
    with Session(engine) as db:
        assert before == [db.scalar(select(func.count()).select_from(model)) for model in (Audit, Task, ProcessUATPlan, ProcessUATEvidence)]
    assert first.headers['content-type'].startswith('text/markdown; charset=utf-8')
    assert first.headers['cache-control'] == 'no-store' and first.headers['x-content-type-options'] == 'nosniff'
    assert first.headers['content-disposition'] == 'attachment; filename="process-uat-buyer-v1.md"'


@pytest.mark.parametrize('roles,status', [(['buyer'],200),(['head'],200),(['admin'],200),(['designer'],403),(['viewer'],403)])
def test_exact_role_acl(export_app, roles, status):
    client, _, actor = export_app
    plan, _ = create(client)
    actor['roles'] = roles
    assert client.get(url(plan)).status_code == status


def test_foreign_tenant_and_missing_plan_are404_without_notes(export_app):
    client, _, actor = export_app
    plan, _ = create(client)
    actor['tenant_id'] = 'two'
    response = client.get(url(plan))
    assert response.status_code == 404 and 'Источник только' not in response.text
    assert client.get('/process-uat/plans/unknown/markdown').status_code == 404


def test_finance_reader_revocation_and_tasks_permission_checked_each_export(export_app, monkeypatch):
    client, _, actor = export_app
    plan, _ = create(client, role='finance')
    actor['roles'] = ['finance']
    assert client.get(url(plan)).status_code == 200
    original = security.PERMISSIONS['finance']
    monkeypatch.setitem(security.PERMISSIONS, 'finance', original - {'finance.read'})
    assert client.get(url(plan)).status_code == 403
    monkeypatch.setitem(security.PERMISSIONS, 'finance', original - {'tasks.read'})
    assert client.get(url(plan)).status_code == 403


def test_stale_sources_keep_frozen_actions_and_preserve_explicit_manual_verdict(export_app):
    client, engine, actor = export_app
    plan, _ = create(client)
    actor['roles'] = ['buyer']
    attest(client, plan, verdict='pass', observation='Проверено вручную')
    current = client.get(url(plan)); assert current.status_code == 200
    with Session(engine) as db:
        head = db.get(ProcessMap, plan['map_id']); head.version += 1; head.title = 'Изменённый текущий заголовок'; db.commit()
    response = client.get(url(plan))
    assert response.status_code == 200 and 'source_current=false' in response.text
    assert '| Основания устарели | 1 |' in response.text and '| Нет свидетельства | 4 |' in response.text
    assert 'сохранённый ручной результат: Пройдено вручную' in response.text
    assert 'Ручные сценарии' in response.text and 'Изменённый текущий заголовок' not in response.text
    assert current.content != response.content


def test_corrections_export_full_chain_without_invented_acceptance(export_app):
    client, _, actor = export_app
    plan, _ = create(client); actor['roles'] = ['buyer']
    first = attest(client, plan, verdict='fail', observation='Первое наблюдение')
    attest(client, plan, expected_sequence=1, verdict='pass', observation='Исправленное наблюдение')
    response = client.get(url(plan))
    assert response.status_code == 200
    assert 'запись 1' in response.text and 'запись 2' in response.text
    assert 'Первое наблюдение' in response.text and 'Исправленное наблюдение' in response.text
    assert first['evidence_fingerprint'] in response.text and '| Пройдено вручную | 1 |' in response.text
    assert 'company_accepted=false' in response.text


def test_all_untrusted_text_is_literal_not_html_links_images_headers(export_app):
    client, _, actor = export_app
    hostile = '![img](https://evil.test) | <script>x</script> `code` # forged header'
    cases = [{'case_id': 'case'+str(index), 'node_id': 'step', 'action': hostile,
              'expected_outcome': hostile, 'source_note': hostile, 'prompt_source_ref': hostile} for index in range(5)]
    plan, _ = create(client, title='Название X-Fake: injected', source_note=hostile, scenarios=cases)
    actor['roles'] = ['buyer']; attest(client, plan, observation=hostile, source_note=hostile)
    response = client.get(url(plan)); assert response.status_code == 200
    assert '<script>' not in response.text and '![img](' not in response.text and '\n# forged' not in response.text
    assert '&lt;script&gt;' in response.text and 'https&#58;' in response.text and '\\|' in response.text
    assert 'injected' not in response.headers['content-disposition'] and '\r' not in response.headers['content-disposition']


@pytest.mark.parametrize('target', ['plan_hash','evidence_hash','evidence_chain'])
def test_corrupt_snapshot_or_chain_never_exports_partial_unverified_notes(export_app, target):
    client, engine, actor = export_app
    plan, _ = create(client); actor['roles'] = ['buyer']; evidence = attest(client, plan)
    with Session(engine) as db:
        if target == 'plan_hash':
            db.execute(update(ProcessUATPlan).where(ProcessUATPlan.id == plan['id']).values(plan_fingerprint='f'*64))
        elif target == 'evidence_hash':
            db.execute(update(ProcessUATEvidence).where(ProcessUATEvidence.id == evidence['id']).values(evidence_fingerprint='f'*64))
        else:
            snapshot = dict(evidence['evidence']); snapshot['sequence'] = 2; snapshot['previous_fingerprint'] = 'a'*64
            db.execute(update(ProcessUATEvidence).where(ProcessUATEvidence.id == evidence['id']).values(snapshot=snapshot))
        db.commit()
    response = client.get(url(plan))
    assert response.status_code == 422 and 'Проверка не выполнялась' not in response.text


def test_more_than1000_chain_rejected_not_truncated(export_app):
    client, engine, actor = export_app
    plan, _ = create(client); actor['roles'] = ['buyer']; evidence = attest(client, plan)
    with Session(engine) as db:
        for index in range(2,1002):
            db.add(ProcessUATEvidence(id=str(uuid4()), tenant_id='one', plan_id=plan['id'],case_id='case0',sequence=index,
                verdict='not_checked',snapshot=evidence['evidence'],evidence_fingerprint=evidence['evidence_fingerprint'],
                idempotency_key=str(uuid4()),payload_hash='a'*64,actor='ACTOR_PRIVATE_SUBJECT'))
        db.commit()
    response = client.get(url(plan))
    assert response.status_code == 422 and '1000' in response.text and 'частичная' in response.text


def test_utf8_limit_is_exact_bytes_no_silent_truncation(export_app, monkeypatch):
    client, _, actor = export_app
    plan, _ = create(client); actor['roles'] = ['buyer']
    first = client.get(url(plan)); assert first.status_code == 200
    monkeypatch.setattr(service, 'MAX_BYTES', len(first.content))
    assert client.get(url(plan)).content == first.content
    monkeypatch.setattr(service, 'MAX_BYTES', len(first.content)-1)
    response = client.get(url(plan))
    assert response.status_code == 422 and 'частичная' in response.text
