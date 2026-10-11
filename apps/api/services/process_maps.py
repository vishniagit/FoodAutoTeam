"""Bounded descriptive BPMN subset; never an execution engine or XSD validator.

Model namespace: OMG BPMN 2.0.2, https://www.omg.org/spec/BPMN/2.0.2/PDF.
Diagram namespaces are allowed but geometry is not interpreted.
"""
import hashlib
import json
import re
from xml.etree import ElementTree as ET

MODEL = 'http://www.omg.org/spec/BPMN/20100524/MODEL'
DIAGRAM = {'http://www.omg.org/spec/BPMN/20100524/DI',
           'http://www.omg.org/spec/DD/20100524/DI', 'http://www.omg.org/spec/DD/20100524/DC'}
MAX_BYTES = 2 * 1024 * 1024
NODES = {'task', 'userTask', 'manualTask', 'serviceTask', 'sendTask', 'receiveTask',
         'businessRuleTask', 'scriptTask', 'callActivity', 'subProcess', 'startEvent',
         'endEvent', 'intermediateCatchEvent', 'intermediateThrowEvent', 'boundaryEvent',
         'exclusiveGateway', 'inclusiveGateway', 'parallelGateway', 'eventBasedGateway', 'complexGateway'}
SUPPORTED = {'task', 'userTask', 'manualTask', 'startEvent', 'endEvent', 'exclusiveGateway', 'parallelGateway'}
STRUCTURE = {'definitions', 'process', 'laneSet', 'lane', 'flowNodeRef', 'sequenceFlow',
             'incoming', 'outgoing', 'documentation'}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def parse_xml(source):
    try:
        data = source.encode('utf-8')
    except UnicodeError:
        raise ValueError('Источник должен быть корректным UTF-8') from None
    if len(data) > MAX_BYTES:
        raise ValueError('XML превышает 2 МиБ UTF-8')
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', source, re.I) or '\x00' in source:
        raise ValueError('DOCTYPE, ENTITY и нулевые байты запрещены')
    if re.search(r'<\?(?!xml\s)', source, re.I):
        raise ValueError('Processing instructions запрещены')
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ValueError('Некорректный XML') from None
    if root.tag != f'{{{MODEL}}}definitions':
        raise ValueError('Нужен definitions в стандартном BPMN MODEL namespace')
    normalized = {'processes': [], 'nodes': [], 'edges': [], 'lanes': [], 'issues': []}
    identities = set()
    stack = [(root, None, None, 0)]
    count = text_size = 0
    while stack:
        element, process_id, scope_id, depth = stack.pop()
        count += 1
        if count > 6000 or depth > 64:
            raise ValueError('Превышен предел элементов или глубины XML')
        text_size += len(element.text or '') + len(element.tail or '')
        if text_size > 120000:
            raise ValueError('Превышен предел текста XML')
        if not element.tag.startswith('{'):
            raise ValueError('Элементы без namespace не поддерживаются')
        namespace, kind = element.tag[1:].split('}', 1)
        if namespace not in {MODEL, *DIAGRAM}:
            raise ValueError('Пользовательские XML namespaces/HTML/extensions запрещены')
        if len(element.attrib) > 30 or any(len(value) > 4000 for value in element.attrib.values()):
            raise ValueError('Слишком большой набор атрибутов')
        for attribute in element.attrib:
            if attribute.startswith('{') and not attribute.startswith('{http://www.w3.org/2001/XMLSchema-instance}'):
                raise ValueError('Пользовательские XML attributes запрещены')
        identity = element.get('id')
        if identity:
            if len(identity) > 120 or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.:-]*', identity):
                raise ValueError('Неподдерживаемый ID элемента')
            if identity in identities:
                raise ValueError('Повторяющийся ID элемента')
            identities.add(identity)
        if namespace in DIAGRAM:
            for child in reversed(list(element)):
                stack.append((child, process_id, scope_id, depth + 1))
            continue
        if kind in {'script', 'extensionElements', 'import'}:
            raise ValueError('Скрипты, extensions и внешние imports запрещены')
        name = element.get('name', '')
        if len(name) > 200:
            raise ValueError('Название элемента превышает 200 символов')
        if kind == 'process':
            if not identity or process_id is not None:
                raise ValueError('Процессу нужен уникальный ID и верхний уровень')
            process_id = scope_id = identity
            normalized['processes'].append({'id': identity, 'name': name})
        elif kind in NODES:
            if not identity or process_id is None:
                raise ValueError('Узел должен иметь ID и принадлежать процессу')
            normalized['nodes'].append({'id': identity, 'name': name, 'kind': kind,
                                        'process_id': process_id, 'scope_id': scope_id})
        elif kind == 'sequenceFlow':
            if not identity or process_id is None:
                raise ValueError('Потоку нужен ID и процесс')
            normalized['edges'].append({'id': identity, 'name': name, 'process_id': process_id,
                                        'scope_id': scope_id, 'source': element.get('sourceRef'), 'target': element.get('targetRef')})
        elif kind == 'lane':
            if not identity or process_id is None:
                raise ValueError('Дорожке нужен ID и процесс')
            normalized['lanes'].append({'id': identity, 'name': name, 'process_id': process_id,
                'node_ids': [(child.text or '').strip() for child in element if child.tag == f'{{{MODEL}}}flowNodeRef']})
        if kind not in STRUCTURE | SUPPORTED:
            normalized['issues'].append({'code': 'unsupported_element', 'id': identity, 'kind': kind})
        if kind == 'subProcess':
            scope_id = identity
        if len(normalized['nodes']) > 1000 or len(normalized['edges']) > 2000 or len(normalized['lanes']) > 200:
            raise ValueError('Превышен предел узлов, потоков или дорожек')
        for child in reversed(list(element)):
            stack.append((child, process_id, scope_id, depth + 1))
    if not normalized['processes']:
        raise ValueError('В XML нет процессов')
    nodes = {node['id']: node for node in normalized['nodes']}
    for edge in normalized['edges']:
        for endpoint in ('source', 'target'):
            node = nodes.get(edge[endpoint])
            if not node or node['process_id'] != edge['process_id'] or node['scope_id'] != edge['scope_id']:
                raise ValueError('Поток ссылается на отсутствующий узел или другой процесс/подпроцесс')
    for lane in normalized['lanes']:
        if len(set(lane['node_ids'])) != len(lane['node_ids']):
            raise ValueError('Повторяющаяся ссылка дорожки')
        for identity in lane['node_ids']:
            if identity not in nodes or nodes[identity]['process_id'] != lane['process_id']:
                raise ValueError('Дорожка ссылается на отсутствующий узел или другой процесс')
    for collection in ('processes', 'nodes', 'edges', 'lanes'):
        normalized[collection].sort(key=lambda item: item['id'])
    return normalized, hashlib.sha256(data).hexdigest()


def diff_versions(before, after):
    result = {}
    for key in ('processes', 'nodes', 'edges', 'lanes'):
        old = {item['id']: item for item in before[key]}
        new = {item['id']: item for item in after[key]}
        result[key] = {'added': sorted(new.keys() - old.keys()), 'removed': sorted(old.keys() - new.keys()),
                       'changed': sorted(identity for identity in new.keys() & old.keys() if new[identity] != old[identity])}
    return result
