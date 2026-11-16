from datetime import timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.security import actor, ROLES, PERMISSIONS
from apps.api.workspace_models import Receipt, InventoryIssue
from apps.api.warehouse_stock_models import InventoryExpectedMovement, WarehouseStockSnapshot
from test_api import client, login
from test_workspace import supplier, sku
from test_inventory import shipped, receive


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
    order = shipped(client, supplier(client), product)
    receipt = receive(client, order, 10, days=days)
    assert receipt.status_code == 201, receipt.text
    account_receipt(client, receipt.json()['id'])
    return product, receipt.json()['id']


def change(client, lot, version=1, active=True, reason='Проверка качества'):
    return client.put('/inventory/lots/'+lot+'/quarantine', json={
        'version': version, 'active': active, 'reason': reason})


def test_quarantine_keeps_stock_excludes_fefo_and_deduplicates_task(client):
    product, lot = setup_lot(client)
    before = next(s for s in client.get('/catalog').json() if s['id'] == product['id'])['stock']
    assert change(client, lot).json()['version'] == 2
    assert change(client, lot).status_code == 409
    assert change(client, lot, 2).json()['unchanged']
    assert change(client, lot, 2, reason='Дополнительная проверка').json()['version'] == 3
    rows = client.get('/inventory/quarantine').json()
    assert rows[0]['remaining'] == 10 and rows[0]['quarantined']
    assert not {'unit_cost', 'cost', 'unit_price', 'total'} & rows[0].keys()
    assert next(s for s in client.get('/catalog').json() if s['id'] == product['id'])['stock'] == before
    plan = client.get('/inventory/plan', params={'sku_id': product['id'], 'quantity': 1}).json()
    assert plan['allocations'] == [] and plan['shortage'] == 1 and not plan['available']
    issue = {'reference': 'BLOCKED-QUARANTINE', 'sku_id': product['id'], 'quantity': 1, 'purpose': 'Проверка выдачи'}
    assert client.post('/inventory/issues', json=issue).status_code == 422
    tasks = [t for t in client.get('/tasks').json() if t['source'] == 'lot_quarantine']
    assert len(tasks) == 1 and tasks[0]['role'] == 'buyer' and tasks[0]['status'] == 'open'
    assert change(client, lot, 3, False, 'Качество подтверждено').json()['version'] == 4
    assert next(t for t in client.get('/tasks').json() if t['id'] == tasks[0]['id'])['status'] == 'done'
    assert client.post('/inventory/issues', json=issue).status_code == 201
    current = client.get('/inventory/quarantine').json()[0]
    assert current['remaining'] == 9 and current['version'] == 5
    assert change(client, lot, 4).status_code == 409
    assert change(client, lot, 5).status_code == 200
    assert len([t for t in client.get('/tasks').json() if t['source'] == 'lot_quarantine']) == 2
    assert sum(t['status'] == 'open' for t in client.get('/tasks').json() if t['source'] == 'lot_quarantine') == 1


def test_quarantine_skips_earlier_lot_and_issues_later_lot(client):
    product, early = setup_lot(client, 10)
    sid = client.get('/suppliers').json()[0]['id']
    later = receive(client, shipped(client, sid, product), 10, days=60).json()['id']
    account_receipt(client, later)
    assert change(client, early).status_code == 200
    plan = client.get('/inventory/plan', params={'sku_id': product['id'], 'quantity': 10}).json()
    assert [a['receipt_id'] for a in plan['allocations']] == [later]
    assert client.post('/inventory/issues', json={'reference': 'GOOD-LATER', 'sku_id': product['id'], 'quantity': 10, 'purpose': 'Выдача годного запаса'}).status_code == 201
    lots = {r['id']: r for r in client.get('/inventory/lots').json()}
    assert lots[early]['remaining'] == 10 and lots[later]['remaining'] == 0
    assert lots[early]['quarantined']


def test_issue_conditional_update_rejects_quarantined_allocation_and_rolls_back(client, monkeypatch):
    product, lot = setup_lot(client)
    assert change(client, lot).status_code == 200
    # Simulate a stale allocation handed to the write path. Even if planning
    # supplied it, the conditional decrement must reject a quarantined row.
    from apps.api.domains import supply
    monkeypatch.setattr(supply, 'lot_plan', lambda *args: ([{'receipt_id': lot, 'lot': 'LOT-30', 'expires_on': str(now().date()+timedelta(days=30)), 'quantity': 1}], 0))
    with Session(app.state.engine) as db:
        before = db.get(SKU, product['id']).stock
    result = client.post('/inventory/issues', json={'reference': 'STALE-LOT', 'sku_id': product['id'], 'quantity': 1, 'purpose': 'Проверка гонки выдачи'})
    assert result.status_code == 409, result.text
    with Session(app.state.engine) as db:
        assert db.get(SKU, product['id']).stock == before
        assert db.get(Receipt, lot).remaining == 10
        assert db.scalar(select(InventoryIssue)) is None


def test_expired_release_blocked_reason_and_audit(client):
    product, lot = setup_lot(client)
    assert change(client, lot, reason='   ').status_code == 422
    assert change(client, lot, reason=' x ').status_code == 422
    with Session(app.state.engine) as db:
        db.get(Receipt, lot).expires_on = now().date()
        db.commit()
    assert change(client, lot).status_code == 200
    assert change(client, lot, 2, False, 'Попытка вернуть запас').status_code == 422
    assert client.get('/inventory/quarantine').json()[0]['quarantined']
    actions = [a for a in client.get('/audit').json() if a['action'] == 'inventory.quarantine_changed']
    assert len(actions) == 1
    with Session(app.state.engine) as db:
        assert db.get(Receipt, lot).version == 2


@pytest.mark.parametrize('role', ROLES)
def test_quarantine_permissions(client, role):
    product, lot = setup_lot(client)
    login(client, role)
    assert client.get('/inventory/quarantine').status_code == (200 if 'procurement.read' in PERMISSIONS[role] else 403)
    assert change(client, lot).status_code == (200 if 'procurement.write' in PERMISSIONS[role] else 403)


def test_quarantine_tenant_isolation(client):
    product, lot = setup_lot(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get('/inventory/quarantine').json() == []
    assert change(client, lot).status_code == 404
    with Session(app.state.engine) as db:
        assert not db.get(Receipt, lot).quarantined
        assert db.scalar(select(Task).where(Task.source == 'lot_quarantine')) is None
