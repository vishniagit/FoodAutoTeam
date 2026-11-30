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


def next_body(**changes):
    return {'version': 1, 'source_note': 'Ручная связь тестового шага', 'lane_roles': {'lane': 'product_manager'},
            'mappings': [{'node_id': 'step', 'task_type_code': 'sample_evaluation', 'prompt_family_id': 'own-prompt'}],
            'idempotency_key': 'second-key', **changes}


def test_unsupported_constructs_explicit_and_structure_bounds():
    normalized, _ = parse_xml(XML.replace('b:userTask', 'b:serviceTask'))
    assert {'code': 'unsupported_element', 'id': 'step', 'kind': 'serviceTask'} in normalized['issues']
    with pytest.raises(ValueError, match='2 МиБ'):
        parse_xml(XML + 'я' * (1024 * 1024))
    with pytest.raises(ValueError, match='текста'):
        parse_xml(XML.replace('<b:startEvent id="start"/>', '<b:documentation>' + 'a' * 120001 + '</b:documentation>'))
    with pytest.raises(ValueError, match='узлов'):
        parse_xml(XML.replace('<b:startEvent id="start"/>', ''.join(f'<b:task id="n{i}"/>' for i in range(1001))))
