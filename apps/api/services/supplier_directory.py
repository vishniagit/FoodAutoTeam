"""Page-local registered receipt facts, without financial or contact projections."""
from decimal import Decimal
from sqlalchemy import case, func, select
from ..workspace_models import PurchaseOrder, Receipt, Supplier

FIELDS = ('id', 'name', 'country', 'language', 'status', 'lead_days', 'moq', 'pack_size', 'version')


def present(db, user, suppliers):
    if not suppliers: return []
    tenant = user['tenant_id']
    facts = db.execute(select(Supplier.id,
        func.count(Receipt.id).label('receipt_count'), func.sum(Receipt.received).label('received'),
        func.sum(Receipt.defective).label('defective'), func.max(Receipt.updated_at).label('last_receipt_at'),
        func.sum(case(((Receipt.received < 0) | (Receipt.defective < 0) | (Receipt.defective > Receipt.received), 1), else_=0)).label('invalid'))
        .select_from(Receipt).join(PurchaseOrder, Receipt.order_id == PurchaseOrder.id)
        .join(Supplier, PurchaseOrder.supplier_id == Supplier.id)
        .where(Receipt.tenant_id == tenant, PurchaseOrder.tenant_id == tenant, Supplier.tenant_id == tenant,
               Supplier.id.in_([row.id for row in suppliers])).group_by(Supplier.id)).mappings()
    indexed = {row['id']: row for row in facts}
    result = []
    for supplier in suppliers:
        fact = indexed.get(supplier.id)
        count = int(fact['receipt_count']) if fact else 0
        received = int(fact['received']) if fact else 0
        defective = int(fact['defective']) if fact else 0
        state = 'no_data' if not fact else ('invalid_source' if fact['invalid'] else ('undefined' if received == 0 else 'available'))
        rate = Decimal(defective) * 100 / Decimal(received) if state == 'available' else None
        result.append({**{key: getattr(supplier, key) for key in FIELDS},
            'received': received, 'defective': defective, 'receipt_count': count,
            'defect_pct': str(rate.quantize(Decimal('0.01'))) if rate is not None else None,
            'quality_rating': str((Decimal(100)-rate).quantize(Decimal('0.01'))) if rate is not None else None,
            'rating_state': state, 'rating_source': 'registered_receipt_units_not_external_quality_verification',
            'last_receipt_at': fact['last_receipt_at'] if fact else None})
    return result
