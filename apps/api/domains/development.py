from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, StrictBool, field_validator
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import Supplier, PurchaseOrder
from ..discovery_models import DevelopmentDossier
from ..services.discovery import discovery_candidate
from ..security import db_session, require, permissions
from ..services import development as service
from ..services.discovery_contracts import Strict
from ..services.operations import owned, claim
from ..services.audit import log
from .discovery import commit

router = APIRouter(prefix='/v2/development', tags=['development'])
options_router = APIRouter(prefix='/v2/development-options', tags=['development'])


class Channel(Strict):
    channel: Literal['WB', 'Ozon', 'B2B']
    price: Decimal = Field(gt=0, le=10000000, decimal_places=2)
    cost: Decimal = Field(ge=0, le=10000000, decimal_places=2)
    fees_pct: Decimal = Field(ge=0, le=100, decimal_places=2)
    logistics: Decimal = Field(ge=0, le=10000000, decimal_places=2)
    ad_pct: Decimal = Field(ge=0, le=100, decimal_places=2)
    returns_unit: Decimal = Field(ge=0, le=10000000, decimal_places=2)
    tax_unit: Decimal = Field(ge=0, le=10000000, decimal_places=2)
    min_margin_pct: Decimal = Field(default=Decimal(20), ge=0, le=100, decimal_places=2)
    source_note: str = Field(min_length=3, max_length=1000)


class DossierFields(Strict):
    title: str = Field(min_length=3, max_length=200)
    owner: str = Field(min_length=2, max_length=200)
    specification: str = Field(default='', max_length=8000)
    supplier_id: str | None = Field(default=None, max_length=100)
    sku_id: str | None = Field(default=None, max_length=100)
    order_id: str | None = Field(default=None, max_length=100)
    due_on: date | None = None
    budget: Decimal | None = Field(default=None, ge=0, le=1000000000, decimal_places=2)
    economics: list[Channel] = Field(default_factory=list, max_length=3)
    @field_validator('economics')
    @classmethod
    def unique(cls, values):
        if len({v.channel for v in values}) != len(values): raise ValueError('Канал повторяется')
        return values


class Create(DossierFields):
    request_key: str = Field(min_length=8, max_length=100)
    candidate_id: str | None = Field(default=None, max_length=100)


class Edit(DossierFields):
    version: int = Field(ge=1)


def validate_links(db, user, values):
    for field, model, permission in [('supplier_id', Supplier, 'suppliers.read'), ('sku_id', SKU, 'catalog.read'), ('order_id', PurchaseOrder, 'procurement.read')]:
        if values.get(field):
            if permission not in permissions(user): raise HTTPException(403, 'Нет права выбирать связанный объект')
            row = owned(db, model, values[field], user['tenant_id'])
            if field == 'supplier_id' and row.status == 'blocked': raise HTTPException(422, 'Производитель заблокирован')
            if field == 'sku_id' and row.status == 'archived': raise HTTPException(422, 'Товар в архиве')
            if field == 'order_id' and (row.sku_id != values.get('sku_id') or row.supplier_id != values.get('supplier_id')):
                raise HTTPException(422, 'Заказ относится к другому товару или производителю')


def create(body: Create, user=Depends(require('ideas.write')), db=Depends(db_session)):
    if (body.economics or body.budget is not None) and not permissions(user) & {'finance.read', 'suppliers.write'}:
        raise HTTPException(403, 'Нет права менять экономику')
    values = body.model_dump(mode='json', exclude={'candidate_id', 'request_key'})
    previous = db.scalar(select(DevelopmentDossier).where(DevelopmentDossier.tenant_id == user['tenant_id'], DevelopmentDossier.request_key == body.request_key))
    if previous:
        fingerprint = next((h.get('request_hash') for h in previous.history if h['action'] == 'created'), None)
        if fingerprint != service.digest(body.model_dump(mode='json')): raise HTTPException(409, 'Ключ уже использован с другими параметрами')
        return service.present(db, user, previous)
    if body.candidate_id:
        candidate = discovery_candidate(db, body.candidate_id, user['tenant_id'])
        if not candidate.supplier_id: raise HTTPException(422, 'Сначала добавьте кандидата в поставщики')
        if body.supplier_id and body.supplier_id != candidate.supplier_id: raise HTTPException(422, 'Производитель не соответствует кандидату')
        values['supplier_id'] = candidate.supplier_id
    validate_links(db, user, values)
    values['budget'] = body.budget
    row = DevelopmentDossier(tenant_id=user['tenant_id'], creator=user['id'], request_key=body.request_key, candidate_id=body.candidate_id, **values)
    db.add(row); db.flush(); service.history(row, user, 'created')
    row.history = [{**h, 'request_hash': service.digest(body.model_dump(mode='json'))} for h in row.history]
    service.next_task(db, row); log(db, user, 'development.created', {'id': row.id}); commit(db)
    return service.present(db, user, row)


def edit(identity: str, body: Edit, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = owned(db, DevelopmentDossier, identity, user['tenant_id'])
    values = body.model_dump(mode='json', exclude={'version'}); validate_links(db, user, values)
    # Read-only financial fields may never be overwritten through an empty UI.
    if not ('finance.read' in permissions(user) or 'suppliers.write' in permissions(user)):
        if body.economics or body.budget is not None: raise HTTPException(403, 'Нет права менять экономику')
        values.pop('economics'); values.pop('budget')
    changed_basis = any(getattr(row, k) != values.get(k) for k in ('specification', 'supplier_id', 'sku_id')) or ('economics' in values and row.economics != values['economics']) or ('budget' in values and row.budget != body.budget)
    from ..committee_launch_models import LaunchPlan
    if row.sku_id != body.sku_id and db.scalar(select(LaunchPlan.id).where(
        LaunchPlan.tenant_id == row.tenant_id, LaunchPlan.dossier_id == row.id,
    )):
        raise HTTPException(409, 'Сменить товар после подтверждённого запуска нельзя')
    claim(db, row, body.version)
    for key, value in values.items(): setattr(row, key, body.budget if key == 'budget' else value)
    if changed_basis: service.invalidate(db, row, user)
    else: service.history(row, user, 'updated')
    service.next_task(db, row); log(db, user, 'development.updated', {'id': row.id, 'revision': row.revision}); commit(db)
    return service.present(db, user, row)


class Action(Strict):
    version: int = Field(ge=1)
    action: Literal['advance', 'reconsider']
    note: str = Field(min_length=3, max_length=2000)


def action(identity: str, body: Action, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = owned(db, DevelopmentDossier, identity, user['tenant_id']); claim(db, row, body.version)
    if body.action == 'advance': service.advance(db, user, row, body.note)
    else: service.invalidate(db, row, user); service.next_task(db, row)
    log(db, user, 'development.' + body.action, {'id': row.id, 'revision': row.revision}); commit(db)
    return service.present(db, user, row)


class ProductionBasis(Strict):
    version: int = Field(ge=1)
    kind: Literal['contract', 'packaging']
    mode: Literal['registered', 'manual']
    context_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID
    source_note: str = Field(min_length=3, max_length=2000)
    reference_id: str | None = Field(default=None, min_length=1, max_length=100)
    reference_version: int | None = Field(default=None, ge=1)
    document_ref: str | None = Field(default=None, max_length=1000)
    document_version: str | None = Field(default=None, max_length=100)
    decided_by: str | None = Field(default=None, max_length=200)
    observed_on: date | None = None
    confirmed: StrictBool = False

    @field_validator('source_note')
    @classmethod
    def meaningful(cls, value):
        if len(value.strip()) < 3: raise ValueError('Укажите содержательное основание')
        return value.strip()


def record_production_basis(identity: str, body: ProductionBasis, user=Depends(require('development.read')), db=Depends(db_session)):
    from ..services import development_basis
    from ..models import now
    if not permissions(user) & {'ideas.write', 'procurement.write'}: raise HTTPException(403)
    row = owned(db, DevelopmentDossier, identity, user['tenant_id'])
    key = str(body.request_key)
    request_hash = service.digest({'actor': user['id'], 'body': body.model_dump(mode='json')})
    old = next((entry for entry in row.history if entry.get('basis_key') == key), None)
    if old:
        if old['basis_request_hash'] != request_hash: raise HTTPException(409, 'Ключ подтверждения уже использован для других данных')
        return {**service.present(db, user, row), 'basis_receipt': old['basis_record'], 'unchanged': True}
    if row.stage not in ('economics', 'approval', 'production', 'receipt'):
        raise HTTPException(422, 'Основания производства фиксируются после проверки образца и до приёмки партии')
    context_hash = service.evidence(db, row)[-1]
    if row.stage in ('production', 'receipt') and row.decisions.get('source_hash') != context_hash:
        raise HTTPException(409, 'Основания согласования изменились; верните досье на пересмотр')
    record = development_basis.make_record(db, user, row, body, context_hash)
    claim(db, row, body.version)
    record['at'] = now().isoformat()
    record['record_hash'] = service.digest(record)
    row.decisions = {**row.decisions, 'production_basis': {**row.decisions.get('production_basis', {}), body.kind: record}}
    service.history(row, user, 'basis_recorded_' + body.kind, body.source_note)
    row.history = [*row.history[:-1], {**row.history[-1], 'basis_key': key,
        'basis_request_hash': request_hash, 'basis_record': record}]
    log(db, user, 'development.production_basis', {'id': row.id, 'kind': body.kind, 'record': record})
    commit(db)
    return {**service.present(db, user, row), 'basis_receipt': record, 'unchanged': False}


class Milestone(Strict):
    version: int = Field(ge=1)
    kind: Literal['packaging', 'schedule', 'batch']
    source_note: str = Field(min_length=3, max_length=2000)
    scheduled_on: date | None = None


def milestone(identity: str, body: Milestone, user=Depends(require('development.read')), db=Depends(db_session)):
    if not permissions(user) & {'ideas.write', 'procurement.write'}: raise HTTPException(403)
    row = owned(db, DevelopmentDossier, identity, user['tenant_id'])
    if row.stage != 'production' or row.decisions.get('source_hash') != service.evidence(db, row)[-1]:
        raise HTTPException(409, 'Нужно актуальное согласование производства')
    if body.kind == 'schedule' and not body.scheduled_on: raise HTTPException(422, 'Укажите дату производства')
    if body.kind == 'packaging':
        from ..services.development_basis import status as basis_status
        if basis_status(db, row, service.evidence(db, row)[-1], lock=True)['packaging']['state'] != 'current':
            raise HTTPException(422, 'Сначала сверьте версионное основание упаковки')
    claim(db, row, body.version)
    from ..models import now
    values = {**row.decisions.get('milestones', {}), body.kind: {'source_note': body.source_note, 'scheduled_on': body.scheduled_on.isoformat() if body.scheduled_on else None,
        'actor': user['id'], 'at': now().isoformat(), 'revision': row.revision}}
    row.decisions = {**row.decisions, 'milestones': values}
    service.history(row, user, 'milestone_' + body.kind, body.source_note)
    log(db, user, 'development.milestone', {'id': row.id, 'kind': body.kind}); commit(db)
    return service.present(db, user, row)
