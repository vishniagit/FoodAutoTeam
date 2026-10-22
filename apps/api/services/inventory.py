"""Physical stock and unavailable tracked lots, without double counting."""
from sqlalchemy import select
from ..workspace_models import Receipt, PurchaseOrder
from ..models import now


def stock_summary(db, tenant, sku, today=None):
    lots = db.scalars(select(Receipt).join(PurchaseOrder,
        (PurchaseOrder.id == Receipt.order_id) & (PurchaseOrder.tenant_id == Receipt.tenant_id))
        .where(Receipt.tenant_id == tenant, PurchaseOrder.sku_id == sku.id, Receipt.remaining > 0)).all()
    return summarize_lots(sku, lots, today or now().date())


def summarize_lots(sku, lots, today):
    """Identical lot arithmetic for individual checks and batch readiness."""
    excluded = sum(lot.remaining for lot in lots if lot.quarantined or lot.expires_on <= today)
    return {'physical': sku.stock, 'available': max(0, sku.stock - excluded),
            'unavailable': excluded, 'tracked': sum(lot.remaining for lot in lots),
            'quarantined': sum(lot.remaining for lot in lots if lot.quarantined),
            'expired': sum(lot.remaining for lot in lots if lot.expires_on <= today),
            'consistent': sum(lot.remaining for lot in lots) <= sku.stock,
            'note': 'Из физического остатка исключены карантин и просроченные партии без двойного вычета. Непартийный остаток требует сверки; вместимость по сроку рассчитывается по физическому запасу.'}
