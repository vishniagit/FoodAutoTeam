"""Manual role UAT, separate from business approvals and company go/no-go."""
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

from ..process_map_models import ProcessMap
from ..process_uat_models import ProcessUATPlan, ProcessUATEvidence
from ..security import db_session, require, permissions
from ..services import process_uat_runtime as service
from ..services import process_uat as pure
from .paged_lists import page

router = APIRouter(prefix='/process-uat', tags=['process-uat'])


class ScenarioInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    case_id: str = Field(min_length=1, max_length=120, strict=True)
    node_id: str = Field(min_length=1, max_length=120, strict=True)
    action: str = Field(min_length=3, max_length=4000, strict=True)
    expected_outcome: str = Field(min_length=3, max_length=4000, strict=True)
    source_note: str = Field(min_length=3, max_length=500, strict=True)
    prompt_source_ref: str = Field(min_length=3, max_length=500, strict=True)


class CreateInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    map_id: str = Field(min_length=1, max_length=120, strict=True)
    map_number: StrictInt = Field(ge=1)
    map_head_version: StrictInt = Field(ge=1)
    role: str = Field(min_length=1, max_length=40, strict=True)
    title: str = Field(min_length=3, max_length=200, strict=True)
    source_note: str = Field(min_length=3, max_length=500, strict=True)
    idempotency_key: str = Field(min_length=3, max_length=100, strict=True)
    scenarios: list[ScenarioInput] = Field(min_length=5, max_length=10)

    @field_validator('role')
    @classmethod
    def role_known(cls, value):
        if value not in pure.ROLES: raise ValueError('Выберите рабочую роль UAT')
        return value

    @field_validator('title', 'source_note', 'idempotency_key')
    @classmethod
    def meaningful(cls, value):
        if len(value.strip()) < 3 or value != value.strip(): raise ValueError('Укажите содержательное значение без внешних пробелов')
        return value


class AttestInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    case_id: str = Field(min_length=1, max_length=120, strict=True)
    verdict: Literal['pass', 'fail', 'not_checked']
    observation: str = Field(min_length=3, max_length=4000, strict=True)
    source_note: str = Field(min_length=3, max_length=500, strict=True)
    observed_at: datetime
    expected_sequence: StrictInt = Field(ge=0, le=1000)
    expected_plan_hash: str = Field(pattern=r'^[a-f0-9]{64}$', strict=True)
    idempotency_key: str = Field(min_length=3, max_length=100, strict=True)

    @field_validator('observed_at', mode='before')
    @classmethod
    def explicit_timestamp(cls, value):
        if not isinstance(value, (str, datetime)): raise ValueError('Нужна дата с часовым поясом, а не Unix-число')
        return value


def commit(db):
    from sqlalchemy.exc import IntegrityError
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Конфликт ключа или последовательности; повторите прежний запрос') from None


@router.get('/maps')
def maps(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
         user=Depends(require('tasks.read')), db=Depends(db_session)):
    return page(db, user, 'process-uat-maps', select(ProcessMap).options(load_only(ProcessMap.id, ProcessMap.title,
        ProcessMap.version, ProcessMap.current_version, ProcessMap.created_at, raiseload=True)).where(ProcessMap.tenant_id == user['tenant_id']),
        ProcessMap, {}, limit, cursor, lambda rows: [{key: getattr(row, key) for key in ('id', 'title', 'version', 'current_version')} for row in rows], response)


@router.get('/maps/{identity}/source')
def source(identity: str, response: Response, number: int = Query(ge=1), user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    head = service.map_head(db, user, identity)
    row = service.version_row(db, user, head, number)
    service.structural_source(row)
    # This is structural selection metadata, no scenario/evidence notes, node
    # names, raw XML, family template, source author or personal assignments.
    return {'map_id': head.id, 'map_number': row.number, 'map_head_version': head.version, 'is_current': head.current_version == row.number,
        'version_id': row.id, 'source_sha256': row.source_sha256,
        'nodes': [{key: node[key] for key in ('id', 'kind', 'process_id')} for node in row.normalized.get('nodes', [])],
        'lanes': [{'id': lane['id'], 'role': row.lane_roles.get(lane['id']), 'node_ids': lane['node_ids']} for lane in row.normalized.get('lanes', [])],
        'mappings': [{'node_id': item['node_id'], 'task_type_code': item['task_type_code'], 'prompt_family_id': item.get('prompt_family_id')} for item in row.mappings],
        'company_accepted': False, 'role_basis': 'declared_lane_role_not_full_RACI'}


@router.post('/plans', status_code=201)
def create(body: CreateInput, response: Response, user=Depends(require('automation.write')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    result = service.create(db, user, body)
    commit(db)
    return result


@router.get('/plans')
def plans(response: Response, role: str | None = Query(None, max_length=40), limit: int = Query(25, ge=1, le=100),
          cursor: str | None = Query(None, max_length=2048), user=Depends(require('tasks.read')), db=Depends(db_session)):
    visible = [value for value in pure.ROLES if service.can_read_role(user, value)]
    if role is not None and role not in visible: raise HTTPException(403, 'Нет доступа к планам этой роли')
    query = select(ProcessUATPlan).options(load_only(ProcessUATPlan.id, ProcessUATPlan.title, ProcessUATPlan.role,
        ProcessUATPlan.map_id, ProcessUATPlan.map_number, ProcessUATPlan.plan_fingerprint, ProcessUATPlan.created_at,
        raiseload=True)).where(ProcessUATPlan.tenant_id == user['tenant_id'], ProcessUATPlan.role.in_(visible))
    if role: query = query.where(ProcessUATPlan.role == role)
    return page(db, user, 'process-uat-plans', query, ProcessUATPlan, {'role': role}, limit, cursor,
        lambda rows: [{'id': row.id, 'title': row.title, 'role': row.role, 'map_id': row.map_id, 'map_number': row.map_number,
            'plan_fingerprint': row.plan_fingerprint, 'created_at': row.created_at, 'company_accepted': False} for row in rows], response)


@router.get('/plans/{identity}')
def detail(identity: str, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    row = service.owned_plan(db, user, identity)
    return {**service.summary(db, user, row), 'plan': row.snapshot, 'source_note': row.source_note,
            'source_hash': row.source_hash, 'manual_only': True}


@router.post('/plans/{identity}/attest', status_code=201)
def attest(identity: str, body: AttestInput, response: Response, user=Depends(require('tasks.write')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    result = service.attest(db, user, identity, body)
    commit(db)
    return result


@router.get('/plans/{identity}/evidence')
def evidence(identity: str, response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
             user=Depends(require('tasks.read')), db=Depends(db_session)):
    service.owned_plan(db, user, identity)
    return page(db, user, 'process-uat-evidence', select(ProcessUATEvidence).where(ProcessUATEvidence.tenant_id == user['tenant_id'],
        ProcessUATEvidence.plan_id == identity), ProcessUATEvidence, {'plan_id': identity}, limit, cursor,
        lambda rows: [service.present_evidence(row) for row in rows], response)
