import hashlib
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base, Audit, Task
from apps.api.process_map_models import ProcessMap, ProcessMapVersion
from apps.api.prompt_models import PromptFamily
from apps.api.domains import process_maps
from apps.api.security import actor
from apps.api.services.process_maps import MODEL, parse_xml

XML = f'''<?xml version="1.0" encoding="UTF-8"?>
<b:definitions xmlns:b="{MODEL}" xmlns:di="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC">
<b:process id="process" name="Тестовая карта, не процесс компании" isExecutable="true">
<b:laneSet id="lanes"><b:lane id="lane" name="Произвольная дорожка"><b:flowNodeRef>step</b:flowNodeRef></b:lane></b:laneSet>
<b:startEvent id="start"/><b:userTask id="step" name="Проверить пример"/><b:endEvent id="end"/>
<b:sequenceFlow id="edge1" sourceRef="start" targetRef="step"/><b:sequenceFlow id="edge2" sourceRef="step" targetRef="end"/>
</b:process><di:BPMNDiagram id="diagram"><di:BPMNPlane id="plane" bpmnElement="process"><di:BPMNShape id="shape" bpmnElement="step"><dc:Bounds x="0" y="0" width="50" height="20"/></di:BPMNShape></di:BPMNPlane></di:BPMNDiagram></b:definitions>'''


@pytest.fixture
def maps_api():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(PromptFamily(id='own-prompt', tenant_id='one', code='own', task_code='review_tagging', data_class='internal', title='Свой шаблон'))
        db.add(PromptFamily(id='foreign-prompt', tenant_id='two', code='foreign', task_code='review_tagging', data_class='internal', title='Чужой шаблон'))
        db.commit()
    app = FastAPI(); app.state.engine = engine; app.include_router(process_maps.router)
    user = {'id': 'head', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, engine, user
    engine.dispose()


def body(**changes):
    return {'title': 'Тестовая карта', 'source_note': 'Synthetic XML fixture', 'xml': XML,
            'lane_roles': {}, 'mappings': [], 'idempotency_key': 'initial-key', **changes}


def created(client, **changes):
    response = client.post('/process-maps', json=body(**changes))
    assert response.status_code == 201, response.text
    return response.json()


def next_body(**changes):
    return {'version': 1, 'source_note': 'Ручная связь тестового шага', 'lane_roles': {'lane': 'product_manager'},
            'mappings': [{'node_id': 'step', 'task_type_code': 'sample_evaluation', 'prompt_family_id': 'own-prompt'}],
            'idempotency_key': 'second-key', **changes}


def test_draft_source_hash_standard_diagram_and_no_automatic_execution(maps_api):
    client, engine, _ = maps_api; result = created(client); version = result['version']
    assert version['status'] == 'draft' and not version['executable'] and not version['company_accepted']
    assert version['source_sha256'] == hashlib.sha256(XML.encode()).hexdigest()
    assert version['lane_roles'] == {}  # Name does not infer company responsibilities.
    assert {issue['code'] for issue in version['normalized']['issues']} == {'lane_role_unmapped', 'task_type_unmapped'}
    source = client.get(f"/process-maps/{result['map']['id']}/versions/1")
    assert source.headers['cache-control'] == 'no-store' and source.json()['source_xml'] == XML
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 0
        assert db.scalar(select(func.count()).select_from(Audit)) == 1


def test_append_cas_frozen_catalog_prompt_snapshot_idempotency_and_diff(maps_api):
    client, engine, _ = maps_api; parent = created(client)['map']; url = f"/process-maps/{parent['id']}/versions"
    payload = next_body(xml=XML.replace('Проверить пример', 'Изменённое название'))
    response = client.post(url, json=payload); assert response.status_code == 200, response.text
    result = response.json(); assert result['map']['version'] == 2 and result['version']['number'] == 2
    mapping = result['version']['mappings'][0]
    assert mapping['catalog_snapshot']['code'] == 'sample_evaluation' and len(mapping['catalog_hash']) == 64
    assert mapping['prompt_snapshot']['id'] == 'own-prompt'
    assert client.post(url, json=payload).json()['unchanged'] is True
    assert client.post(url, json={**payload, 'source_note': 'Другой источник'}).status_code == 409
    assert client.post(url, json=next_body(idempotency_key='stale-key')).status_code == 409
    diff = client.get(f"/process-maps/{parent['id']}/diff?before=1&after=2").json()
    assert diff['structure']['nodes']['changed'] == ['step'] and diff['lane_roles_changed'] and diff['mappings_changed']
    with Session(engine) as db:
        family = db.get(PromptFamily, 'own-prompt'); family.title = 'Изменённый шаблон'; db.commit()
    assert client.get(f"/process-maps/{parent['id']}/versions/2").json()['mappings'][0]['prompt_snapshot']['title'] == 'Свой шаблон'


@pytest.mark.parametrize('xml', [
    '<!DOCTYPE x [<!ENTITY secret SYSTEM "file:///secret">]>' + XML,
    '<!DOCTYPE definitions SYSTEM "https://private.test/schema">' + XML,
    XML.replace('<b:userTask id="step" name="Проверить пример"/>', '<b:scriptTask id="step"><b:script>danger()</b:script></b:scriptTask>'),
    XML.replace('<b:startEvent id="start"/>', '<html xmlns="http://www.w3.org/1999/xhtml"/>'),
    XML.replace('<b:startEvent id="start"/>', '<b:extensionElements/>'),
    XML.replace(MODEL, 'https://wrong.namespace'),
    '<?xml-stylesheet href="https://private.test/style"?>' + XML,
])
def test_unsafe_xml_rejected_before_any_persistence(maps_api, xml):
    client, engine, _ = maps_api
    assert client.post('/process-maps', json=body(xml=xml)).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ProcessMap)) == 0
        assert db.scalar(select(func.count()).select_from(ProcessMapVersion)) == 0
        assert db.scalar(select(func.count()).select_from(Audit)) == 0


@pytest.mark.parametrize('xml', [
    XML.replace('id="end"', 'id="start"'),
    XML.replace('targetRef="end"', 'targetRef="missing"'),
    XML.replace('</b:process>', '</b:process><b:process id="other"><b:task id="foreign"/></b:process>').replace('targetRef="end"', 'targetRef="foreign"'),
    XML.replace('<b:flowNodeRef>step</b:flowNodeRef>', '<b:flowNodeRef>missing</b:flowNodeRef>'),
])
def test_duplicate_ids_and_invalid_reference_boundaries(maps_api, xml):
    client, _, _ = maps_api
    assert client.post('/process-maps', json=body(xml=xml)).status_code == 422


def test_unsupported_constructs_explicit_and_structure_bounds():
    normalized, _ = parse_xml(XML.replace('b:userTask', 'b:serviceTask'))
    assert {'code': 'unsupported_element', 'id': 'step', 'kind': 'serviceTask'} in normalized['issues']
    with pytest.raises(ValueError, match='2 МиБ'):
        parse_xml(XML + 'я' * (1024 * 1024))
    with pytest.raises(ValueError, match='текста'):
        parse_xml(XML.replace('<b:startEvent id="start"/>', '<b:documentation>' + 'a' * 120001 + '</b:documentation>'))
    with pytest.raises(ValueError, match='узлов'):
        parse_xml(XML.replace('<b:startEvent id="start"/>', ''.join(f'<b:task id="n{i}"/>' for i in range(1001))))


def test_tenant_parent_acl_and_foreign_prompt_mapping(maps_api):
    client, _, user = maps_api; parent = created(client)['map']; url = f"/process-maps/{parent['id']}"
    assert client.post(url + '/versions', json=next_body(mappings=[{'node_id': 'step', 'task_type_code': 'sample_evaluation', 'prompt_family_id': 'foreign-prompt'}])).status_code == 404
    user['tenant_id'] = 'two'
    assert client.get('/process-maps').json()['items'] == []
    assert client.get(url).status_code == 404
    assert client.get(url + '/versions/1').status_code == 404
    assert client.get(url + '/diff?before=1&after=1').status_code == 404
    assert client.post(url + '/versions', json=next_body()).status_code == 404
    user['tenant_id'] = 'one'; user['roles'] = ['viewer']
    assert client.get(url).status_code == 200
    assert client.post('/process-maps', json=body(idempotency_key='viewer-key')).status_code == 403


@pytest.mark.parametrize('changes', [
    {'lane_roles': {'missing': 'head'}}, {'lane_roles': {'lane': 'invented'}},
    {'mappings': [{'node_id': 'step', 'task_type_code': 'invented'}]},
    {'mappings': [{'node_id': 'end', 'task_type_code': 'sample_evaluation'}]},
    {'mappings': [{'node_id': 'step', 'task_type_code': 'sample_evaluation'}] * 2},
    {'version': True}, {'version': 1.0},
])
def test_explicit_mapping_and_strict_cas_inputs(maps_api, changes):
    client, _, _ = maps_api; parent = created(client)['map']
    assert client.post(f"/process-maps/{parent['id']}/versions", json=next_body(**changes)).status_code == 422


def test_audit_failure_rolls_back_append_and_head(maps_api, monkeypatch):
    client, engine, _ = maps_api; parent = created(client)['map']
    def fail(*_args):
        raise RuntimeError('Synthetic audit storage failure')
    monkeypatch.setattr(process_maps, 'log', fail)
    assert client.post(f"/process-maps/{parent['id']}/versions", json=next_body()).status_code == 500
    with Session(engine) as db:
        assert db.get(ProcessMap, parent['id']).version == 1
        assert db.scalar(select(func.count()).select_from(ProcessMapVersion)) == 1
        assert db.scalar(select(func.count()).select_from(Audit)) == 1


def test_orm_versions_cannot_be_modified_or_deleted(maps_api):
    client, engine, _ = maps_api; parent = created(client)['map']
    with Session(engine) as db:
        row = db.scalar(select(ProcessMapVersion).where(ProcessMapVersion.map_id == parent['id']))
        row.source_note = 'Изменение задним числом'
        with pytest.raises(ValueError, match='неизменяема'):
            db.commit()
        db.rollback(); db.delete(row)
        with pytest.raises(ValueError, match='неизменяема'):
            db.commit()
        db.rollback()
