from datetime import timedelta
import pytest
from sqlalchemy import select, create_engine, text
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.services.marketplace_reports import today
from apps.api.security import actor
from apps.api.workspace_models import Receipt, InventoryIssue
from test_api import client, login
from test_workspace import supplier, sku
from apps.api.services.event_worker import operations_tick


def shipped(client, sid, product):
    from procurement_fixtures import confirm
    confirm(client,product,sid)
    order = client.post('/purchase-orders', json={'supplier_id': sid, 'sku_id': product['id'], 'quantity': 10, 'unit_cost': '100', 'expected_on': str(today())}).json()
    assert client.patch('/purchase-orders/'+order['id'], json={'version': 1, 'action': 'approve'}).status_code == 200
    assert client.patch('/purchase-orders/'+order['id'], json={'version': 2, 'action': 'ship'}).status_code == 200
    return order['id']


def receive(client, order, quantity, version=3, days=30, close=True, defective=0):
    return client.post('/purchase-orders/'+order+'/receipt', json={'version': version, 'received': quantity, 'defective': defective, 'lot': 'LOT-'+str(days), 'expires_on': str(today()+timedelta(days=days)), 'close_order': close})



def account_receipts(client):
    from apps.api.warehouse_stock_models import InventoryExpectedMovement
    with Session(app.state.engine) as db:
        pending = list(db.scalars(select(InventoryExpectedMovement).where(InventoryExpectedMovement.kind=='receipt', InventoryExpectedMovement.accounted_snapshot_id.is_(None))))
        skus = list(db.scalars(select(SKU).where(SKU.tenant_id=='demo')))
        rows = [{'code': s.code, 'quantity': s.stock+sum(m.quantity for m in pending if m.sku_id==s.id)} for s in skus]
        identities = [m.id for m in pending]
    loaded = client.post('/v2/supply/warehouse/rows', json={'as_of': str(today()), 'rows': rows})
    assert loaded.status_code == 200, loaded.text
    for identity in identities:
        response=client.post('/v3/supply/warehouse/movements/'+identity+'/accounted', json={'snapshot_id': loaded.json()['snapshot_id'], 'reason': 'Тест: отражено в 1С'})
        assert response.status_code == 200, response.text


def test_partial_receipts_totals_rating_and_final_shortage(client):
    login(client)
    sid, product = supplier(client), sku(client)
    order = shipped(client, sid, product)
    first = receive(client, order, 4, close=False, defective=1)
    assert first.status_code == 201, first.text
    assert first.json()['outstanding'] == 6 and first.json()['status'] == 'in_transit'
    assert receive(client, order, 4, close=False).status_code == 409
    assert receive(client, order, 7, version=4, close=False).status_code == 422
    assert not any(t['source'] == 'acceptance_mismatch' for t in client.get('/tasks').json())
    assert receive(client, order, 5, version=4).json()['status'] == 'received'
    row = next(o for o in client.get('/purchase-orders').json() if o['id'] == order)
    assert (row['accepted'], row['outstanding']) == (9, 1)
    assert client.get('/suppliers').json()[0]['quality_rating'] == '88.89'
    assert sum(l['remaining'] for l in client.get('/inventory/lots').json()) == 8
    assert any(t['source'] == 'acceptance_mismatch' for t in client.get('/tasks').json())


def test_fefo_atomic_issue_and_idempotency(client):
    login(client)
    sid, product = supplier(client), sku(client)
    later = shipped(client, sid, product)
    assert receive(client, later, 10, days=90).status_code == 201
    earlier = shipped(client, sid, product)
    assert receive(client, earlier, 10, days=20).status_code == 201
    account_receipts(client)
    plan = client.get('/inventory/plan', params={'sku_id': product['id'], 'quantity': 12}).json()
    assert plan['available'] and [a['quantity'] for a in plan['allocations']] == [10, 2]
    assert plan['allocations'][0]['lot'] == 'LOT-20'
    body = {'reference': 'ISSUE-001', 'sku_id': product['id'], 'quantity': 12, 'purpose': 'Внутренняя отгрузка'}
    result = client.post('/inventory/issues', json=body)
    assert result.status_code == 201, result.text
    assert result.json()['allocations'] == plan['allocations']
    assert client.post('/inventory/issues', json=body).json()['unchanged']
    assert client.post('/inventory/issues', json={**body, 'quantity': 1}).status_code == 409
    assert client.post('/inventory/issues', json={**body, 'reference': 'ISSUE-002', 'quantity': 9}).status_code == 422
    assert sum(l['remaining'] for l in client.get('/inventory/lots').json()) == 8
    assert next(s for s in client.get('/catalog').json() if s['id'] == product['id'])['stock'] == product['stock'] + 20
    assert len(client.get('/inventory/issues').json()) == 1


def test_expired_lot_and_untracked_stock_not_allocated(client):
    login(client)
    sid, product = supplier(client), sku(client)
    order = shipped(client, sid, product)
    assert receive(client, order, 10, days=0).status_code == 422
    assert receive(client, order, 10).status_code == 201
    with Session(app.state.engine) as db:
        receipt = db.scalar(select(Receipt))
        receipt.expires_on = today()
        db.commit()
    plan = client.get('/inventory/plan', params={'sku_id': product['id'], 'quantity': 1}).json()
    assert not plan['available'] and plan['shortage'] == 1
    assert client.get('/inventory/lots').json()[0]['expired']
    assert client.post('/inventory/issues', json={'reference': 'EXPIRED', 'sku_id': product['id'], 'quantity': 1, 'purpose': 'Проверка годности'}).status_code == 422
    assert client.get('/inventory/issues').json() == []


@pytest.mark.parametrize('role', ['designer', 'viewer', 'marketplace_manager'])
def test_inventory_permissions(client, role):
    login(client, role)
    assert client.get('/inventory/lots').status_code == 403
    assert client.get('/inventory/issues').status_code == 403
    assert client.post('/inventory/issues', json={'reference': 'TEST', 'sku_id': 'foreign', 'quantity': 1, 'purpose': 'Test'}).status_code == 403


def test_inventory_tenant_and_stock_conflict_roll_back(client):
    login(client)
    sid, product = supplier(client), sku(client)
    order = shipped(client, sid, product)
    assert receive(client, order, 10).status_code == 201
    with Session(app.state.engine) as db:
        db.get(SKU, product['id']).stock = 0
        db.commit()
    body = {'reference': 'NO-STOCK', 'sku_id': product['id'], 'quantity': 1, 'purpose': 'Проверка общего запаса'}
    assert client.post('/inventory/issues', json=body).status_code == 422
    assert client.post('/inventory/issues', json={**body, 'sku_id': 'foreign'}).status_code == 404
    with Session(app.state.engine) as db:
        assert db.scalar(select(Receipt)).remaining == 10
        assert db.scalar(select(InventoryIssue)) is None


def test_lot_expiry_task_deduplicates_and_resolves_after_issue(client):
    login(client)
    sid, product = supplier(client), sku(client)
    order = shipped(client, sid, product)
    assert receive(client, order, 10, days=20).status_code == 201
    account_receipts(client)
    operations_tick(app.state.engine)
    operations_tick(app.state.engine)
    tasks = [t for t in client.get('/tasks').json() if t['source'] == 'lot_expiring']
    assert len(tasks) == 1 and tasks[0]['status'] == 'open'
    assert client.post('/inventory/issues', json={'reference': 'EXPIRY-ISSUE', 'sku_id': product['id'], 'quantity': 10, 'purpose': 'Отгрузка годной партии'}).status_code == 201
    operations_tick(app.state.engine)
    assert next(t for t in client.get('/tasks').json() if t['id'] == tasks[0]['id'])['status'] == 'done'


def test_migration_preserves_old_receipt_and_blocks_lossy_downgrade(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, '37993700213a')
        connection.execute(text("INSERT INTO receipts (id, tenant_id, order_id, received, defective, expires_on, lot, note, created_at, updated_at) VALUES ('old','demo','order',10,2,'2030-01-01','old-lot','','2026-01-01','2026-01-01')"))
        command.upgrade(config, 'head')
        assert connection.execute(text("SELECT remaining FROM receipts WHERE id='old'")).scalar() == 8
        # Multiple acts now coexist; downgrade must refuse before deleting data.
        connection.execute(text("INSERT INTO receipts (id, tenant_id, order_id, received, defective, remaining, expires_on, lot, note, created_at, updated_at) VALUES ('new','demo','order',5,0,5,'2030-01-01','new-lot','','2026-01-01','2026-01-01')"))
        with pytest.raises(RuntimeError, match='Cannot downgrade used inventory'):
            command.downgrade(config, '37993700213a')
        assert connection.execute(text('SELECT SUM(remaining) FROM receipts')).scalar() == 13
    engine.dispose()


def test_inventory_existing_objects_are_isolated_by_tenant(client):
    login(client)
    sid, product = supplier(client), sku(client)
    order = shipped(client, sid, product)
    assert receive(client, order, 10).status_code == 201
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get('/inventory/lots').json() == []
    assert client.get('/inventory/issues').json() == []
    assert client.get('/inventory/plan', params={'sku_id': product['id'], 'quantity': 1}).status_code == 404
    assert client.post('/inventory/issues', json={'reference': 'OTHER', 'sku_id': product['id'], 'quantity': 1, 'purpose': 'Cross tenant'}).status_code == 404
