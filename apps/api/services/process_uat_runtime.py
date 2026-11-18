"""Manual attestation with exact current-source binding, never approval execution."""
from ..security import effective_roles
from datetime import datetime
from uuid import uuid4
import json

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import load_only

from ..models import now
from ..process_map_models import ProcessMap, ProcessMapVersion
from ..process_uat_models import ProcessUATPlan, ProcessUATEvidence
from ..prompt_models import PromptFamily, PromptVersion
from ..security import permissions
from ..domains.task_types import CATALOG
from .audit import log
from .pagination import utc
from .process_maps import digest
from . import process_uat as pure

MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_CHAIN = 1000


def allowed(user, permission):
    if permission not in permissions(user): raise HTTPException(403, 'Недостаточно прав')


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def can_read_role(user, role):
    return (manager(user) or role in effective_roles(user)) and (role != 'finance' or 'finance.read' in permissions(user))


def read_role(user, role):
    allowed(user, 'tasks.read')
    if not can_read_role(user, role): raise HTTPException(403, 'Нет доступа к доказательствам этой роли')


def write_start(db):
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE process_maps SET id=id WHERE 0=1'))


def map_head(db, user, identity, lock=False):
    query = select(ProcessMap).options(load_only(ProcessMap.id, ProcessMap.tenant_id, ProcessMap.title,
        ProcessMap.version, ProcessMap.current_version, raiseload=True)).where(ProcessMap.tenant_id == user['tenant_id'], ProcessMap.id == identity)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None: raise HTTPException(404, 'Карта не найдена')
    return row


def version_row(db, user, head, number):
    row = db.scalar(select(ProcessMapVersion).options(load_only(ProcessMapVersion.id, ProcessMapVersion.number,
        ProcessMapVersion.source_sha256, ProcessMapVersion.normalized, ProcessMapVersion.lane_roles,
        ProcessMapVersion.mappings, raiseload=True)).where(ProcessMapVersion.tenant_id == user['tenant_id'],
            ProcessMapVersion.map_id == head.id, ProcessMapVersion.number == number))
    if row is None: raise HTTPException(404, 'Версия карты не найдена')
    return row


def bounded(value):
    if len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()) > MAX_SOURCE_BYTES:
        raise HTTPException(422, 'Снимок источников превышает 2 МиБ; сократите карту или сценарии')


def structural_source(version):
    data = version.normalized
    if not isinstance(data, dict) or not isinstance(data.get('nodes'), list) or not isinstance(data.get('lanes'), list) or not isinstance(version.mappings, list) or not isinstance(version.lane_roles, dict):
        raise HTTPException(422, 'Некорректная сохранённая структура карты; импортируйте новую версию')
    if len(data['nodes']) > 500 or len(data['lanes']) > 200 or len(version.mappings) > 500:
        raise HTTPException(422, 'Карта превышает предел UAT: 500 узлов, 200 дорожек, 500 связей')
    bounded({'nodes': data['nodes'], 'lanes': data['lanes'], 'roles': version.lane_roles, 'mappings': version.mappings})
    try:
        nodes = {row['id']: pure.Node(row['id'], row['kind'], row['process_id']) for row in data['nodes']}
        if len(nodes) != len(data['nodes']): raise ValueError('Duplicate node')
        lane_ids = set()
        for lane in data['lanes']:
            pure._identity(lane['id'])
            if lane['id'] in lane_ids or not isinstance(lane['node_ids'], list) or len(lane['node_ids']) > 500:
                raise ValueError('Malformed lane')
            lane_ids.add(lane['id'])
            if any(key not in nodes or nodes[key].process_id != lane['process_id'] for key in lane['node_ids']):
                raise ValueError('Invalid lane reference')
        for mapping in version.mappings:
            if mapping['node_id'] not in nodes or not isinstance(mapping['task_type_code'], str): raise ValueError('Invalid mapping')
            if mapping.get('prompt_family_id') is not None and not isinstance(mapping['prompt_family_id'], str): raise ValueError('Invalid prompt reference')
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, 'Некорректная сохранённая структура карты; импортируйте новую версию') from None
    return data


def frozen_source(db, user, head, version, prompt_refs, *, lock=False):
    data = structural_source(version)
    mapped = {row['node_id']: row for row in version.mappings}
    if set(prompt_refs) - set(mapped): raise HTTPException(422, 'Шаг не связан с реализацией задачи')
    families = sorted({mapped[node].get('prompt_family_id') for node in prompt_refs if mapped[node].get('prompt_family_id')})
    family_rows = {}
    if families:
        query = select(PromptFamily).options(load_only(PromptFamily.id, PromptFamily.code, PromptFamily.task_code,
            PromptFamily.version, PromptFamily.latest_revision, PromptFamily.active_version_id, raiseload=True)).where(
                PromptFamily.tenant_id == user['tenant_id'], PromptFamily.id.in_(families)).order_by(PromptFamily.id)
        rows = db.scalars(query.with_for_update().execution_options(populate_existing=True) if lock else query).all()
        if len(rows) != len(families): raise HTTPException(409, 'Семейство промпта недоступно в организации')
        family_rows = {row.id: row for row in rows}
    active_ids = {row.active_version_id for row in family_rows.values() if row.active_version_id}
    active_rows = db.execute(select(PromptVersion.id, PromptVersion.family_id, PromptVersion.revision, PromptVersion.prompt_hash).where(
        PromptVersion.tenant_id == user['tenant_id'], PromptVersion.id.in_(active_ids))).all() if active_ids else []
    active = {row.id: row for row in active_rows}
    bindings = {'map_id': head.id, 'map_head_version': head.version, 'current_number': head.current_version,
                'version_id': version.id, 'number': version.number, 'source_sha256': version.source_sha256,
                'lane_roles_hash': digest(version.lane_roles), 'catalog': {}, 'prompts': {}}
    mappings = []
    for node, ref in sorted(prompt_refs.items()):
        original = mapped[node]
        spec = CATALOG.get(original['task_type_code'])
        if spec is None or digest(spec) != original.get('catalog_hash'):
            raise HTTPException(409, 'Каталог типов задач изменился; импортируйте актуальную версию карты')
        bindings['catalog'][original['task_type_code']] = digest(spec)
        family_id = original.get('prompt_family_id')
        if family_id:
            family = family_rows[family_id]
            imported = original.get('prompt_snapshot') or {}
            if imported.get('version') != family.version:
                raise HTTPException(409, 'Связанный промпт изменился; обновите версию карты')
            active_version = active.get(family.active_version_id)
            if family.active_version_id and (active_version is None or active_version.family_id != family.id):
                raise HTTPException(409, 'Активная версия промпта недоступна')
            family_value = {'id': family.id, 'code': family.code, 'task_code': family.task_code, 'version': family.version,
                'latest_revision': family.latest_revision, 'active_version_id': family.active_version_id,
                'active_revision': active_version.revision if active_version else None,
                'active_prompt_hash': active_version.prompt_hash if active_version else None}
            bindings['prompts'][family.id] = family_value
            prompt = pure.PromptSource(ref, family.id, family.version, digest(family_value))
        else:
            prompt = pure.PromptSource(ref)
        mappings.append(pure.Mapping(node, original['task_type_code'], digest(spec), prompt))
    # Freeze structural nodes without names/description/XML or other roles'
    # prompt sources. Unmapped lanes cannot satisfy any selected scenario.
    nodes = tuple(pure.Node(row['id'], row['kind'], row['process_id']) for row in data.get('nodes', []))
    lanes = tuple(pure.Lane(row['id'], row['process_id'], version.lane_roles[row['id']], tuple(row['node_ids']))
                  for row in data.get('lanes', []) if row['id'] in version.lane_roles and version.lane_roles[row['id']] in pure.ROLES)
    return pure.FrozenMap(head.id, version.id, version.number, version.source_sha256, nodes, lanes, tuple(mappings)), bindings


def restore_plan(value):
    source = value['source']
    nodes = tuple(pure.Node(**row) for row in source['nodes'])
    lanes = tuple(pure.Lane(row['id'], row['process_id'], row['role'], tuple(row['node_ids'])) for row in source['lanes'])
    mappings = tuple(pure.Mapping(row['node_id'], row['task_type_code'], row['catalog_hash'], pure.PromptSource(**row['prompt'])) for row in source['mappings'])
    frozen = pure.FrozenMap(source['map_id'], source['version_id'], source['number'], source['source_sha256'], nodes, lanes, mappings)
    return pure.Plan(value['role'], frozen, tuple(pure.Scenario(**row) for row in value['scenarios']))


def restore_evidence(value):
    fields = {key: value[key] for key in pure.Evidence.__dataclass_fields__}
    fields['observed_at'] = datetime.fromisoformat(fields['observed_at'])
    return pure.Evidence(**fields)


def refs(plan):
    return {row.node_id: row.prompt.source_ref for row in plan.source.mappings}


def current(db, user, row, *, lock=False, head=None):
    head = head or map_head(db, user, row.map_id, lock)
    if head.version != row.map_head_version or head.current_version != row.map_number:
        return False
    version = version_row(db, user, head, row.map_number)
    try:
        _source, bindings = frozen_source(db, user, head, version, refs(restore_plan(row.snapshot)), lock=lock)
    except (HTTPException, ValueError):
        return False
    return digest(bindings) == row.source_hash


def chains(db, user, plan):
    rows = db.scalars(select(ProcessUATEvidence).where(ProcessUATEvidence.tenant_id == user['tenant_id'],
        ProcessUATEvidence.plan_id == plan.id).order_by(ProcessUATEvidence.case_id, ProcessUATEvidence.sequence).limit(MAX_CHAIN + 1)).all()
    if len(rows) > MAX_CHAIN: return None
    return tuple(restore_evidence(row.snapshot) for row in rows)


def summary(db, user, row, source_current=None):
    read_role(user, row.role)
    plan = restore_plan(row.snapshot)
    source_current = current(db, user, row) if source_current is None else source_current
    history = chains(db, user, row)
    if history is None:
        coverage = {'state': 'insufficient_data', 'reason': 'evidence_history_limit_exceeded', 'counts': None,
                    'company_accepted': False, 'effect_hours': None}
    else:
        try: coverage = pure.coverage(plan, history, source_current=source_current)
        except ValueError: coverage = {'state': 'insufficient_data', 'reason': 'invalid_evidence_chain', 'counts': None,
                                     'company_accepted': False, 'effect_hours': None}
    return {'id': row.id, 'title': row.title, 'role': row.role, 'map_id': row.map_id, 'map_number': row.map_number,
        'plan_fingerprint': row.plan_fingerprint, 'source_current': source_current, 'coverage': coverage,
        'created_at': row.created_at, 'immutable': True, 'company_accepted': False}


def create(db, user, body):
    allowed(user, 'automation.write')
    if not manager(user): raise HTTPException(403, 'План составляет руководитель или администратор')
    read_role(user, body.role)
    payload = digest({'actor': user['id'], 'body': body.model_dump(mode='json')})
    write_start(db)
    head = map_head(db, user, body.map_id, True)
    previous = db.scalar(select(ProcessUATPlan).where(ProcessUATPlan.tenant_id == user['tenant_id'], ProcessUATPlan.idempotency_key == body.idempotency_key))
    if previous:
        if previous.payload_hash != payload: raise HTTPException(409, 'Ключ плана использован для других данных')
        return {**summary(db, user, previous), 'unchanged': True}
    if head.version != body.map_head_version or head.current_version != body.map_number:
        raise HTTPException(409, 'Карта изменилась; обновите источник')
    version = version_row(db, user, head, body.map_number)
    prompt_refs = {}
    for case in body.scenarios:
        if case.node_id in prompt_refs and prompt_refs[case.node_id] != case.prompt_source_ref:
            raise HTTPException(422, 'У одного шага должны совпадать ссылки на реализующий промпт')
        prompt_refs[case.node_id] = case.prompt_source_ref
    try:
        source, bindings = frozen_source(db, user, head, version, prompt_refs, lock=True)
        plan = pure.Plan(body.role, source, tuple(pure.Scenario(case.case_id, case.node_id, case.action,
            case.expected_outcome, case.source_note) for case in body.scenarios))
    except ValueError as exc: raise HTTPException(422, str(exc)) from None
    value = plan.primitive()
    bounded(value)
    row = ProcessUATPlan(id=str(uuid4()), tenant_id=user['tenant_id'], map_id=head.id, map_version_id=version.id,
        map_number=version.number, map_head_version=head.version, role=body.role, title=body.title, source_note=body.source_note,
        plan_fingerprint=plan.fingerprint, source_hash=digest(bindings), snapshot=value, bindings=bindings,
        idempotency_key=body.idempotency_key, payload_hash=payload, actor=user['id'])
    db.add(row); db.flush()
    log(db, user, 'process_uat.plan_created', {'id': row.id, 'map_id': head.id, 'number': version.number, 'role': row.role, 'cases': len(plan.scenarios), 'company_accepted': False})
    return {**summary(db, user, row, True), 'unchanged': False}


def owned_plan(db, user, identity, lock=False):
    role = db.scalar(select(ProcessUATPlan.role).where(ProcessUATPlan.tenant_id == user['tenant_id'], ProcessUATPlan.id == identity))
    if role is None: raise HTTPException(404, 'План не найден')
    read_role(user, role)
    query = select(ProcessUATPlan).where(ProcessUATPlan.tenant_id == user['tenant_id'], ProcessUATPlan.id == identity)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    return row


def attest(db, user, identity, body):
    allowed(user, 'tasks.write')
    write_start(db)
    # Discover only tenant parent ID, then lock Map -> immutable Plan. Existing
    # map imports do not lock UAT rows, so no reverse-order path is introduced.
    map_id = db.scalar(select(ProcessUATPlan.map_id).where(ProcessUATPlan.tenant_id == user['tenant_id'], ProcessUATPlan.id == identity))
    if map_id is None: raise HTTPException(404, 'План не найден')
    head = map_head(db, user, map_id, True)
    row = owned_plan(db, user, identity, True)
    if row.role not in effective_roles(user): raise HTTPException(403, 'Подтвердить проверку можно только от своей роли')
    payload = digest({'actor': user['id'], 'plan_id': row.id, 'body': body.model_dump(mode='json')})
    previous_record = db.scalar(select(ProcessUATEvidence).where(ProcessUATEvidence.tenant_id == user['tenant_id'], ProcessUATEvidence.idempotency_key == body.idempotency_key))
    if previous_record:
        if previous_record.payload_hash != payload: raise HTTPException(409, 'Ключ доказательства использован для других данных')
        return {'evidence': present_evidence(previous_record), 'unchanged': True, 'source_current': current(db, user, row, head=head)}
    history = chains(db, user, row)
    if history is None or len(history) >= MAX_CHAIN: raise HTTPException(409, 'Достигнут предел истории плана; создайте новый план')
    plan = restore_plan(row.snapshot)
    # Validate the full bounded chain before choosing the current case tail.
    try: pure.coverage(plan, history, source_current=False)
    except ValueError: raise HTTPException(409, 'Нарушена цепочка доказательств; запись заблокирована') from None
    previous = max((item for item in history if item.case_id == body.case_id), key=lambda item: item.sequence, default=None)
    if not current(db, user, row, lock=True, head=head): raise HTTPException(409, 'Источник UAT изменился; создайте актуальный план')
    try:
        evidence = pure.attest(plan, case_id=body.case_id, verdict=body.verdict, observation=body.observation,
            source_note=body.source_note, observed_at=body.observed_at, now=utc(now()), actor_subject=user['id'],
            actor_roles=tuple(user['roles']), demo=bool(user.get('demo', False)), expected_sequence=body.expected_sequence,
            expected_plan_hash=body.expected_plan_hash, source_current=True, previous=previous)
    except ValueError as exc:
        status = 409 if 'Stale' in str(exc) else 422
        raise HTTPException(status, str(exc)) from None
    item = ProcessUATEvidence(id=str(uuid4()), tenant_id=user['tenant_id'], plan_id=row.id, case_id=evidence.case_id,
        sequence=evidence.sequence, verdict=evidence.verdict, snapshot=evidence.primitive(), evidence_fingerprint=evidence.fingerprint,
        idempotency_key=body.idempotency_key, payload_hash=payload, actor=user['id'])
    db.add(item); db.flush()
    log(db, user, 'process_uat.attested', {'id': item.id, 'plan_id': row.id, 'case_id': item.case_id,
        'sequence': item.sequence, 'verdict': item.verdict, 'company_accepted': False})
    return {'evidence': present_evidence(item), 'unchanged': False, 'source_current': True}


def present_evidence(row):
    return {'id': row.id, 'plan_id': row.plan_id, 'case_id': row.case_id, 'sequence': row.sequence,
            'evidence_fingerprint': row.evidence_fingerprint, 'evidence': row.snapshot, 'created_at': row.created_at, 'immutable': True}
