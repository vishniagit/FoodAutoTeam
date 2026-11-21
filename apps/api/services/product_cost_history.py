"""Batch-loaded dated COGS.

A return is reversed at the original sale basis when one confirmed cost covers
every day the sale could have happened on. Marketplaces do not report the
original sale date, so otherwise (owner decision 17.11.2026) the return is
valued at the cost in force on the return date and the SKU is listed in
``return_estimated`` so reports can say so."""
from collections import defaultdict
from decimal import Decimal
from sqlalchemy import func, select
from ..calculation_models import ProductCostVersion
from ..marketplace_work_models import MarketplaceFact as Fact


def legacy_before(rows):
    """The registered cost used before the first dated edit, frozen at that edit."""
    for row in sorted(rows, key=lambda r: r.version):
        value = (row.snapshot or {}).get('legacy_before') if row.state == 'confirmed' else None
        if value is not None: return Decimal(value)
    return None


class DatedCosts:
    def __init__(self, db, tenant, identities, *, for_returns=True):
        self.rows = defaultdict(list)
        self.raw = defaultdict(list)
        self.return_estimated = set()
        for row in db.scalars(select(ProductCostVersion).where(ProductCostVersion.tenant_id == tenant,
                ProductCostVersion.sku_id.in_(list(identities) or ['']), ProductCostVersion.state == 'confirmed')
                .order_by(ProductCostVersion.effective_on, ProductCostVersion.version)):
            self.raw[row.sku_id].append(row)
        for sku_id, rows in self.raw.items():
            # A later version with the same effective date supersedes the earlier one.
            latest = {}
            for row in rows: latest[row.effective_on] = row
            self.rows[sku_id] = sorted(latest.values(), key=lambda r: r.effective_on)
        self.first_sale = db.scalar(select(func.min(Fact.day)).where(Fact.tenant_id == tenant, Fact.kind.in_(('sales', 'finance')))) if for_returns and self.rows else None

    def basis(self, sku, day):
        """The value in force, its version, and the confirmed date sequence."""
        rows = self.rows.get(sku.id, [])
        if not rows:
            return sku.cost if sku.cost and sku.cost > 0 else None, [], None
        baseline = legacy_before(self.raw[sku.id])
        known = [row for row in rows if row.effective_on <= day]
        return known[-1].unit_cost if known else baseline, known, baseline

    def value(self, sku, day, *, returned=False):
        if sku is None: return None
        value, known, baseline = self.basis(sku, day)
        if not known: return value
        if returned:
            if baseline is not None and len({baseline, *(r.unit_cost for r in known)}) == 1: return baseline
            if baseline is None and self.first_sale and known[0].effective_on <= self.first_sale and len({row.unit_cost for row in known}) == 1:
                return known[0].unit_cost
            # The original sale date is unknown: value at the cost on the return date.
            self.return_estimated.add(sku.id)
        return value


def record_legacy_edit(db, user, sku, previous_cost=None):
    """Once a SKU uses dated costs, old editors must also append today's version."""
    from uuid import uuid4
    from .calculation_center import business_today, digest
    rows = list(db.scalars(select(ProductCostVersion).where(ProductCostVersion.tenant_id == user['tenant_id'],
                    ProductCostVersion.sku_id == sku.id).order_by(ProductCostVersion.version)))
    if not rows and not (previous_cost and previous_cost > 0): return
    unit = rows[-1].unit if rows else 'ед. каталога'
    reference = 'Ручной ввод через существующий реестр себестоимости'
    values = {'sku_id': sku.id, 'effective_on': str(business_today(db, user['tenant_id'])), 'cost': str(sku.cost), 'sku_version': sku.version}
    line = {'label': sku.name, 'kind': 'product', 'quantity': '1', 'unit_price': str(sku.cost), 'amount': str(sku.cost), 'unit': unit, 'source_ref': reference}
    baseline = {'legacy_before': str(previous_cost)} if previous_cost and previous_cost > 0 and not any(r.state == 'confirmed' for r in rows) else {}
    db.add(ProductCostVersion(tenant_id=user['tenant_id'], sku_id=sku.id, version=(rows[-1].version if rows else 0)+1,
        effective_on=business_today(db,user['tenant_id']), state='confirmed', unit=unit, currency='RUB', unit_cost=sku.cost,
        source_ref=reference, source_row_id=None, lines=[line], snapshot={'algorithm':'manual-legacy-editor-v1', 'sku_version':sku.version,
        'dependencies':[], 'source_payload':values, **baseline}, request_key=str(uuid4()), request_hash=digest(values), created_by=user['id']))
