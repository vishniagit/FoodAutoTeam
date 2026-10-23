"""Batch-loaded dated COGS. A return needs an attributable original basis."""
from collections import defaultdict
from sqlalchemy import func, select
from ..calculation_models import ProductCostVersion
from ..marketplace_work_models import MarketplaceFact as Fact


class DatedCosts:
    def __init__(self, db, tenant, identities):
        self.rows = defaultdict(list)
        for row in db.scalars(select(ProductCostVersion).where(ProductCostVersion.tenant_id == tenant,
                ProductCostVersion.sku_id.in_(list(identities) or ['']), ProductCostVersion.state == 'confirmed')
                .order_by(ProductCostVersion.effective_on, ProductCostVersion.version)):
            self.rows[row.sku_id].append(row)
        self.first_sale = db.scalar(select(func.min(Fact.day)).where(Fact.tenant_id == tenant, Fact.kind.in_(('sales', 'finance')))) if self.rows else None

    def value(self, sku, day, *, returned=False):
        if sku is None: return None
        rows = self.rows.get(sku.id)
        if not rows: return sku.cost if sku.cost and sku.cost > 0 else None
        if returned:
            # The external reports can aggregate returns without their original
            # sale date; reverse them only when one confirmed cost covers every
            # day the sale could have happened on, never at a guessed price.
            known = [row for row in rows if row.effective_on <= day]
            if known and self.first_sale and known[0].effective_on <= self.first_sale and len({row.unit_cost for row in known}) == 1:
                return known[0].unit_cost
            return None
        chosen = next((row for row in reversed(rows) if row.effective_on <= day), None)
        return chosen.unit_cost if chosen else None


def record_legacy_edit(db, user, sku):
    """Once a SKU uses dated costs, old editors must also append today's version."""
    from uuid import uuid4
    from .calculation_center import business_today, digest
    rows = list(db.scalars(select(ProductCostVersion).where(ProductCostVersion.tenant_id == user['tenant_id'],
                    ProductCostVersion.sku_id == sku.id).order_by(ProductCostVersion.version)))
    if not rows: return
    unit = rows[-1].unit
    reference = 'Ручной ввод через существующий реестр себестоимости'
    values = {'sku_id': sku.id, 'effective_on': str(business_today(db, user['tenant_id'])), 'cost': str(sku.cost), 'sku_version': sku.version}
    line = {'label': sku.name, 'kind': 'product', 'quantity': '1', 'unit_price': str(sku.cost), 'amount': str(sku.cost), 'unit': unit, 'source_ref': reference}
    db.add(ProductCostVersion(tenant_id=user['tenant_id'], sku_id=sku.id, version=rows[-1].version+1,
        effective_on=business_today(db,user['tenant_id']), state='confirmed', unit=unit, currency='RUB', unit_cost=sku.cost,
        source_ref=reference, source_row_id=None, lines=[line], snapshot={'algorithm':'manual-legacy-editor-v1', 'sku_version':sku.version,
        'dependencies':[], 'source_payload':values}, request_key=str(uuid4()), request_hash=digest(values), created_by=user['id']))
