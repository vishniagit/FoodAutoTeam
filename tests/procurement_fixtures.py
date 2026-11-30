"""Explicit synthetic procurement statements for tests that execute orders."""
from datetime import date
from apps.api.supplier_sku_models import SKUProcurementParameter


def register(db, tenant, sku_id, supplier_id, *, lead=7, moq=10, pack=5, safety=7, shelf=180):
    row = SKUProcurementParameter(tenant_id=tenant, sku_id=sku_id, supplier_id=supplier_id, version=1,
        production_days=lead, delivery_days=0, moq=moq, pack_units=pack, safety_days=safety,
        shelf_life_days=shelf, source_ref='Explicit synthetic purchasing specification', effective_on=date(2000, 1, 1))
    db.add(row)
    return row
