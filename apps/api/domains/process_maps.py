from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..process_map_models import ProcessMap, ProcessMapVersion
from ..prompt_models import PromptFamily
from ..security import db_session, require, ROLES
from ..services.audit import log
from ..services.operations import claim, owned
from ..services.process_maps import digest, parse_xml, diff_versions
from .task_types import CATALOG

router = APIRouter(prefix='/process-maps', tags=['process-maps'])


class Mapping(BaseModel):
    model_config = ConfigDict(extra='forbid')
    node_id: str = Field(min_length=1, max_length=120)
    task_type_code: str = Field(min_length=1, max_length=80)
    prompt_family_id: str | None = Field(default=None, max_length=100)
    note: str = Field(default='', max_length=2000)


class Import(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_note: str = Field(min_length=3, max_length=2000)
    xml: str | None = Field(default=None, min_length=10, max_length=2097152)
    lane_roles: dict[str, str] = Field(default_factory=dict, max_length=200)
    mappings: list[Mapping] = Field(default_factory=list, max_length=1000)
    idempotency_key: str = Field(min_length=3, max_length=100)


class Create(Import):
    title: str = Field(min_length=3, max_length=200)


class Append(Import):
    version: StrictInt = Field(ge=1)


def head_data(row):
    return {key: getattr(row, key) for key in ('id', 'title', 'version', 'current_version', 'created_at', 'updated_at')}


def version_data(row, source=False):
    result = {key: getattr(row, key) for key in ('id', 'number', 'source_sha256', 'source_note', 'normalized', 'lane_roles', 'mappings', 'created_by', 'created_at')}
    result.update(status='draft', executable=False, company_accepted=False, schema_validation='bounded_descriptive_subset_not_full_xsd')
    if source:
        result['source_xml'] = row.source_xml
    return result


def version_row(db, parent, number):
    row = db.scalar(select(ProcessMapVersion).where(ProcessMapVersion.tenant_id == parent.tenant_id,
        ProcessMapVersion.map_id == parent.id, ProcessMapVersion.number == number))
    if not row:
        raise HTTPException(404, 'Версия карты не найдена')
    return row


def prepare(db, user, body, source):
    try:
        normalized, sha = parse_xml(source)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    lanes = {lane['id'] for lane in normalized['lanes']}
    if set(body.lane_roles) - lanes or any(role not in ROLES for role in body.lane_roles.values()):
        raise HTTPException(422, 'Роли задаются явно для существующих дорожек и текущих ролей платформы')
    nodes = {node['id']: node for node in normalized['nodes']}
    mapped = set()
    mappings = []
    for mapping in body.mappings:
        if mapping.node_id in mapped or mapping.node_id not in nodes or nodes[mapping.node_id]['kind'] not in {'task', 'userTask', 'manualTask', 'serviceTask', 'businessRuleTask', 'sendTask', 'receiveTask', 'scriptTask', 'callActivity'}:
            raise HTTPException(422, 'Связь должна указывать на отдельный существующий шаг задачи')
        spec = CATALOG.get(mapping.task_type_code)
        if not spec:
            raise HTTPException(422, 'Неизвестный тип задачи')
        mapped.add(mapping.node_id)
        value = mapping.model_dump()
        value['catalog_snapshot'] = dict(spec)
        value['catalog_hash'] = digest(spec)
        value['prompt_snapshot'] = None
        if mapping.prompt_family_id:
            family = owned(db, PromptFamily, mapping.prompt_family_id, user['tenant_id'])
            value['prompt_snapshot'] = {key: getattr(family, key) for key in ('id', 'code', 'task_code', 'title', 'version')}
        mappings.append(value)
    for lane in normalized['lanes']:
        if lane['id'] not in body.lane_roles:
            normalized['issues'].append({'code': 'lane_role_unmapped', 'id': lane['id']})
    for node in normalized['nodes']:
        if node['kind'].endswith('Task') or node['kind'] == 'task':
            if node['id'] not in mapped:
                normalized['issues'].append({'code': 'task_type_unmapped', 'id': node['id']})
    mappings.sort(key=lambda value: value['node_id'])
    return normalized, sha, mappings


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Конфликт версии или ключа импорта; обновите карту') from None


def add_version(db, user, parent, body, source, number):
    normalized, sha, mappings = prepare(db, user, body, source)
    row = ProcessMapVersion(tenant_id=parent.tenant_id, map_id=parent.id, number=number,
        source_xml=source, source_sha256=sha, source_note=body.source_note,
        normalized=normalized, lane_roles=body.lane_roles, mappings=mappings,
        fingerprint=digest(body.model_dump()), idempotency_key=body.idempotency_key, created_by=user['id'])
    db.add(row)
    log(db, user, 'process_map.version_imported', {'id': parent.id, 'number': number,
        'source_sha256': sha, 'nodes': len(normalized['nodes']), 'issues': len(normalized['issues']), 'executable': False})
    return row


@router.get('')
def listing(response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    rows = db.scalars(select(ProcessMap).where(ProcessMap.tenant_id == user['tenant_id']).order_by(ProcessMap.updated_at.desc(), ProcessMap.id).limit(100)).all()
    return {'items': [head_data(row) for row in rows], 'limit': 100, 'company_processes_inferred': False}


@router.post('', status_code=201)
def create(body: Create, user=Depends(require('automation.write')), db=Depends(db_session)):
    fingerprint = digest(body.model_dump())
    previous = db.scalar(select(ProcessMap).where(ProcessMap.tenant_id == user['tenant_id'], ProcessMap.idempotency_key == body.idempotency_key))
    if previous:
        if previous.fingerprint != fingerprint:
            raise HTTPException(409, 'Ключ импорта использован для других данных')
        return {'map': head_data(previous), 'version': version_data(version_row(db, previous, 1)), 'unchanged': True}
    if body.xml is None:
        raise HTTPException(422, 'Для первой версии нужен XML')
    if not body.title.strip() or len(body.source_note.strip()) < 3:
        raise HTTPException(422, 'Укажите название и источник')
    parent = ProcessMap(tenant_id=user['tenant_id'], title=body.title.strip(), creator=user['id'],
                        idempotency_key=body.idempotency_key, fingerprint=fingerprint)
    db.add(parent)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Ключ импорта уже использован') from None
    row = add_version(db, user, parent, body, body.xml, 1)
    commit(db)
    return {'map': head_data(parent), 'version': version_data(row), 'unchanged': False}


@router.get('/{identity}')
def detail(identity: str, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    parent = owned(db, ProcessMap, identity, user['tenant_id'])
    return {'map': head_data(parent), 'version': version_data(version_row(db, parent, parent.current_version))}


@router.get('/{identity}/versions/{number}')
def read_version(identity: str, number: int, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    parent = owned(db, ProcessMap, identity, user['tenant_id'])
    return version_data(version_row(db, parent, number), source=True)


@router.get('/{identity}/diff')
def difference(identity: str, before: int, after: int, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    parent = owned(db, ProcessMap, identity, user['tenant_id'])
    old, new = version_row(db, parent, before), version_row(db, parent, after)
    return {'before': before, 'after': after, 'structure': diff_versions(old.normalized, new.normalized),
        'source_changed': old.source_sha256 != new.source_sha256,
        'lane_roles_changed': old.lane_roles != new.lane_roles, 'mappings_changed': old.mappings != new.mappings}


@router.post('/{identity}/versions')
def append(identity: str, body: Append, user=Depends(require('automation.write')), db=Depends(db_session)):
    parent = owned(db, ProcessMap, identity, user['tenant_id'])
    previous = db.scalar(select(ProcessMapVersion).where(ProcessMapVersion.tenant_id == parent.tenant_id,
        ProcessMapVersion.map_id == parent.id, ProcessMapVersion.idempotency_key == body.idempotency_key))
    if previous:
        if previous.fingerprint != digest(body.model_dump()):
            raise HTTPException(409, 'Ключ импорта использован для других данных')
        return {'map': head_data(parent), 'version': version_data(previous), 'unchanged': True}
    if body.version != parent.version:
        raise HTTPException(409, 'Карта изменилась; обновите страницу')
    if len(body.source_note.strip()) < 3:
        raise HTTPException(422, 'Укажите содержательный источник')
    source = body.xml if body.xml is not None else version_row(db, parent, parent.current_version).source_xml
    row = add_version(db, user, parent, body, source, parent.current_version + 1)
    claim(db, parent, body.version)
    parent.current_version = row.number
    commit(db)
    return {'map': head_data(parent), 'version': version_data(row), 'unchanged': False}
