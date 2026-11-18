"""Internal content workflow; external marketplace snapshots remain read-only."""
from ..security import effective_roles
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from ..security import db_session, require
from ..workspace_models import ContentCard, DesignAsset
from ..attachment_models import Attachment
from ..services.operations import owned, claim, exception_task, resolve_task
from ..services.audit import log

router = APIRouter(prefix='/content-cards', tags=['content-workspace'])


class Decision(BaseModel):
    version: int = Field(ge=1)
    action: Literal['submit', 'reject']
    reason: str = Field(default='', max_length=2000)


@router.post('/{identity}/workflow')
def workflow(identity: str, body: Decision, user=Depends(require('content.write')), db=Depends(db_session)):
    card = owned(db, ContentCard, identity, user['tenant_id'])
    if body.action == 'submit' and card.status not in ('draft', 'rejected'): raise HTTPException(422, 'Карточка уже на согласовании или утверждена')
    if body.action == 'reject':
        if not effective_roles(user) & {'product_manager', 'head', 'admin'}: raise HTTPException(403, 'Решение принимает продакт-менеджер или руководитель')
        if card.status != 'in_review' or not body.reason.strip(): raise HTTPException(422, 'Укажите замечания к карточке на согласовании')
    if body.action == 'submit':
        from ..services.content_quality import require_ready
        require_ready(db, user['tenant_id'], card)
        if card.description == 'Черновик описания': raise HTTPException(422, 'Заполните описание товара перед согласованием')
    claim(db, card, body.version)
    card.status = 'in_review' if body.action == 'submit' else 'rejected'
    card.approved_by = None
    if body.action == 'submit': exception_task(db, user['tenant_id'], 'content_review', card.id, 'Согласовать контент: '+card.title, 'product_manager')
    else: resolve_task(db, user['tenant_id'], 'content_review', card.id)
    log(db, user, 'content.workflow', {'id': card.id, 'version': card.version, 'status': card.status, 'reason': body.reason.strip()})
    db.commit()
    return {'version': card.version, 'status': card.status}


class ImageInput(BaseModel):
    version: int = Field(ge=1)
    asset_id: str


@router.post('/{identity}/images', status_code=201)
def image(identity: str, body: ImageInput, user=Depends(require('content.write')), db=Depends(db_session)):
    card = owned(db, ContentCard, identity, user['tenant_id'])
    asset = owned(db, DesignAsset, body.asset_id, user['tenant_id'])
    if asset.sku_id != card.sku_id: raise HTTPException(422, 'Изображение другого товара')
    existing = db.scalar(select(Attachment).where(Attachment.tenant_id == user['tenant_id'], Attachment.object_type == 'content_card', Attachment.object_id == card.id, Attachment.sha256 == asset.sha256))
    if existing: return {'id': existing.id, 'version': card.version, 'status':card.status}
    claim(db, card, body.version)
    card.status, card.approved_by = 'draft', None
    resolve_task(db, user['tenant_id'], 'content_review', card.id)
    row = Attachment(tenant_id=user['tenant_id'], object_type='content_card', object_id=card.id, object_version=card.version,
        file_name=asset.id+'.png', mime_type='image/png', data=asset.data, size=len(asset.data), sha256=asset.sha256, creator=user['id'], note=asset.name)
    db.add(row)
    db.flush()
    log(db, user, 'content.image_added', {'id': card.id, 'asset_id': asset.id})
    db.commit()
    return {'id': row.id, 'version': card.version, 'status':card.status}


@router.get('/{identity}/workflow')
def workflow_history(identity: str, user=Depends(require('content.read')), db=Depends(db_session)):
    from ..models import Audit
    owned(db, ContentCard, identity, user['tenant_id'])
    rows = list(db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action.in_(['content.workflow','content.approved']), Audit.detail['id'].as_string() == identity).order_by(Audit.created_at.desc(),Audit.id.desc()).limit(30)))
    return {'items':[{'at':row.created_at, 'version':row.detail.get('version'),
        'status':'approved' if row.action == 'content.approved' else row.detail['status'], 'reason':row.detail.get('reason','')} for row in rows]}
