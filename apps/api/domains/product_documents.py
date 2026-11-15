"""Quality document editing and immutable files in the existing database store."""
from datetime import date
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..attachment_models import Attachment
from ..models import SKU, Audit
from ..workspace_models import QualityDocument
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import owned
from ..services.attachments import decode_file
from ..services.sku_matrix import digest

router = APIRouter(prefix='/product-documents', tags=['product-documents'])
MAX_BYTES = 20 * 1024 * 1024


def revision(row):
    return digest({key: str(getattr(row, key)) for key in ('id', 'kind', 'number', 'valid_from', 'valid_until', 'file_ref', 'updated_at')})


def snapshot(row):
    return {key: str(getattr(row, key)) for key in ('sku_id', 'kind', 'number', 'valid_from', 'valid_until', 'file_ref')}


class FileInput(BaseModel):
    file_name: str = Field(min_length=1, max_length=200)
    mime_type: str
    content_base64: str = Field(min_length=1, max_length=4*((MAX_BYTES+2)//3))


class DocumentInput(BaseModel):
    sku_id: str
    kind: str = Field(pattern='^(declaration|certificate|test_report)$')
    number: str = Field(min_length=2, max_length=120)
    valid_from: date
    valid_until: date
    file_ref: str = Field(default='', max_length=500, pattern=r'^(https://[^\s]+|/api/attachments/[a-zA-Z0-9-]+/download)?$')
    file: FileInput | None = None
    request_id: str = Field(min_length=8, max_length=100)
    revision: str | None = None

    @model_validator(mode='after')
    def check(self):
        self.number = self.number.strip()
        if len(self.number) < 2: raise ValueError('Укажите номер документа')
        if self.valid_until < self.valid_from: raise ValueError('Дата окончания раньше начала')
        if not self.file and not self.file_ref: raise ValueError('Загрузите файл или укажите ссылку')
        return self


def save(db, user, body, identity=None):
    lease = db.execute(update(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id == body.sku_id).values(version=SKU.version,updated_at=SKU.updated_at))
    if lease.rowcount != 1: raise HTTPException(404, 'Товар не найден')
    request_hash = digest(body.model_dump(mode='json'))
    # Replay after an ambiguous network failure returns the already stored result.
    previous = db.scalar(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'quality.document_saved', Audit.detail['request_id'].as_string() == body.request_id))
    if previous:
        if previous.detail.get('request_hash') != request_hash: raise HTTPException(409, 'Ключ уже использован для другого документа')
        return {'id': previous.detail['id'], 'reused': True}
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    if sku.status == 'archived': raise HTTPException(409, 'Архивный товар нельзя изменять')
    row = db.scalar(select(QualityDocument).where(QualityDocument.tenant_id == user['tenant_id'], QualityDocument.id == identity).with_for_update()) if identity else None
    if identity and row is None: raise HTTPException(404, 'Документ не найден')
    if row and (row.sku_id != sku.id or body.revision != revision(row)): raise HTTPException(409, 'Документ изменился. Обновите список')
    before = snapshot(row) if row else None
    ref = body.file_ref.strip()
    if body.file:
        if body.file.mime_type not in {'application/pdf', 'image/png', 'image/jpeg'}: raise HTTPException(422, 'Разрешены PDF, PNG и JPEG')
        data, checksum = decode_file(body.file.file_name, body.file.mime_type, body.file.content_base64, max_bytes=MAX_BYTES)
    elif ref.startswith('/api/attachments/'):
        attachment_id = ref.removeprefix('/api/attachments/').removesuffix('/download')
        attachment = db.scalar(select(Attachment).where(Attachment.tenant_id == user['tenant_id'], Attachment.id == attachment_id, Attachment.object_type == 'quality_document', Attachment.object_id == identity))
        if not row or not attachment: raise HTTPException(422, 'Файл не принадлежит документу')
    elif not ref.startswith('https://'):
        raise HTTPException(422, 'Нужна ссылка https://')
    if not row:
        row = QualityDocument(id=str(uuid4()), tenant_id=user['tenant_id'], sku_id=sku.id, file_ref=ref)
        db.add(row)
    for key in ('kind', 'number', 'valid_from', 'valid_until'): setattr(row, key, getattr(body, key))
    if body.file:
        attachment = Attachment(id=str(uuid4()), tenant_id=user['tenant_id'], object_type='quality_document', object_id=row.id,
            object_version=1, file_name=body.file.file_name, mime_type=body.file.mime_type, data=data, size=len(data), sha256=checksum, creator=user['id'], note='Документ качества')
        with db.no_autoflush:
            existing = db.scalar(select(Attachment).where(Attachment.tenant_id == user['tenant_id'], Attachment.object_type == 'quality_document', Attachment.object_id == row.id, Attachment.sha256 == checksum))
        if existing: attachment = existing
        else: db.add(attachment)
        ref = '/api/attachments/'+attachment.id+'/download'
    row.file_ref = ref
    try:
        db.flush()
        log(db, user, 'quality.document_saved', {'id': row.id, 'request_id': body.request_id, 'request_hash': request_hash, 'before': before, 'after': snapshot(row)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Документ с таким номером уже существует для товара') from None
    return {'id': row.id, 'revision': revision(row)}


@router.post('', status_code=201)
def create(body: DocumentInput, user=Depends(require('compliance.write')), db=Depends(db_session)):
    return save(db, user, body)


@router.put('/{identity}')
def update_document(identity: str, body: DocumentInput, user=Depends(require('compliance.write')), db=Depends(db_session)):
    return save(db, user, body, identity)


@router.get('/{identity}/history')
def history(identity: str, user=Depends(require('compliance.read')), db=Depends(db_session)):
    owned(db, QualityDocument, identity, user['tenant_id'])
    rows = db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'quality.document_saved', Audit.detail['id'].as_string() == identity).order_by(Audit.created_at.desc()).limit(100))
    return {'items': [{'at': row.created_at, 'before': row.detail.get('before'), 'after': row.detail['after']} for row in rows]}
