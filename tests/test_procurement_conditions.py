"""Purchasing constraints follow explicit current SKU sources, not supplier defaults."""
from datetime import timedelta
from uuid import uuid4
from types import SimpleNamespace
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import SKU
from apps.api.workspace_models import Supplier, PurchaseOrder
from apps.api.supplier_sku_models import SupplierSKUCondition as Binding, SKUProcurementParameter as Parameter
from apps.api.services.marketplace_reports import today
from apps.api.services.procurement_conditions import merge


def parameter(client, sku, supplier, **extra):
    response = client.post('/v3/supply/procurement/parameters/batch', json={'items': [{'sku_id': sku['id'], 'supplier_id': supplier, 'version': 0,
        'production_days': 3, 'delivery_days': 1, 'moq': 100, 'pack_units': 12, 'safety_days': 7, 'shelf_life_days': 180,
        'unit_price': '7.00', 'source_ref': 'Synthetic current purchase specification', 'effective_on': str(today()), **extra}]})
    assert response.status_code == 200, response.text
    return response.json()


def test_pure_merge_keeps_missing_and_excluded_values_unknown():
    sku = SimpleNamespace(id='sku', version=1, status='active')
    supplier = SimpleNamespace(id='supplier', version=1, status='active', moq=999, pack_size=999, lead_days=999)
    source = {'kind': 'supplier_sku', 'id': 'source', 'version': 1, 'state': 'future', 'values': {'moq': 100, 'pack_size': 12, 'lead_days': 4}}
    result = merge(sku, supplier, [source], today())
    assert not result['ready'] and result['moq'] is result['pack_size'] is result['lead_days'] is None




import pytest  # noqa: E402
