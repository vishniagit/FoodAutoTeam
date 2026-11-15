from urllib.parse import quote
import hashlib
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer
from ..attachment_models import Attachment
from ..security import actor, db_session
from ..services.attachments import MAX_ENCODED, can_upload, decode_file, parent
from ..services.operations import claim
from ..services.audit import log

router = APIRouter(prefix='/attachments', tags=['attachments'])


class Upload(BaseModel):
    object_version: int = Field(ge=1)
    file_name: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(max_length=80)
    content_base64: str = Field(min_length=1, max_length=MAX_ENCODED)
    note: str = Field(default='', max_length=2000)


def presentation(row):
    return {key: getattr(row, key) for key in ('id', 'object_type', 'object_id', 'object_version',
        'file_name', 'mime_type', 'size', 'sha256', 'note', 'creator', 'created_at')}


@router.get('/{attachment_id}/download')
def download(attachment_id: str, inline: bool = False, user=Depends(actor), db=Depends(db_session)):
    row = db.scalar(select(Attachment).where(Attachment.id == attachment_id, Attachment.tenant_id == user['tenant_id']))
    if not row: raise HTTPException(404)
    parent(db, user, row.object_type, row.object_id)
    if len(row.data) != row.size or hashlib.sha256(row.data).hexdigest() != row.sha256:
        raise HTTPException(409, 'Контрольная сумма вложения не совпадает; обратитесь к администратору')
    return Response(content=row.data, media_type=row.mime_type, headers={
        'Content-Disposition': ("inline" if inline and row.mime_type in {"application/pdf", "image/png", "image/jpeg"} else "attachment") + "; filename*=UTF-8''" + quote(row.file_name, safe=''),
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store',
        'Content-Security-Policy': "default-src 'none'; sandbox", 'Content-Length': str(row.size)})


@router.get('/{object_type}/{object_id}')
def list_attachments(object_type: str, object_id: str, response: Response, user=Depends(actor), db=Depends(db_session)):
    row = parent(db, user, object_type, object_id)
    files = db.scalars(select(Attachment).options(defer(Attachment.data)).where(Attachment.tenant_id == user['tenant_id'],
        Attachment.object_type == object_type, Attachment.object_id == object_id).order_by(Attachment.created_at.desc())).all()
    response.headers['Cache-Control'] = 'no-store'
    return {'object_version': row.version, 'storage': 'database_local', 'can_upload': can_upload(db, user, object_type, row, identity=object_id), 'attachments': [presentation(a) for a in files]}


@router.post('/{object_type}/{object_id}', status_code=201)
def upload(object_type: str, object_id: str, body: Upload, response: Response, user=Depends(actor), db=Depends(db_session)):
    row = parent(db, user, object_type, object_id, write=True)
    if row.version != body.object_version: raise HTTPException(409, 'Объект изменился; обновите карточку перед загрузкой')
    data, digest = decode_file(body.file_name, body.mime_type, body.content_base64)
    duplicate = db.scalar(select(Attachment).options(defer(Attachment.data)).where(Attachment.tenant_id == user['tenant_id'],
        Attachment.object_type == object_type, Attachment.object_id == object_id, Attachment.sha256 == digest))
    if duplicate:
        response.status_code = 200
        return {'attachment': presentation(duplicate), 'parent_version': row.version, 'parent_status':getattr(row,'status',None), 'duplicate': True}
    # P&L documents are append-only evidence: they do not change the month's
    # figures, so an open editor keeps its version and unsaved draft.
    if object_type != 'pnl_month': claim(db, row, body.object_version)
    if object_type == 'content_card':
        row.status, row.approved_by = 'draft', None
        from ..services.operations import resolve_task
        resolve_task(db, user['tenant_id'], 'content_review', row.id)
    item = Attachment(tenant_id=user['tenant_id'], object_type=object_type, object_id=object_id,
        object_version=row.version, file_name=body.file_name, mime_type=body.mime_type,
        note=body.note.strip(), data=data, size=len(data), sha256=digest, creator=user['id'])
    db.add(item)
    try:
        db.flush()
        log(db, user, 'attachment.created', {'id': item.id, 'object_type': object_type, 'object_id': object_id,
            'object_version': row.version, 'size': len(data), 'sha256': digest})
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Вложение уже загружено; обновите карточку')
    response.headers['Cache-Control'] = 'no-store'
    return {'attachment': presentation(item), 'parent_version': row.version, 'parent_status':getattr(row,'status',None), 'duplicate': False}
