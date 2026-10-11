"""Read-only descriptive drafts from immutable BPMN import snapshots."""
import hashlib
import html
import json
import re

from .pagination import utc

MAX_BYTES = 2 * 1024 * 1024
LIMITS = {'nodes': 1000, 'edges': 2000, 'lanes': 200, 'processes': 1000, 'issues': 6000}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def text(value, maximum=200):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError('Некорректное поле сохранённой версии процесса')
    return value


def build_document(version):
    """Never reads current catalog/prompt/title or interprets imported prose."""
    try:
        raw = {'normalized': version.normalized, 'lane_roles': version.lane_roles, 'mappings': version.mappings}
        if len(encoded(raw)) > MAX_BYTES:
            raise ValueError('Превышен размер снимка процесса')
        structure = version.normalized
        for key, maximum in LIMITS.items():
            items = structure.get(key)
            if not isinstance(items, list) or len(items) > maximum or any(not isinstance(item, dict) for item in items):
                raise ValueError('Превышен предел структуры процесса')
        if not isinstance(version.lane_roles, dict) or len(version.lane_roles) > 200:
            raise ValueError('Некорректные назначения дорожек')
        if not isinstance(version.mappings, list) or len(version.mappings) > 1000:
            raise ValueError('Превышен предел связей задач')
        mappings = {}
        for entry in version.mappings:
            identity = text(entry['node_id'], 120)
            if identity in mappings:
                raise ValueError('Повторяющаяся связь задачи')
            mappings[identity] = entry
        lanes = []
        for lane in structure['lanes']:
            members = lane['node_ids']
            if not isinstance(members, list) or len(members) > 1000:
                raise ValueError('Превышен предел ссылок дорожки')
            identity = text(lane['id'], 120)
            assigned = version.lane_roles.get(identity)
            lanes.append({'id': identity, 'name': text(lane['name']), 'process_id': text(lane['process_id'], 120),
                'node_ids': [text(item, 120) for item in members], 'explicit_role': text(assigned, 40) if assigned else None})
        rows = []
        for node in sorted(structure['nodes'], key=lambda item: item['id']):
            identity = text(node['id'], 120)
            member_lanes = [lane for lane in lanes if identity in lane['node_ids']]
            responsible = sorted({lane['explicit_role'] for lane in member_lanes if lane['explicit_role']})
            mapping = mappings.get(identity)
            prompt = mapping.get('prompt_snapshot') if mapping else None
            if prompt and (type(prompt.get('version')) is not int or prompt['version'] < 1):
                raise ValueError('Некорректная сохранённая версия семейства промпта')
            rows.append({'node_id': identity, 'name': text(node['name']), 'kind': text(node['kind'], 80),
                'process_id': text(node['process_id'], 120), 'scope_id': text(node['scope_id'], 120),
                'lanes': [{'id': lane['id'], 'name': lane['name']} for lane in member_lanes],
                'raci': {'R': responsible, 'A': [], 'C': [], 'I': [],
                    'responsible_missing_reason': None if responsible else 'no_explicit_lane_role',
                    'other_assignments_missing_reason': 'not_recorded_in_source_snapshot'},
                'task_type_code': text(mapping['task_type_code'], 80) if mapping else None,
                'catalog_snapshot_hash': text(mapping['catalog_hash'], 64) if mapping else None,
                'prompt_family_id': text(prompt['id'], 100) if prompt else None,
                'prompt_family_version': prompt['version'] if prompt else None,
                'immutable_prompt_version_id': None})
        flows = [{key: text(edge[key], 200 if key == 'name' else 120) for key in ('id', 'name', 'process_id', 'scope_id', 'source', 'target')}
            for edge in sorted(structure['edges'], key=lambda item: item['id'])]
        issues = [{key: text(issue[key], 120) if issue[key] is not None else None
            for key in ('code', 'id', 'kind') if key in issue} for issue in structure['issues']]
        result = {'map_id': version.map_id, 'version_id': version.id, 'number': version.number,
            'source_sha256': version.source_sha256, 'created_at': utc(version.created_at).isoformat(),
            'status': 'draft', 'executable': False, 'company_accepted': False,
            'processes': [{key: text(item[key], 120 if key == 'id' else 200) for key in ('id', 'name')}
                for item in structure['processes']], 'lanes': lanes, 'traceability': rows, 'flows': flows, 'issues': issues,
            'limits': dict(LIMITS), 'limitations': {
                'responsibility': 'R_from_explicit_frozen_lane_mapping_only', 'accountability_consulted_informed': 'not_assigned',
                'prompt_reference': 'frozen_family_id_and_family_version_not_immutable_prompt_version',
                'gateway_conditions': 'not_interpreted', 'escalations': 'not_inferred',
                'source_text': 'untrusted_labels_not_operating_instructions', 'uat': 'not_company_accepted'}}
        result['document_hash'] = hashlib.sha256(encoded(result)).hexdigest()
        if len(encoded(result)) > MAX_BYTES:
            raise ValueError('Документ превышает 2 МиБ')
        return result
    except (KeyError, TypeError, UnicodeError, AttributeError) as error:
        raise ValueError('Некорректный снимок процесса; повторите проверку исходной версии') from error


def escape(value):
    """One literal Markdown table cell; never HTML, links or source new lines."""
    value = re.sub(r'[\x00-\x20\x7f]+', ' ', str(value)).strip()
    value = re.sub(r'([\\`*_{}\[\]()#!|~])', r'\\\1', value)
    return html.escape(value, quote=True).replace(':', '&#58;')


def markdown(document):
    lines = ['# Черновик описания процесса', '',
        'Описательный снимок. Не принят компанией и не является исполняемым регламентом.', '',
        f"Версия: {escape(document['number'])}; ID: {escape(document['version_id'])}.",
        f"SHA256 XML: {escape(document['source_sha256'])}.",
        f"SHA256 документа: {escape(document['document_hash'])}.", '',
        'R берётся только из явного сохранённого назначения дорожки. A/C/I не назначены.',
        'Условия шлюзов и эскалации не интерпретируются. Названия ниже — исходные данные.', '',
        '| Шаг | Название | Тип | Дорожки | R | A | C | I | Тип задачи | Семейство промпта / версия |',
        '|---|---|---|---|---|---|---|---|---|---|']
    for row in document['traceability']:
        values = [row['node_id'], row['name'], row['kind'], ', '.join(lane['name'] for lane in row['lanes']),
            ', '.join(row['raci']['R']) or 'Не назначен', 'Не назначен', 'Не назначен', 'Не назначен',
            row['task_type_code'] or 'Нет связи',
            f"{row['prompt_family_id']} / {row['prompt_family_version']}" if row['prompt_family_id'] else 'Нет связи']
        lines.append('| '+' | '.join(escape(value) for value in values)+' |')
    lines.extend(['', '## Сохранённые потоки', '', '| ID | Из | В | Исходное название |', '|---|---|---|---|'])
    for flow in document['flows']:
        lines.append('| '+' | '.join(escape(flow[key]) for key in ('id', 'source', 'target', 'name'))+' |')
    lines.extend(['', '## Замечания снимка', ''])
    lines.extend('- '+escape(json.dumps(issue, ensure_ascii=False, sort_keys=True)) for issue in document['issues'])
    if not document['issues']:
        lines.append('Замечания parser отсутствуют; это не подтверждение полноты процесса или приёмки.')
    result = ('\n'.join(lines)+'\n').encode('utf-8')
    if len(result) > MAX_BYTES:
        raise ValueError('Markdown превышает 2 МиБ')
    return result
