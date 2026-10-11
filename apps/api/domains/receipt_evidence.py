"""Manual existing-receipt evidence only; no warehouse/ERP changes."""
import hashlib
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer
from ..attachment_models import Attachment
from ..receipt_evidence_models import ReceiptEvidence
from ..security import db_session, permissions, require
from ..services import receipt_evidence as service
from ..services.attachments import MAX_ENCODED

router = APIRouter(prefix='/receipt-evidence', tags=['receipt-evidence'])


class BarcodePreview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    barcode: str = Field(max_length=200, strict=True)


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid')
    receipt_version: StrictInt = Field(ge=1)
    sku_version: StrictInt = Field(ge=1)
    idempotency_key: str = Field(min_length=3, max_length=100, strict=True)
    note: str = Field(min_length=3, max_length=2000, strict=True)
    barcode: str | None = Field(default=None, max_length=200, strict=True)
    file_name: str | None = Field(default=None, min_length=1, max_length=200, strict=True)
    mime_type: str | None = Field(default=None, max_length=80, strict=True)
    content_base64: str | None = Field(default=None, min_length=1, max_length=MAX_ENCODED, strict=True)

    @model_validator(mode='after')
    def coherent(self):
        if len(self.note.strip()) < 3 or not self.idempotency_key.strip():
            raise ValueError('Укажите содержательное основание и ключ')
        fields = (self.file_name, self.mime_type, self.content_base64)
        if any(value is not None for value in fields) and not all(value is not None for value in fields):
            raise ValueError('Для фото нужны имя, тип и данные')
        if self.barcode is None and self.content_base64 is None:
            raise ValueError('Нужен EAN-13 или фото')
        return self


@router.get('/{identity}')
def read(identity: str, response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    receipt, sku = service.context(db, user['tenant_id'], identity)
    evidence = db.scalars(select(ReceiptEvidence).where(ReceiptEvidence.tenant_id == user['tenant_id'], ReceiptEvidence.receipt_id == identity)
        .order_by(ReceiptEvidence.created_at.desc(), ReceiptEvidence.id.desc()).limit(service.MAX_ITEMS)).all()
    photos = db.scalars(select(Attachment).options(defer(Attachment.data)).where(Attachment.tenant_id == user['tenant_id'],
        Attachment.object_type == 'receipt', Attachment.object_id == identity).order_by(Attachment.created_at.desc(), Attachment.id.desc()).limit(service.MAX_ITEMS)).all()
    response.headers['Cache-Control'] = 'no-store'
    return {'context': service.info(receipt, sku), 'items': [service.data(row) for row in evidence],
        'photos': [{key: getattr(row, key) for key in ('id', 'file_name', 'mime_type', 'size', 'sha256', 'object_version')} for row in photos],
        'limit': service.MAX_ITEMS, 'can_record': 'procurement.write' in permissions(user),
        'limitations': {'external_verified': False, 'erp_written': False, 'marking_datamatrix_supported': False, 'camera_decoding': False}}


@router.post('/{identity}/barcode-preview')
def preview(identity: str, body: BarcodePreview, response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    receipt, sku = service.context(db, user['tenant_id'], identity)
    response.headers['Cache-Control'] = 'no-store'
    return {**service.barcode_preview(sku, body.barcode), 'receipt_version': receipt.version, 'sku_version': sku.version,
        'dry_run': True, 'external_verified': False}


@router.post('/{identity}/record', status_code=201)
def record(identity: str, body: Record, response: Response, user=Depends(require('procurement.write')), db=Depends(db_session)):
    try:
        result = service.record(db, user, identity, body)
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Конфликт доказательства; повторите тот же ключ или обновите акт') from None
    if result['replayed']: response.status_code = 200
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.get('/{identity}/photos/{attachment_id}/download')
def download(identity: str, attachment_id: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    service.context(db, user['tenant_id'], identity)
    row = db.scalar(select(Attachment).where(Attachment.id == attachment_id, Attachment.tenant_id == user['tenant_id'],
        Attachment.object_type == 'receipt', Attachment.object_id == identity))
    if row is None: raise HTTPException(404, 'Фото акта недоступно')
    if len(row.data) != row.size or hashlib.sha256(row.data).hexdigest() != row.sha256:
        raise HTTPException(409, 'Контрольная сумма фото не совпадает')
    return Response(row.data, media_type=row.mime_type, headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'; sandbox", 'Content-Disposition': "attachment; filename=\"receipt-photo\"; filename*=UTF-8''"+quote(row.file_name,safe='')})
