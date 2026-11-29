"""Physical stock and unavailable tracked lots, without double counting."""
from sqlalchemy import exists, select
from ..workspace_models import Receipt, PurchaseOrder
from .marketplace_reports import today as business_today
from ..warehouse_stock_models import InventoryExpectedMovement
from .audit import log


def pending(db, tenant, sku_id=None):
    query = select(InventoryExpectedMovement).where(InventoryExpectedMovement.tenant_id == tenant,
        InventoryExpectedMovement.accounted_snapshot_id.is_(None))
    if sku_id is not None:
        query = query.where(InventoryExpectedMovement.sku_id == sku_id)
    return list(db.scalars(query))


def expect(db, user, sku_id, kind, reference, quantity):
    from .onec_stock import latest
    snapshot = latest(db, user['tenant_id'])
    row = InventoryExpectedMovement(tenant_id=user['tenant_id'], sku_id=sku_id, kind=kind,
        reference=reference, quantity=quantity, snapshot_id=snapshot.id if snapshot else None)
    db.add(row)
    log(db, user, 'inventory.awaiting_onec', {'sku_id': sku_id, 'kind': kind,
        'reference': reference, 'quantity': quantity, 'snapshot_id': row.snapshot_id})
    return row


def reconcile_lots(db, user, sku):
    """Shrink accounted lots FEFO; retain pending receipts until acknowledged."""
    protected = {m.reference for m in pending(db, user['tenant_id'], sku.id) if m.kind == 'receipt'}
    lots = list(db.scalars(select(Receipt).join(PurchaseOrder,
        (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id))
        .where(Receipt.tenant_id == user['tenant_id'], PurchaseOrder.sku_id == sku.id,
            Receipt.remaining > 0).order_by(Receipt.expires_on, Receipt.id).with_for_update(of=Receipt)))
    accounted = [r for r in lots if r.id not in protected]
    excess = max(0, sum(r.remaining for r in accounted) - sku.stock)
    changes = []
    for lot in accounted:
        reduction = min(excess, lot.remaining)
        if reduction:
            before = lot.remaining
            lot.remaining -= reduction
            lot.version += 1
            excess -= reduction
            changes.append({'receipt_id': lot.id, 'before': before, 'after': lot.remaining, 'version': lot.version})
            log(db, user, 'inventory.onec_lot_reconciled', {'receipt_id': lot.id,
                'quantity': reduction, 'remaining': lot.remaining, 'sku_id': sku.id})
    return changes


def accounted_lots(tenant):
    """Receipts represented in the 1C balance, grouped by their order's SKU."""
    movement = InventoryExpectedMovement
    return select(PurchaseOrder.sku_id, Receipt).join(PurchaseOrder,
        (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id)
        ).where(Receipt.tenant_id == tenant, ~exists().where(
        movement.tenant_id == tenant, movement.kind == 'receipt', movement.reference == Receipt.id,
        movement.sku_id == PurchaseOrder.sku_id, movement.accounted_snapshot_id.is_(None)))


def stock_summary(db, tenant, sku, today=None):
    movements = pending(db, tenant, sku.id)
    lots = [row for _, row in db.execute(accounted_lots(tenant).where(PurchaseOrder.sku_id == sku.id, Receipt.remaining > 0))]
    result = summarize_lots(sku, lots, today or business_today())
    result['pending_units'] = sum(m.quantity for m in movements)
    result['pending_movements'] = len(movements)
    return result


def summarize_lots(sku, lots, today):
    """Identical lot arithmetic for individual checks and batch readiness."""
    excluded = sum(lot.remaining for lot in lots if lot.quarantined or lot.expires_on <= today)
    return {'physical': sku.stock, 'available': max(0, sku.stock - excluded),
            'unavailable': excluded, 'tracked': sum(lot.remaining for lot in lots),
            'quarantined': sum(lot.remaining for lot in lots if lot.quarantined),
            'expired': sum(lot.remaining for lot in lots if lot.expires_on <= today),
            'consistent': sum(lot.remaining for lot in lots) <= sku.stock,
            'note': 'Из физического остатка исключены карантин и просроченные партии без двойного вычета. Непартийный остаток требует сверки; вместимость по сроку рассчитывается по физическому запасу.'}
