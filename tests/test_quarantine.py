from datetime import timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.security import actor, ROLES, PERMISSIONS
from apps.api.workspace_models import Receipt, InventoryIssue, PurchaseOrder
from apps.api.warehouse_stock_models import InventoryExpectedMovement, WarehouseStockSnapshot
from test_api import client, login
from test_workspace import supplier, sku


def account_receipt(client, identity):
    """FEFO fixtures describe a receipt already reconciled with a full snapshot."""
    with Session(app.state.engine) as db:
        snapshot = WarehouseStockSnapshot(tenant_id='demo',as_of=now().date(),source='fixture',
            payload_hash=identity,row_count=0,total=0,author='quarantine-fixture')
        db.add(snapshot);db.flush()
        movement = db.scalar(select(InventoryExpectedMovement).where(InventoryExpectedMovement.reference == identity))
        movement.accounted_snapshot_id = snapshot.id
        movement.accounted_by = 'quarantine-fixture'
        db.commit()


def setup_lot(client, days=30):
    login(client)
    product = sku(client)
    supplier_id = supplier(client)
    with Session(app.state.engine) as db:
        order = PurchaseOrder(tenant_id='demo', supplier_id=supplier_id, sku_id=product['id'],
                              quantity=10, unit_cost=1, expected_on=now().date(), status='received')
        db.add(order)
        db.flush()
        receipt = Receipt(tenant_id='demo', order_id=order.id, remaining=10, received=10, defective=0,
                          expires_on=now().date() + timedelta(days=days), lot='LOT-30', note='')
        db.add(receipt)
        db.flush()
        identity = receipt.id
        db.add(InventoryExpectedMovement(tenant_id='demo', sku_id=product['id'], kind='receipt',
                                         reference=identity, quantity=10))
        db.commit()
    account_receipt(client, identity)
    return product, identity


def change(client, lot, version=1, active=True, reason='Проверка качества'):
    return client.put(f'/v3/supply/procurement/inventory/lots/{lot}/quarantine', json={
        'version': version, 'active': active, 'reason': reason})


def test_issue_conditional_update_rejects_quarantined_allocation_and_rolls_back(client, monkeypatch):
    product, lot = setup_lot(client)
    assert change(client, lot).status_code == 200
    # Simulate a stale allocation handed to the write path. Even if planning
    # supplied it, the conditional decrement must reject a quarantined row.
    from apps.api.domains import supply
    monkeypatch.setattr(supply, 'lot_plan', lambda *args: ([{'receipt_id': lot, 'lot': 'LOT-30', 'expires_on': str(now().date()+timedelta(days=30)), 'quantity': 1}], 0))
    with Session(app.state.engine) as db:
        before = db.get(SKU, product['id']).stock
    result = client.post('/v3/supply/procurement/inventory/issues', json={'reference': 'STALE-LOT', 'sku_id': product['id'], 'quantity': 1, 'purpose': 'Проверка гонки выдачи'})
    assert result.status_code == 409, result.text
    with Session(app.state.engine) as db:
        assert db.get(SKU, product['id']).stock == before
        assert db.get(Receipt, lot).remaining == 10
        assert db.scalar(select(InventoryIssue)) is None


@pytest.mark.parametrize('role', ROLES)
def test_quarantine_permissions(client, role):
    product, lot = setup_lot(client)
    login(client, role)
    assert client.get('/v3/supply/procurement/inventory/quarantine').status_code == (200 if 'procurement.read' in PERMISSIONS[role] else 403)
    assert change(client, lot).status_code == (200 if 'procurement.write' in PERMISSIONS[role] else 403)


def test_quarantine_tenant_isolation(client):
    product, lot = setup_lot(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get('/v3/supply/procurement/inventory/quarantine').json() == []
    assert change(client, lot).status_code == 404
    with Session(app.state.engine) as db:
        assert not db.get(Receipt, lot).quarantined
        assert db.scalar(select(Task).where(Task.source == 'lot_quarantine')) is None
