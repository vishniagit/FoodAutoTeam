from ..security import effective_roles
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from ..packaging_models import PackagingLabel
from ..security import db_session, require
from ..models import now
from ..services import packaging
from ..services.operations import owned, claim
from ..services.audit import log
from ..services.approval_gates import consume_gate

router = APIRouter(prefix='/packaging', tags=['packaging'])


class LabelInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str
    sku_version: int = Field(ge=1)
    food_version: int = Field(ge=0)
    title: str = Field(min_length=3, max_length=200)
    width_mm: int = Field(default=120, ge=80, le=300)
    height_mm: int = Field(default=200, ge=60, le=400)

    @field_validator('title')
    @classmethod
    def meaningful_title(cls, value):
        value = value.strip()
        if len(value) < 3: raise ValueError('Укажите название макета')
        return value


class LabelUpdate(LabelInput):
    version: int = Field(ge=1)


class Decision(BaseModel):
    version: int = Field(ge=1)


def serialize(db, row):
    is_current = packaging.current(db, row)
    return {**{key: getattr(row, key) for key in ('id', 'sku_id', 'title', 'width_mm', 'height_mm',
        'source_snapshot', 'status', 'approved_by', 'history', 'version')}, 'current': is_current,
        'effective_status': row.status if is_current else 'stale', 'legal_validation': False}


def build(db, user, body):
    snapshot = packaging.source(db, user['tenant_id'], body.sku_id, lock=True)
    if snapshot['sku']['status'] == 'archived': raise HTTPException(409, 'Товар в архиве')
    if body.sku_version != snapshot['sku']['version'] or body.food_version != snapshot['food']['version']:
        raise HTTPException(409, 'Товар или спецификация изменились. Обновите источники.')
    return snapshot, packaging.render(snapshot, body.width_mm, body.height_mm)


def history(row, user, action):
    row.history = [*row.history, {'version': row.version, 'action': action, 'actor': user['id'],
        'at': now().isoformat(), 'title': row.title, 'width_mm': row.width_mm, 'height_mm': row.height_mm,
        'source_snapshot': row.source_snapshot, 'svg': row.svg}]


@router.get('')
def labels(response: Response, user=Depends(require('design.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return [serialize(db, row) for row in db.scalars(select(PackagingLabel).where(
        PackagingLabel.tenant_id == user['tenant_id']).order_by(PackagingLabel.updated_at.desc()))]


@router.post('', status_code=201)
def create(body: LabelInput, user=Depends(require('design.write')), db=Depends(db_session)):
    snapshot, svg = build(db, user, body)
    row = PackagingLabel(tenant_id=user['tenant_id'], sku_id=body.sku_id, title=body.title.strip(),
        width_mm=body.width_mm, height_mm=body.height_mm, source_snapshot=snapshot, svg=svg)
    db.add(row); db.flush(); history(row, user, 'created')
    log(db, user, 'packaging.created', {'id': row.id, 'sku_id': row.sku_id, 'version': row.version})
    db.commit(); return serialize(db, row)


@router.put('/{identity}')
def regenerate(identity: str, body: LabelUpdate, user=Depends(require('design.write')), db=Depends(db_session)):
    row = owned(db, PackagingLabel, identity, user['tenant_id'])
    if row.sku_id != body.sku_id: raise HTTPException(422, 'Для другого товара создайте отдельный макет')
    snapshot, svg = build(db, user, body)
    claim(db, row, body.version)
    row.title, row.width_mm, row.height_mm = body.title.strip(), body.width_mm, body.height_mm
    row.source_snapshot, row.svg, row.status, row.approved_by = snapshot, svg, 'draft', None
    history(row, user, 'regenerated')
    log(db, user, 'packaging.regenerated', {'id': row.id, 'version': row.version})
    db.commit(); return serialize(db, row)


@router.post('/{identity}/approve')
def approve(identity: str, body: Decision, user=Depends(require('design.write')), db=Depends(db_session)):
    if not effective_roles(user) & {'head', 'admin'}: raise HTTPException(403, 'Этикетку утверждает руководитель')
    row = owned(db, PackagingLabel, identity, user['tenant_id'])
    snapshot = packaging.source(db, user['tenant_id'], row.sku_id, lock=True)
    if row.source_snapshot != snapshot: raise HTTPException(409, 'Источник изменился. Пересоберите макет.')
    if row.status != 'draft': raise HTTPException(422, 'Макет уже утверждён')
    if not snapshot['food']['technical_complete']: raise HTTPException(422, 'Заполните и подтвердите все технические сведения')
    svg = packaging.render(snapshot, row.width_mm, row.height_mm, approved=True)
    consume_gate(db, user, 'packaging_label', row, 'approve')
    claim(db, row, body.version); row.svg, row.status, row.approved_by = svg, 'approved', user['id']
    history(row, user, 'approved')
    log(db, user, 'packaging.approved', {'id': row.id, 'version': row.version, 'legal_validation': False})
    db.commit(); return serialize(db, row)


@router.get('/{identity}/svg')
def download(identity: str, approved: bool = False, user=Depends(require('design.read')), db=Depends(db_session)):
    row = owned(db, PackagingLabel, identity, user['tenant_id'])
    if not packaging.current(db, row): raise HTTPException(409, 'Источник изменился. Пересоберите макет.')
    if approved and row.status != 'approved': raise HTTPException(409, 'Макет ещё не утверждён')
    return Response(row.svg, media_type='image/svg+xml', headers={'Cache-Control': 'no-store',
        'Content-Disposition': f'attachment; filename="label-{row.id}-v{row.version}.svg"',
        'Content-Security-Policy': "default-src 'none'; style-src 'none'; sandbox", 'X-Content-Type-Options': 'nosniff'})
