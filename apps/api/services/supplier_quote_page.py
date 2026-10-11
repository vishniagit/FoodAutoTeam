"""Bounded quote facts and tenant-qualified labels; legacy quote money ACL."""
from decimal import Decimal, localcontext
from sqlalchemy import and_, select
from ..models import SKU
from ..workspace_models import Quote, Supplier
from .operations import money

FIELDS = ('id', 'supplier_id', 'sku_id', 'quantity', 'unit_price', 'shipping', 'duties', 'tax',
          'certification', 'currency', 'exchange_rate', 'rate_date', 'source', 'created_at')


def quote_totals(row):
    # Valid QuoteInput maxima can exceed the default 28-digit Decimal context.
    # Keep cent rounding identical while preserving every accepted source digit.
    with localcontext() as context:
        context.prec = 80
        total = money(row.unit_price * row.quantity * row.exchange_rate + row.shipping + row.duties + row.tax + row.certification)
        unit = money(total / row.quantity) if row.quantity > 0 else None
    return total, unit


def labeled(query, tenant):
    return query.outerjoin(Supplier, and_(Quote.supplier_id == Supplier.id, Supplier.tenant_id == tenant))\
        .outerjoin(SKU, and_(Quote.sku_id == SKU.id, SKU.tenant_id == tenant))


def present(db, user, records):
    if not records: return []
    query = labeled(select(Quote.id, Supplier.name.label('supplier_name'), SKU.name.label('sku_name'),
        SKU.code.label('sku_code')).select_from(Quote), user['tenant_id']).where(
            Quote.tenant_id == user['tenant_id'], Quote.id.in_([row.id for row in records]))
    labels = {row.id: dict(row._mapping) for row in db.execute(query)}
    result = []
    for row in records:
        if row.id not in labels: continue  # Mutable-row bookmark, not repeatable snapshot.
        tco, unit = quote_totals(row)
        result.append({**{key: str(getattr(row, key)) if isinstance(getattr(row, key), Decimal) else getattr(row, key) for key in FIELDS},
            **labels[row.id], 'parent_links_complete': labels[row.id]['supplier_name'] is not None and labels[row.id]['sku_code'] is not None,
            'tco_rub': str(tco), 'unit_tco': str(unit) if unit is not None else None,
            'rate_source': 'Ручной ввод; автоматический курс ЦБ не подключён'})
    return result
