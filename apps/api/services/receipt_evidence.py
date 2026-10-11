"""Manual receipt evidence; callers own transaction/commit. No stock mutation."""
from datetime import timezone
import hashlib
import json
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import defer, load_only
from ..attachment_models import Attachment
from ..models import SKU
from ..receipt_evidence_models import ReceiptEvidence
from ..workspace_models import PurchaseOrder, Receipt
from .attachments import decode_file
from .audit import log
from .operations import claim

MAX_ITEMS = 100
SKU_FIELDS = (SKU.id, SKU.code, SKU.name, SKU.ean, SKU.version)


def context(db, tenant, identity, *, lock=False):
    query = select(Receipt, SKU).options(load_only(*SKU_FIELDS, raiseload=True)).join(PurchaseOrder,
        (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id)).join(SKU,
        (SKU.id == PurchaseOrder.sku_id) & (SKU.tenant_id == Receipt.tenant_id)).where(Receipt.tenant_id == tenant, Receipt.id == identity)
    row = db.execute(query).first()
    if row is None:
        raise HTTPException(404, 'Акт приёмки недоступен в вашей организации')
    receipt, sku = row
    if lock:
        # Same SKU -> Receipt order as quarantine/issuance; never lock order after receipt.
        sku = db.scalar(select(SKU).options(load_only(*SKU_FIELDS, raiseload=True)).where(SKU.tenant_id == tenant,
            SKU.id == sku.id).with_for_update().execution_options(populate_existing=True))
        receipt = db.scalar(select(Receipt).where(Receipt.tenant_id == tenant, Receipt.id == identity)
            .with_for_update().execution_options(populate_existing=True))
        checked = db.execute(query.execution_options(populate_existing=True)).first()
        if sku is None or receipt is None or checked is None or checked[1].id != sku.id:
            raise HTTPException(409, 'Связь акта изменилась; обновите страницу')
    return receipt, sku


def info(receipt, sku):
    return {'receipt_id': receipt.id, 'receipt_version': receipt.version, 'order_id': receipt.order_id,
        'sku_id': sku.id, 'sku_version': sku.version, 'sku_code': sku.code, 'sku_name': sku.name, 'registered_ean': sku.ean,
        'lot': receipt.lot, 'received': receipt.received, 'defective': receipt.defective,
        'expires_on': receipt.expires_on.isoformat(), 'remaining': receipt.remaining, 'quarantined': receipt.quarantined}


def barcode_preview(sku, barcode):
    from ..domains.catalog import ProductInput
    if barcode == '':
        return {'state': 'invalid', 'matched': False, 'reason': 'ean13_required', 'format': 'EAN-13'}
    try:
        ProductInput.validate_ean(barcode)
    except ValueError:
        return {'state': 'invalid', 'matched': False, 'reason': 'invalid_ean13', 'format': 'EAN-13'}
    if not sku.ean:
        return {'state': 'unavailable', 'matched': False, 'reason': 'sku_ean_missing', 'format': 'EAN-13'}
    matched = barcode == sku.ean
    return {'state': 'matched' if matched else 'mismatch', 'matched': matched,
        'reason': None if matched else 'different_registered_sku_ean', 'format': 'EAN-13'}


def data(row):
    return {'id': row.id, 'receipt_id': row.receipt_id, 'attachment_id': row.attachment_id,
        'snapshot': row.snapshot, 'note': row.note, 'creator': row.creator, 'created_at': row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at.astimezone(timezone.utc)}


def record(db, user, identity, body):
    # Authoritative access is checked by the route on EVERY replay.
    context(db, user['tenant_id'], identity)
    photo = None
    if body.content_base64 is not None:
        if body.mime_type not in {'image/png', 'image/jpeg'}:
            raise HTTPException(422, 'Для фото разрешены только PNG/JPEG')
        photo = decode_file(body.file_name, body.mime_type, body.content_base64)
    payload = body.model_dump(exclude={'content_base64'})
    payload['photo_sha256'] = photo[1] if photo else None
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    previous = db.scalar(select(ReceiptEvidence).where(ReceiptEvidence.tenant_id == user['tenant_id'],
        ReceiptEvidence.receipt_id == identity, ReceiptEvidence.idempotency_key == body.idempotency_key))
    if previous:
        if previous.payload_hash != request_hash:
            raise HTTPException(409, 'Ключ доказательства использован для других данных')
        return {'evidence': data(previous), 'replayed': True}
    receipt, sku = context(db, user['tenant_id'], identity, lock=True)
    if receipt.version != body.receipt_version or sku.version != body.sku_version:
        raise HTTPException(409, 'Акт или SKU изменился; обновите исходные данные')
    if db.scalar(select(ReceiptEvidence.id).where(ReceiptEvidence.tenant_id == user['tenant_id'],
        ReceiptEvidence.receipt_id == identity).offset(MAX_ITEMS - 1).limit(1)):
        raise HTTPException(422, 'Предел доказательств акта достигнут')
    barcode = barcode_preview(sku, body.barcode) if body.barcode is not None else None
    if barcode is not None and not barcode['matched']:
        raise HTTPException(422, 'EAN-13 не совпадает с зарегистрированным SKU; фото можно сохранить отдельно без утверждения штрихкода')
    # SQLite ignores FOR UPDATE. A conditional no-op write both guards the SKU
    # revision and holds its write lock until the receipt/evidence transaction ends.
    guarded = db.execute(update(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku.id,
        SKU.version == body.sku_version).values(version=SKU.version, updated_at=SKU.updated_at),
        execution_options={'synchronize_session': False})
    if not guarded.rowcount:
        raise HTTPException(409, 'SKU изменился; повторите проверку EAN-13')
    checked_receipt, checked_sku = context(db, user['tenant_id'], identity)
    if checked_sku.id != sku.id or checked_sku.version != body.sku_version or checked_receipt.version != body.receipt_version:
        raise HTTPException(409, 'Связь акта или исходная версия изменилась')
    claim(db, receipt, body.receipt_version)
    attachment = None
    if photo:
        attachment = db.scalar(select(Attachment).options(defer(Attachment.data)).where(Attachment.tenant_id == user['tenant_id'],
            Attachment.object_type == 'receipt', Attachment.object_id == identity, Attachment.sha256 == photo[1]))
        if attachment is None:
            attachment = Attachment(tenant_id=user['tenant_id'], object_type='receipt', object_id=identity, object_version=receipt.version,
                file_name=body.file_name, mime_type=body.mime_type, size=len(photo[0]), sha256=photo[1], data=photo[0], note=body.note,
                creator=user['id'])
            db.add(attachment); db.flush()
    row = ReceiptEvidence(tenant_id=user['tenant_id'], receipt_id=identity, idempotency_key=body.idempotency_key,
        payload_hash=request_hash, attachment_id=attachment.id if attachment else None, note=body.note, creator=user['id'],
        snapshot={**info(receipt, sku), 'barcode': body.barcode, 'barcode_verified': bool(barcode and barcode['matched']),
            'validation': 'ean13_checksum_and_current_registered_sku_only', 'photo_sha256': photo[1] if photo else None,
            'external_verified': False, 'stock_movement': False})
    db.add(row); db.flush()
    log(db, user, 'receipt.evidence_recorded', {'evidence_id': row.id, 'receipt_id': identity,
        'receipt_version': receipt.version, 'attachment_id': row.attachment_id, 'barcode_verified': row.snapshot['barcode_verified']})
    return {'evidence': data(row), 'replayed': False}
