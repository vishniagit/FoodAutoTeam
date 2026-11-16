import pytest
from sqlalchemy import select, event
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, Audit, now
from apps.api.workspace_models import Receipt
from apps.api.disposal_models import InventoryDisposal
from apps.api.security import actor, ROLES, PERMISSIONS
from apps.api.warehouse_stock_models import InventoryExpectedMovement
from test_api import client, login
from test_quarantine import setup_lot, change


def request(client, lot, version=2, quantity=4, reference='DISPOSAL-001'):
    return client.post('/inventory/disposals', json={'receipt_id': lot, 'receipt_version': version,
        'quantity': quantity, 'reference': reference, 'reason': 'Подтверждённый дефект партии',
        'disposition': 'destruction'})


def action(client, row, action='approve', version=1, **extra):
    return client.patch('/inventory/disposals/'+row['id'], json={'version': version,
        'action': action, 'reason': 'Проверено ответственным лицом', **extra})


def quarantined(client):
    product, lot = setup_lot(client)
    assert change(client, lot).status_code == 200
    return product, lot


def test_disposal_partial_atomic_once_and_history(client):
    product, lot = quarantined(client)
    stock = next(s['stock'] for s in client.get('/catalog').json() if s['id'] == product['id'])
    row = request(client, lot).json()
    assert row['status'] == 'pending'
    assert request(client, lot).json()['unchanged']
    assert request(client, lot, quantity=5).status_code == 409
    assert action(client, row, 'execute', execution_reference='ACT-001').status_code == 422
    assert action(client, row).json()['version'] == 2
    assert next(s['stock'] for s in client.get('/catalog').json() if s['id'] == product['id']) == stock
    assert action(client, row, 'execute', 2).status_code == 422
    done = action(client, row, 'execute', 2, execution_reference='ACT-001')
    assert done.status_code == 200, done.text
    assert done.json()['status'] == 'executed'
    assert [e['action'] for e in done.json()['history']] == ['created', 'approve', 'execute']
    assert action(client, row, 'execute', 2, execution_reference='ACT-001').status_code == 409
    assert action(client, row, 'reject', 3).status_code == 422
    with Session(app.state.engine) as db:
        assert db.get(SKU, product['id']).stock == stock
        movement = db.scalar(select(InventoryExpectedMovement).where(InventoryExpectedMovement.reference == row['id']))
        assert movement.quantity == -4 and movement.accounted_snapshot_id is None
        receipt = db.get(Receipt, lot)
        assert (receipt.remaining, receipt.version, receipt.quarantined) == (6, 3, True)
        assert len(list(db.scalars(select(InventoryDisposal)))) == 1
        assert all(t.status == 'done' for t in db.scalars(select(Task).where(Task.object_ref == row['id'])))
        assert db.scalar(select(Task).where(Task.source == 'lot_quarantine')).status == 'open'
        assert len(list(db.scalars(select(Audit).where(Audit.action.like('inventory.disposal_%'))))) == 3


def test_disposal_full_closes_quarantine_task(client):
    product, lot = quarantined(client)
    row = request(client, lot, quantity=10).json()
    assert action(client, row).status_code == 200
    assert action(client, row, 'execute', 2, execution_reference='ACT-FULL').status_code == 200
    with Session(app.state.engine) as db:
        assert db.get(Receipt, lot).remaining == 0
        assert db.scalar(select(Task).where(Task.source == 'lot_quarantine')).status == 'done'


def test_good_stock_rejected_expired_stock_allowed_and_quantity_bounds(client):
    product, lot = setup_lot(client)
    assert request(client, lot, version=1).status_code == 422
    with Session(app.state.engine) as db:
        db.get(Receipt, lot).expires_on = now().date()
        db.commit()
    assert request(client, lot, version=1, quantity=11).status_code == 422
    assert request(client, lot, version=1, quantity=0).status_code == 422
    assert request(client, lot, version=1).status_code == 201


def test_changed_lot_blocks_execution_can_reject_and_recreate(client):
    product, lot = quarantined(client)
    row = request(client, lot).json()
    assert action(client, row).status_code == 200
    assert change(client, lot, 2, False, 'Подтверждено годное качество').status_code == 200
    assert action(client, row, 'execute', 2, execution_reference='ACT-STALE').status_code == 409
    assert action(client, row, 'reject', 2).status_code == 200
    assert change(client, lot, 3, True, 'Повторная проверка качества').status_code == 200
    assert request(client, lot, version=4, reference='DISPOSAL-NEW').status_code == 201
    with Session(app.state.engine) as db:
        assert db.get(Receipt, lot).remaining == 10


def test_disposal_records_expected_movement_without_overwriting_onec_stock(client):
    product, lot = quarantined(client)
    row = request(client, lot).json()
    assert action(client, row).status_code == 200
    with Session(app.state.engine) as db:
        db.get(SKU, product['id']).stock = 0
        db.commit()
    assert action(client, row, 'execute', 2, execution_reference='ACT-LOW').status_code == 200
    with Session(app.state.engine) as db:
        assert db.get(SKU, product['id']).stock == 0
        assert db.get(Receipt, lot).remaining == 6
        current = db.get(InventoryDisposal, row['id'])
        assert (current.status, current.version, len(current.history)) == ('executed', 3, 3)
        assert db.scalar(select(Task).where(Task.source == 'inventory_disposal_execute')).status == 'done'


def test_disposal_multiple_requests_stale_after_first_execution(client):
    product, lot = quarantined(client)
    first = request(client, lot).json()
    second = request(client, lot, reference='DISPOSAL-002').json()
    assert action(client, first).status_code == 200
    assert action(client, second).status_code == 200
    assert action(client, first, 'execute', 2, execution_reference='ACT-FIRST').status_code == 200
    assert action(client, second, 'execute', 2, execution_reference='ACT-SECOND').status_code == 409
    assert client.get('/inventory/disposals').json()[0]['status'] == 'approved'


def test_receipt_cas_failure_rolls_back_already_decremented_sku(client):
    product, lot = quarantined(client)
    row = request(client, lot).json()
    assert action(client, row).status_code == 200
    with Session(app.state.engine) as db:
        stock = db.get(SKU, product['id']).stock
    injected = False
    def stale_receipt(conn, cursor, statement, parameters, context, executemany):
        nonlocal injected
        if not injected and statement.startswith('UPDATE receipts SET ') and 'remaining=' in statement:
            injected = True
            conn.exec_driver_sql('UPDATE receipts SET version = version + 1 WHERE id = ?', (lot,))
    event.listen(app.state.engine, 'before_cursor_execute', stale_receipt)
    try:
        result = action(client, row, 'execute', 2, execution_reference='ACT-RACE')
        assert result.status_code == 409, result.text
        assert injected
    finally:
        event.remove(app.state.engine, 'before_cursor_execute', stale_receipt)
    with Session(app.state.engine) as db:
        assert db.get(SKU, product['id']).stock == stock
        assert (db.get(Receipt, lot).remaining, db.get(Receipt, lot).version) == (10, 2)
        assert db.get(InventoryDisposal, row['id']).status == 'approved'


@pytest.mark.parametrize('role', ROLES)
def test_disposal_role_permissions(client, role):
    product, lot = quarantined(client)
    row = request(client, lot).json()
    login(client, role)
    assert client.get('/inventory/disposals').status_code == (200 if 'procurement.read' in PERMISSIONS[role] else 403)
    assert request(client, lot, reference='ROLE-REQUEST').status_code == (201 if 'procurement.write' in PERMISSIONS[role] else 403)
    assert action(client, row).status_code == (200 if role in {'head', 'admin'} else 403)


def test_disposal_tenant_isolation(client):
    product, lot = quarantined(client)
    row = request(client, lot).json()
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    assert client.get('/inventory/disposals').json() == []
    assert request(client, lot).status_code == 404
    assert action(client, row).status_code == 404


def test_disposal_rejection_closes_task_and_stale_action(client):
    product, lot = quarantined(client)
    row = request(client, lot).json()
    assert action(client, row, 'reject').json()['status'] == 'rejected'
    assert action(client, row).status_code == 409
    with Session(app.state.engine) as db:
        assert db.get(Receipt, lot).remaining == 10
        assert db.scalar(select(Task).where(Task.source == 'inventory_disposal_approve')).status == 'done'
