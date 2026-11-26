from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from ..models import SKU, now
from ..workspace_models import BundleComponent, ProductLink, ProductPolicy, QualityDocument
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import emit, exception_task, owned, resolve_task, sku_required_systems

router = APIRouter(prefix='/master-data', tags=['master-data'])


class LinkInput(BaseModel):
    sku_id: str
    system: Literal['onec', 'wb', 'ozon', 'ym']
    account: str = Field(min_length=1, max_length=100)
    external_id: str = Field(min_length=1, max_length=120)


@router.post('/links', status_code=201)
def link_create(body: LinkInput, user=Depends(require('catalog.write')), db=Depends(db_session)):
    owned(db, SKU, body.sku_id, user['tenant_id'])
    row = ProductLink(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(row)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Артикул уже связан или у товара уже есть связь с этим кабинетом')
    log(db, user, 'sku.link_suggested', {'id': row.id, **body.model_dump()})
    db.commit()
    return {'id': row.id, 'status': row.status}


@router.post('/links/{link_id}/confirm')
def confirm(link_id: str, user=Depends(require('catalog.write')), db=Depends(db_session)):
    row = owned(db, ProductLink, link_id, user['tenant_id'])
    row.status, row.confirmed_by = 'confirmed', user['id']
    emit(db, user['tenant_id'], 'sku.linked', {'sku_id': row.sku_id, 'system': row.system})
    log(db, user, 'sku.link_confirmed', {'id': row.id, 'system': row.system, 'sku_id': row.sku_id})
    db.commit()
    return {'ok': True}


class PolicyInput(BaseModel):
    price_floor: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    price_ceiling: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    min_margin_pct: Decimal = Field(default=Decimal('20'), ge=0, le=100)
    max_drr_pct: Decimal = Field(default=Decimal('15'), ge=0, le=100)
    max_price_step_pct: Decimal = Field(default=Decimal('10'), gt=0, le=100)
    lead_days: int = Field(default=14, ge=1, le=365)
    safety_days: int = Field(default=7, ge=0, le=180)
    shelf_life_days: int = Field(default=180, ge=1, le=3650)
    is_marked: bool | None = None
    is_vet_controlled: bool | None = None

    @model_validator(mode='after')
    def corridor(self):
        if self.price_floor > self.price_ceiling: raise ValueError('Нижняя цена больше верхней')
        return self


@router.put('/policies/{sku_id}')
def policy_update(sku_id: str, body: PolicyInput, user=Depends(require('catalog.write')), db=Depends(db_session)):
    sku = owned(db, SKU, sku_id, user['tenant_id'])
    row = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == user['tenant_id'], ProductPolicy.sku_id == sku_id).with_for_update())
    values = body.model_dump()
    if not row:
        values.update({key: value for key, value in (sku.policy_defaults or {}).items() if key not in body.model_fields_set})
        row = ProductPolicy(tenant_id=user['tenant_id'], sku_id=sku_id, **values)
        db.add(row)
    else:
        for k, v in body.model_dump().items(): setattr(row, k, v)
    log(db, user, 'sku.policy_updated', {'sku_id': sku_id, **{
        key: str(value) if isinstance(value, Decimal) else value for key, value in values.items()}})
    db.commit()
    return {'ok': True}


class ComponentInput(BaseModel):
    component_id: str
    quantity: int = Field(ge=1, le=10000)


class BundleInput(BaseModel):
    components: list[ComponentInput] = Field(max_length=100)


@router.put('/bundles/{sku_id}')
def bundle_update(sku_id: str, body: BundleInput, user=Depends(require('catalog.write')), db=Depends(db_session)):
    return save_bundle(sku_id, body, user, db)


def save_bundle(sku_id, body, user, db, *, commit=True, audit_context=None):
    owned(db, SKU, sku_id, user['tenant_id'])
    from ..warehouse_stock_models import FulfillmentDecision
    if db.scalar(select(FulfillmentDecision.id).where(FulfillmentDecision.tenant_id == user['tenant_id'],
            FulfillmentDecision.kind == 'kit', FulfillmentDecision.proposal['sku_id'].as_string() == sku_id)):
        raise HTTPException(409, 'Измените состав на экране «Сопоставление фулфилмента», чтобы сохранить подтверждение и историю')
    if len({c.component_id for c in body.components}) != len(body.components): raise HTTPException(422, 'Повтор компонента')
    graph = {}
    for row in db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == user['tenant_id'])):
        graph.setdefault(row.bundle_id, set()).add(row.component_id)
    graph[sku_id] = {c.component_id for c in body.components}
    def cycle(node, path):
        if node in path: return True
        return any(cycle(child, path | {node}) for child in graph.get(node, set()))
    if cycle(sku_id, set()): raise HTTPException(422, 'Комплект не может содержать себя прямо или через другой комплект')
    for c in body.components: owned(db, SKU, c.component_id, user['tenant_id'])
    db.execute(delete(BundleComponent).where(BundleComponent.tenant_id == user['tenant_id'], BundleComponent.bundle_id == sku_id))
    for c in body.components: db.add(BundleComponent(tenant_id=user['tenant_id'], bundle_id=sku_id, **c.model_dump()))
    log(db, user, 'sku.bundle_updated', {'sku_id': sku_id, **body.model_dump(), **(audit_context or {})})
    if commit:
        db.commit()
    return {'ok': True}


@router.get('')
def master_data(user=Depends(require('catalog.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    links = db.scalars(select(ProductLink).where(ProductLink.tenant_id == tenant)).all()
    policies = db.scalars(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant)).all()
    components = db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == tenant)).all()
    return {'links': [{k: getattr(r, k) for k in ('id', 'sku_id', 'system', 'account', 'external_id', 'status', 'confirmed_by')} for r in links], 'policies': [{k: str(getattr(r, k)) if isinstance(getattr(r, k), Decimal) else getattr(r, k) for k in ('sku_id', 'price_floor', 'price_ceiling', 'min_margin_pct', 'max_drr_pct', 'max_price_step_pct', 'lead_days', 'safety_days', 'shelf_life_days', 'is_marked', 'is_vet_controlled')} for r in policies], 'components': [{k: getattr(r, k) for k in ('bundle_id', 'component_id', 'quantity')} for r in components]}


def data_quality(db, tenant, create_tasks=False):
    links = db.scalars(select(ProductLink).where(ProductLink.tenant_id == tenant, ProductLink.status == 'confirmed')).all()
    products = db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived')).all()
    policies = {p.sku_id: p for p in db.scalars(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant))}
    defects = []
    linked = 0
    for sku in products:
        missing = sku_required_systems(sku) - {r.system for r in links if r.sku_id == sku.id}
        if not missing: linked += 1
        for system in sorted(sku_required_systems(sku)):
            ref = sku.id + ':' + system
            if system in missing:
                defects.append({'sku_id': sku.id, 'code': sku.code, 'kind': 'sku_link_missing', 'system': system, 'role': 'finance' if system == 'onec' else 'marketplace_manager'})
                if create_tasks: exception_task(db, tenant, 'sku_link_missing', ref, f'{sku.code}: подтвердить связь с {system}', 'finance' if system == 'onec' else 'marketplace_manager')
            elif create_tasks: resolve_task(db, tenant, 'sku_link_missing', ref)
        p = policies.get(sku.id)
        if not p or p.is_marked is None or p.is_vet_controlled is None:
            defects.append({'sku_id': sku.id, 'code': sku.code, 'kind': 'compliance_unclassified', 'role': 'product_manager'})
    return {'total': len(products), 'linked': linked, 'complete_pct': str(round(linked / len(products) * 100, 1)) if products else '0', 'defects': defects, 'checked_at': now()}


@router.get('/quality')
def quality(user=Depends(require('quality.read')), db=Depends(db_session)):
    return data_quality(db, user['tenant_id'])


@router.post('/quality/run')
def quality_run(user=Depends(require('catalog.write')), db=Depends(db_session)):
    result = data_quality(db, user['tenant_id'], True)
    log(db, user, 'data.quality_checked', {'defects': len(result['defects'])})
    db.commit()
    return result


class DocumentInput(BaseModel):
    sku_id: str
    kind: Literal['declaration', 'certificate', 'test_report']
    number: str = Field(min_length=2, max_length=120)
    valid_from: date
    valid_until: date
    file_ref: str = Field(min_length=1, max_length=500, pattern=r'^https://')

    @model_validator(mode='after')
    def dates(self):
        if self.valid_until < self.valid_from: raise ValueError('Дата окончания раньше начала')
        return self


@router.post('/documents', status_code=201)
def document_create(body: DocumentInput, user=Depends(require('compliance.write')), db=Depends(db_session)):
    owned(db, SKU, body.sku_id, user['tenant_id'])
    row = QualityDocument(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(row)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Документ с этим номером уже зарегистрирован для SKU')
    log(db, user, 'quality.document_added', {'sku_id': body.sku_id, 'number': body.number})
    db.commit()
    return {'id': row.id}


@router.get('/documents')
def documents(user=Depends(require('compliance.read')), db=Depends(db_session)):
    return [{k: getattr(r, k) for k in ('id', 'sku_id', 'kind', 'number', 'valid_from', 'valid_until', 'file_ref')} for r in db.scalars(select(QualityDocument).where(QualityDocument.tenant_id == user['tenant_id']).order_by(QualityDocument.valid_until))]
