from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import PurchaseOrder, Receipt
from ..security import db_session, require
from ..services.audit import log
from ..services import calc_settings, lots_v2
from ..services.operations import claim, exception_task, owned, resolve_task

router = APIRouter(tags=['inventory-quarantine'])


class QuarantineInput(BaseModel):
    version: int = Field(ge=1)
    active: bool
    reason: str = Field(min_length=3, max_length=2000, pattern=r'^\S(?:.*\S)?$')


@router.get('/inventory/quarantine')
def quarantine_lots(user=Depends(require('procurement.read')), db=Depends(db_session)):
    # Join every relation with tenant scope; this endpoint intentionally has no costs.
    rows = db.execute(select(Receipt, SKU).join(PurchaseOrder,
        (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id))
        .join(SKU, (SKU.id == PurchaseOrder.sku_id) & (SKU.tenant_id == Receipt.tenant_id))
        .where(Receipt.tenant_id == user['tenant_id'])
        .order_by(Receipt.expires_on, Receipt.created_at, Receipt.id)).all()
    day = lots_v2.today()
    soon = calc_settings.get(db, user['tenant_id'], 'documents.lots_soon')
    return [{'id': lot.id, 'sku_id': sku.id, 'sku_code': sku.code, 'sku_name': sku.name,
             'lot': lot.lot, 'remaining': lot.remaining, 'expires_on': lot.expires_on,
             'expired': lot.expires_on <= day, 'quarantined': lot.quarantined,
             'state': lots_v2.state(lot, day, soon), 'days_left': (lot.expires_on - day).days,
             'quarantine_reason': lot.quarantine_reason, 'version': lot.version}
            for lot, sku in rows]


@router.put('/inventory/lots/{receipt_id}/quarantine')
def quarantine_change(receipt_id: str, body: QuarantineInput,
                      user=Depends(require('procurement.write')), db=Depends(db_session)):
    # Lock SKU before Receipt, matching issuance, so the two paths cannot
    # acquire their locks in opposite order. Read only IDs before taking locks.
    sku_id = db.scalar(select(PurchaseOrder.sku_id).join(Receipt,
        (Receipt.order_id == PurchaseOrder.id) & (Receipt.tenant_id == PurchaseOrder.tenant_id))
        .where(Receipt.id == receipt_id, Receipt.tenant_id == user['tenant_id']))
    if sku_id is None:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    owned(db, SKU, sku_id, user['tenant_id'])
    lot = owned(db, Receipt, receipt_id, user['tenant_id'])
    if lot.version != body.version:
        raise HTTPException(409, 'Партия изменилась. Обновите страницу')
    if not body.active and lot.expires_on <= lots_v2.today():
        raise HTTPException(422, 'Истёкшую партию нельзя вернуть в доступный запас')
    if lot.quarantined == body.active and lot.quarantine_reason == body.reason:
        return {'id': lot.id, 'version': lot.version, 'quarantined': lot.quarantined, 'unchanged': True}
    claim(db, lot, body.version)
    lot.quarantined = body.active
    lot.quarantine_reason = body.reason
    if body.active:
        exception_task(db, user['tenant_id'], 'lot_quarantine', lot.id,
                       f'Проверить карантин партии {lot.lot}', 'buyer')
    else:
        resolve_task(db, user['tenant_id'], 'lot_quarantine', lot.id)
    log(db, user, 'inventory.quarantine_changed', {'receipt_id': lot.id,
        'active': body.active, 'reason': body.reason, 'version': lot.version})
    db.commit()
    return {'id': lot.id, 'version': lot.version, 'quarantined': lot.quarantined, 'unchanged': False}
