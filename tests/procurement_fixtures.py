"""Explicit synthetic procurement statements for tests that execute orders."""
from datetime import date
from apps.api.supplier_sku_models import SKUProcurementParameter


def register(db, tenant, sku_id, supplier_id, *, lead=7, moq=10, pack=5, safety=7, shelf=180):
    row = SKUProcurementParameter(tenant_id=tenant, sku_id=sku_id, supplier_id=supplier_id, version=1,
        production_days=lead, delivery_days=0, moq=moq, pack_units=pack, safety_days=safety,
        shelf_life_days=shelf, source_ref='Explicit synthetic purchasing specification', effective_on=date(2000, 1, 1))
    db.add(row)
    return row


def confirm(client, product, supplier):
    """A test explicitly attests the fixture's terms for this exact pair."""
    from uuid import uuid4
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.models import SKU
    from apps.api.workspace_models import Supplier
    from apps.api.supplier_sku_models import SupplierSKUCondition
    from apps.api.services.marketplace_reports import today
    identity = product['id'] if isinstance(product, dict) else product
    with Session(app.state.engine) as db:
        sku = db.get(SKU, identity)
        vendor = db.get(Supplier, supplier)
        previous = db.scalar(select(SupplierSKUCondition).where(SupplierSKUCondition.tenant_id == sku.tenant_id, SupplierSKUCondition.sku_id == sku.id, SupplierSKUCondition.supplier_id == supplier))
        body = {'version': previous.version if previous else 0, 'sku_version': sku.version, 'supplier_version': vendor.version,
            'assignment': previous.assignment if previous else 'unassigned', 'state': 'active', 'lead_days': vendor.lead_days,
            'moq': vendor.moq, 'pack_units': vendor.pack_size, 'source_ref': 'Explicit synthetic pair specification',
            'effective_on': str(today()), 'idempotency_key': str(uuid4())}
    response = client.put(f'/supplier-sku-conditions/pair/{identity}/{supplier}', json=body)
    assert response.status_code == 200, response.text
    return response.json()
