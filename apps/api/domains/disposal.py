from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..models import SKU, now
from ..workspace_models import Receipt, PurchaseOrder
from ..disposal_models import InventoryDisposal
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import owned, claim, exception_task, resolve_task

router = APIRouter(tags=['inventory-disposal'])


class DisposalInput(BaseModel):
    reference: str = Field(min_length=3, max_length=120, pattern=r'^\S(?:.*\S)?$')
    receipt_id: str
    receipt_version: int = Field(ge=1)
    quantity: int = Field(ge=1, le=10000000)
    reason: str = Field(min_length=3, max_length=2000, pattern=r'^\S(?:.*\S)?$')
    disposition: Literal['destruction', 'supplier_return', 'other']


class DisposalAction(BaseModel):
    version: int = Field(ge=1)
    action: Literal['approve', 'reject', 'execute']
    reason: str = Field(min_length=3, max_length=2000, pattern=r'^\S(?:.*\S)?$')
    execution_reference: str = Field(default='', max_length=200)


def payload(row):
    return {key: getattr(row, key) for key in ('id', 'reference', 'receipt_id', 'sku_id',
        'quantity', 'reason', 'disposition', 'receipt_version', 'status', 'version',
        'decision_reason', 'approved_by', 'execution_reference', 'executed_by', 'history', 'created_at')}


def lock_lot(db, receipt_id, tenant):
    sku_id = db.scalar(select(PurchaseOrder.sku_id).join(Receipt,
        (Receipt.order_id == PurchaseOrder.id) & (Receipt.tenant_id == PurchaseOrder.tenant_id))
        .where(Receipt.id == receipt_id, Receipt.tenant_id == tenant))
    if sku_id is None:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    return owned(db, SKU, sku_id, tenant), owned(db, Receipt, receipt_id, tenant)


def eligible(lot, quantity, version):
    if lot.version != version:
        raise HTTPException(409, 'Партия изменилась; создайте новую заявку с актуальным остатком')
    if not lot.quarantined and lot.expires_on > now().date():
        raise HTTPException(422, 'Списание доступно только для карантина или истёкшей партии')
    if lot.remaining < quantity:
        raise HTTPException(422, 'Количество превышает остаток партии')


@router.get('/inventory/disposals')
def disposals(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return [payload(r) for r in db.scalars(select(InventoryDisposal)
        .where(InventoryDisposal.tenant_id == user['tenant_id']).order_by(InventoryDisposal.created_at.desc()))]


@router.post('/inventory/disposals', status_code=201)
def create_disposal(body: DisposalInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    # Receipt changes, issuance and disposal all acquire SKU before Receipt.
    sku, lot = lock_lot(db, body.receipt_id, user['tenant_id'])
    existing = db.scalar(select(InventoryDisposal).where(InventoryDisposal.tenant_id == user['tenant_id'],
        InventoryDisposal.reference == body.reference))
    if existing:
        if any(getattr(existing, k) != v for k, v in body.model_dump().items()):
            raise HTTPException(409, 'Номер заявки уже использован с другими данными')
        return {**payload(existing), 'unchanged': True}
    eligible(lot, body.quantity, body.receipt_version)
    row = InventoryDisposal(tenant_id=user['tenant_id'], sku_id=sku.id, **body.model_dump())
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Номер заявки уже использован; обновите страницу')
    row.history = [{'action': 'created', 'actor': user['id'], 'at': now().isoformat(), 'reason': body.reason}]
    exception_task(db, user['tenant_id'], 'inventory_disposal_approve', row.id,
        f'Рассмотреть списание {row.quantity} ед. партии {lot.lot}', 'head')
    log(db, user, 'inventory.disposal_created', {'id': row.id, **body.model_dump()})
    db.commit()
    return {**payload(row), 'unchanged': False}


@router.patch('/inventory/disposals/{disposal_id}')
def disposal_action(disposal_id: str, body: DisposalAction,
                    user=Depends(require('procurement.write')), db=Depends(db_session)):
    if not set(user['roles']) & {'head', 'admin'}:
        raise HTTPException(403, 'Списание согласует и фиксирует руководитель')
    receipt_id = db.scalar(select(InventoryDisposal.receipt_id).where(
        InventoryDisposal.id == disposal_id, InventoryDisposal.tenant_id == user['tenant_id']))
    if receipt_id is None:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    sku, lot = lock_lot(db, receipt_id, user['tenant_id'])
    row = owned(db, InventoryDisposal, disposal_id, user['tenant_id'])
    if row.version != body.version:
        raise HTTPException(409, 'Заявка изменилась. Обновите страницу')
    if row.status in {'executed', 'rejected'}:
        raise HTTPException(422, 'Заявка закрыта и неизменяема')
    if body.action == 'approve' and row.status != 'pending':
        raise HTTPException(422, 'Согласование доступно для ожидающей заявки')
    if body.action == 'execute' and row.status != 'approved':
        raise HTTPException(422, 'Сначала согласуйте списание')
    if body.action in {'approve', 'execute'}:
        eligible(lot, row.quantity, row.receipt_version)
    if body.action == 'execute' and len(body.execution_reference.strip()) < 3:
        raise HTTPException(422, 'Укажите номер подтверждающего документа')
    claim(db, row, body.version)
    if body.action == 'execute':
        changed = db.execute(update(SKU).where(SKU.id == sku.id, SKU.tenant_id == user['tenant_id'],
            SKU.stock >= row.quantity).values(stock=SKU.stock-row.quantity),
            execution_options={'synchronize_session': False})
        if not changed.rowcount:
            raise HTTPException(409, 'Физический остаток товара меньше списания')
        changed = db.execute(update(Receipt).where(Receipt.id == lot.id, Receipt.tenant_id == user['tenant_id'],
            Receipt.version == row.receipt_version, Receipt.remaining >= row.quantity,
            (Receipt.quarantined.is_(True) | (Receipt.expires_on <= now().date())))
            .values(remaining=Receipt.remaining-row.quantity, version=Receipt.version+1),
            execution_options={'synchronize_session': False})
        if not changed.rowcount:
            raise HTTPException(409, 'Партия изменилась; списание отменено')
        row.status = 'executed'
        row.executed_by = user['id']
        row.execution_reference = body.execution_reference.strip()
        resolve_task(db, user['tenant_id'], 'inventory_disposal_execute', row.id)
        db.refresh(lot)
        if lot.remaining == 0:
            resolve_task(db, user['tenant_id'], 'lot_quarantine', lot.id)
    elif body.action == 'approve':
        row.status = 'approved'
        row.approved_by = user['id']
        resolve_task(db, user['tenant_id'], 'inventory_disposal_approve', row.id)
        exception_task(db, user['tenant_id'], 'inventory_disposal_execute', row.id,
            f'Подтвердить списание {row.quantity} ед. партии {lot.lot}', 'head')
    else:
        row.status = 'rejected'
        for source in ('inventory_disposal_approve', 'inventory_disposal_execute'):
            resolve_task(db, user['tenant_id'], source, row.id)
    row.decision_reason = body.reason
    row.history = [*row.history, {'action': body.action, 'actor': user['id'], 'at': now().isoformat(),
        'reason': body.reason, 'execution_reference': row.execution_reference}]
    log(db, user, 'inventory.disposal_'+body.action, {'id': row.id, 'quantity': row.quantity,
        'receipt_id': lot.id, 'version': row.version, 'reason': body.reason,
        'execution_reference': row.execution_reference})
    db.commit()
    return payload(row)
