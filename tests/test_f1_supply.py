"""F1 regressions: local fixtures only, no marketplace or other outbound IO."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import socket

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.main import app as full_app  # noqa: F401 -- all model metadata
from apps.api.domains import supply, warehouse_stock
from apps.api.domains.platform_v3 import onec, admin_knowledge
from apps.api.models import Base, SKU, Audit, Task
from apps.api.security import actor
from apps.api.services import onec_stock, inventory, replenishment
from apps.api.warehouse_stock_models import WarehouseStockSnapshot, InventoryExpectedMovement
from apps.api.workspace_models import ProductLink, Receipt, PurchaseOrder, Supplier, BundleComponent
from test_replenishment_pipeline import source


@pytest.fixture
def api(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('F1 tests prohibit external network calls')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = FastAPI(); app.state.engine = engine
    app.state.user = {'id': 'f1', 'tenant_id': 'f1', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: app.state.user
    app.include_router(warehouse_stock.router)
    app.include_router(supply.router)
    app.include_router(onec.router, prefix='/v3')
    app.include_router(admin_knowledge.router, prefix='/v3')
    legacy = next(r for r in full_app.routes if getattr(r, 'path', None) == '/catalog/{sku_id}/stock')
    app.add_api_route('/catalog/{sku_id}/stock', legacy.endpoint, methods=['PATCH'])
    with Session(engine) as db:
        for sid, code, tenant in [('a', 'A100', 'f1'), ('b', 'B100', 'f1'), ('foreign', 'F100', 'other')]:
            db.add(SKU(id=sid, tenant_id=tenant, code=code, name='Тест F1 '+sid, category='Еда', stock=0, price=1, cost=1, status='active'))
        db.add(Supplier(id='s', tenant_id='f1', name='Тест F1', country='Россия', language='Русский', lead_days=1, moq=1, pack_size=1))
        db.commit()
    with TestClient(app) as client:
        yield client
    engine.dispose()


def push(api, rows, day='2026-10-29'):
    response = api.post('/v2/supply/warehouse/rows', json={'as_of': day, 'rows': rows})
    assert response.status_code == 200, response.text
    return response.json()


def stock(api, sid='a'):
    with Session(api.app.state.engine) as db:
        return db.get(SKU, sid).stock


def test_many_articles_sum_factors_and_missing_catalog_code_does_not_zero_linked_sku(api):
    push(api, [{'code': 'A100', 'quantity': 7}])
    push(api, [{'code': 'X100', 'quantity': 12}, {'code': 'X200', 'quantity': 5}])
    view = api.get('/v3/supply/warehouse/matching').json()
    body = {'matching_hash': view['matching_hash'], 'items': [
        {'code': 'X100', 'sku_id': 'a', 'factor': '.5'}, {'code': 'X200', 'sku_id': 'a', 'factor': '2'}]}
    response = api.put('/v3/supply/warehouse/matching', json=body)
    assert response.status_code == 200, response.text
    assert stock(api) == 16
    assert api.put('/v3/supply/warehouse/matching', json=body).status_code == 409
    push(api, [{'code': 'X100', 'quantity': 12}, {'code': 'X200', 'quantity': 5}], '2026-10-30')
    assert stock(api) == 16
    with Session(api.app.state.engine) as db:
        links = list(db.scalars(select(ProductLink)))
        assert len(links) == 2 and all(l.status == 'confirmed' and l.confirmed_by == 'f1' for l in links)
        assert db.scalar(select(Audit).where(Audit.action == 'warehouse.link_confirmed'))


def test_onec_master_clears_old_manual_balances_and_blocks_legacy_stock_writer(api):
    with Session(api.app.state.engine) as db:
        db.get(SKU, 'b').stock = 100; db.commit()
    push(api, [{'code': 'A100', 'quantity': 10}])
    assert stock(api, 'b') == 0
    assert api.patch('/catalog/a/stock', json={'stock': 999}).status_code == 409
    assert stock(api, 'a') == 10


@pytest.mark.parametrize('role,code', [('buyer', 200), ('logistician', 200), ('product_manager', 403), ('designer', 403)])
def test_import_permission_matches_procurement(api, role, code):
    api.app.state.user['roles'] = [role]
    assert api.post('/v2/supply/warehouse/rows', json={'as_of': '2026-10-29', 'rows': [{'code': 'A100', 'quantity': 3}]}).status_code == code


def test_mapping_empty_tenant_permissions_and_bad_factor(api):
    assert api.get('/v3/supply/warehouse/matching').json()['items'] == []
    push(api, [{'code': 'X100', 'quantity': 3}, {'code': 'X200', 'quantity': 20}])
    view = api.get('/v3/supply/warehouse/matching').json()
    assert [r['code'] for r in view['items']] == ['X200', 'X100']
    base = {'matching_hash': view['matching_hash'], 'items': [{'code': 'X100', 'sku_id': 'a', 'factor': 0}]}
    assert api.put('/v3/supply/warehouse/matching', json=base).status_code == 422
    base['items'][0].update(factor=1, sku_id='foreign')
    assert api.put('/v3/supply/warehouse/matching', json=base).status_code == 404
    api.app.state.user['roles'] = ['designer']
    assert api.get('/v3/supply/warehouse/matching').status_code == 403
    assert api.put('/v3/supply/warehouse/matching', json=base).status_code == 403


def test_warehouse_exclusion_recalculates_confirmed_stock_and_has_cas(api):
    push(api, [{'code': 'A100', 'quantity': 10, 'warehouse': 'Годный'}, {'code': 'A100', 'quantity': 90, 'warehouse': 'Брак'}])
    assert stock(api) == 100
    response = api.put('/v3/supply/warehouse/policy', json={'version': 0, 'excluded_warehouses': ['Брак']})
    assert response.status_code == 200, response.text
    assert stock(api) == 10
    assert api.put('/v3/supply/warehouse/policy', json={'version': 0, 'excluded_warehouses': []}).status_code == 409


def test_remapping_clears_old_target_without_creating_a_fresh_snapshot(api):
    push(api, [{'code': 'A100', 'quantity': 10}])
    with Session(api.app.state.engine) as db:
        snapshot = onec_stock.latest(db, 'f1')
        identity, loaded_at = snapshot.id, snapshot.created_at
    view = api.get('/v3/supply/warehouse/matching').json()
    assert api.put('/v3/supply/warehouse/matching', json={'matching_hash': view['matching_hash'],
        'items': [{'code': 'A100', 'sku_id': 'b', 'factor': '2'}]}).status_code == 200
    assert stock(api, 'a') == 0 and stock(api, 'b') == 20
    with Session(api.app.state.engine) as db:
        current = onec_stock.latest(db, 'f1')
        assert current.id == identity and current.created_at == loaded_at


def test_future_date_rejected_for_api_file_and_integration(api):
    future = (datetime.now(onec_stock.MSK).date()+timedelta(days=1)).isoformat()
    assert api.post('/v2/supply/warehouse/rows', json={'as_of': future, 'rows': [{'code': 'A100', 'quantity': 3}]}).status_code == 422
    key = api.post('/settings/onec-stock/key').json()['key']
    assert api.post('/integrations/onec/stock', headers={'X-Integration-Key': key}, json={'as_of': future, 'rows': [{'code': 'A100', 'quantity': 3}]}).status_code == 422
    import base64
    from test_onec_stock import REPORT
    data = base64.b64encode(REPORT.encode()).decode()
    response = api.post('/v3/supply/warehouse/file', json={'as_of': future, 'content_base64': data})
    assert response.status_code == 422 and 'будущем' in response.json()['detail']


def test_msk_end_of_day_warning_is_not_a_blocker(api, monkeypatch):
    push(api, [{'code': 'A100', 'quantity': 10}])
    with Session(api.app.state.engine) as db:
        snapshot = onec_stock.latest(db, 'f1')
        snapshot.created_at = datetime(2026, 10, 30, 8, tzinfo=timezone.utc); db.commit()
        assert onec_stock.warehouse_freshness(db, 'f1', datetime(2026, 10, 31, 2, tzinfo=timezone.utc))['status'] == 'warning'
        assert onec_stock.warehouse_freshness(db, 'f1', datetime(2026, 10, 31, 2, tzinfo=timezone.utc))['stock_fresh'] is True
        assert onec_stock.warehouse_freshness(db, 'f1', datetime(2026, 10, 31, 21, tzinfo=timezone.utc))['stock_fresh'] is False


def test_admin_rollback_restores_prior_snapshot_and_retains_audit(api):
    first = push(api, [{'code': 'A100', 'quantity': 10}])
    second = push(api, [{'code': 'A100', 'quantity': 50}], '2026-10-30')
    body = {'snapshot_id': second['snapshot_id'], 'reason': 'Тест F1 ошибочный снимок'}
    assert api.post('/v3/supply/warehouse/rollback', json=body).status_code == 403
    api.app.state.user['roles'] = ['admin']
    assert api.post('/v3/supply/warehouse/rollback', json=body).status_code == 200
    assert stock(api) == 10
    assert api.post('/v3/supply/warehouse/rollback', json=body).status_code == 409
    with Session(api.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'warehouse.snapshot_rolled_back'))


def test_approved_order_surplus_quarantine_and_next_snapshot_preserve_pending(api):
    push(api, [{'code': 'A100', 'quantity': 10}])
    with Session(api.app.state.engine) as db:
        db.add(PurchaseOrder(id='o', tenant_id='f1', sku_id='a', supplier_id='s', quantity=5, unit_cost=1, expected_on=date.today(), status='approved'))
        db.commit()
    body = {'version': 1, 'received': 7, 'defective': 1, 'expires_on': '2020-01-01', 'lot': 'Тест F1', 'close_order': True, 'quarantined': True}
    response = api.post('/purchase-orders/o/receipt', json=body)
    assert response.status_code == 201, response.text
    assert response.json()['surplus'] == 2 and stock(api) == 10
    pending = api.get('/v3/supply/warehouse/movements').json()['items']
    assert len(pending) == 1 and pending[0]['quantity'] == 6
    push(api, [{'code': 'A100', 'quantity': 16}], '2026-10-30')
    assert stock(api) == 16
    assert len(api.get('/v3/supply/warehouse/movements').json()['items']) == 1
    with Session(api.app.state.engine) as db:
        lot = db.get(Receipt, response.json()['id'])
        assert lot.remaining == 6 and lot.quarantined
        assert db.scalar(select(Task).where(Task.source == 'acceptance_mismatch'))


def test_snapshot_reconciles_lots_fefo_but_never_reduces_pending_receipts(api):
    with Session(api.app.state.engine) as db:
        db.add(PurchaseOrder(id='o', tenant_id='f1', sku_id='a', supplier_id='s', quantity=20, unit_cost=1, expected_on=date.today(), status='received'))
        for sid, days in [('early', 10), ('late', 20)]:
            db.add(Receipt(id=sid, tenant_id='f1', order_id='o', received=10, defective=0, remaining=10, expires_on=date.today()+timedelta(days=days), lot=sid, note='Тест F1'))
        db.commit()
    push(api, [{'code': 'A100', 'quantity': 13}])
    with Session(api.app.state.engine) as db:
        assert db.get(Receipt, 'early').remaining == 3 and db.get(Receipt, 'late').remaining == 10
        assert inventory.stock_summary(db, 'f1', db.get(SKU, 'a'))['consistent']


def test_rollback_restores_lot_quantities_and_preserves_newer_local_changes(api):
    with Session(api.app.state.engine) as db:
        db.add(PurchaseOrder(id='o', tenant_id='f1', sku_id='a', supplier_id='s', quantity=20, unit_cost=1, expected_on=date.today(), status='received'))
        db.add(Receipt(id='r', tenant_id='f1', order_id='o', received=20, defective=0, remaining=20, expires_on=date.today()+timedelta(days=60), lot='Тест F1', note='Тест F1'))
        db.commit()
    push(api, [{'code': 'A100', 'quantity': 20}])
    changed = push(api, [{'code': 'A100', 'quantity': 13}], '2026-10-30')
    api.app.state.user['roles'] = ['admin']
    assert api.post('/v3/supply/warehouse/rollback', json={'snapshot_id': changed['snapshot_id'], 'reason': 'Тест F1'}).status_code == 200
    with Session(api.app.state.engine) as db:
        assert db.get(Receipt, 'r').remaining == 20
    changed = push(api, [{'code': 'A100', 'quantity': 13}], '2026-10-31')
    with Session(api.app.state.engine) as db:
        db.get(Receipt, 'r').version += 1; db.commit()
    assert api.post('/v3/supply/warehouse/rollback', json={'snapshot_id': changed['snapshot_id'], 'reason': 'Тест F1'}).status_code == 409


def test_pending_receipt_acknowledgement_requires_new_snapshot_and_is_idempotent(api):
    old = push(api, [{'code': 'A100', 'quantity': 10}])
    with Session(api.app.state.engine) as db:
        movement = inventory.expect(db, api.app.state.user, 'a', 'receipt', 'document', 5)
        db.flush(); identity = movement.id; db.commit()
    path = '/v3/supply/warehouse/movements/'+identity+'/accounted'
    assert api.post(path, json={'snapshot_id': old['snapshot_id'], 'reason': 'Тест F1'}).status_code == 409
    new = push(api, [{'code': 'A100', 'quantity': 15}], '2026-10-30')
    body = {'snapshot_id': new['snapshot_id'], 'reason': 'Тест F1'}
    assert api.post(path, json=body).status_code == 200
    assert api.post(path, json=body).json()['unchanged']
    assert api.get('/v3/supply/warehouse/movements').json()['items'] == []


def test_planned_shipments_are_not_counted_twice_and_deadline_uses_first_net_gap():
    line, product, evidence = source()
    product['channels'] = {'wb': {'units': 60, 'stock': 0, 'sales_complete': True, 'account': 'WB'}}
    evidence['own'].update(physical=100, available=100, free=40, reserved_shipments=60)
    evidence['shipments'] = [{'provider': 'wb', 'account': 'WB', 'inbound': 60, 'planned_on': str(evidence['today'])}]
    result = replenishment.project(line, product, evidence)
    assert result['quantity'] == 0 and result['pipeline']['first_gap_on'] is None
    assert result['pipeline']['order_by'] is None


def test_demand_uses_days_with_positive_stock_and_fefo_reserve_is_deducted_once():
    line, product, evidence = source()
    product['channels'] = {'wb': {'units': 30, 'stock': 0, 'sales_complete': True, 'in_stock_days': 15}}
    evidence['own'].update(physical=20, available=20, free=10, reserved_shipments=10)
    evidence['lots'] = [{'id': 'early', 'remaining': 10, 'expires_on': str(evidence['today']+timedelta(days=1)), 'usable': True}]
    result = replenishment.project(line, product, evidence)
    assert result['pipeline']['available_for_horizon'] == 10
    assert result['pipeline']['gross_need'] == 40 and result['quantity'] == 30
    assert result['pipeline']['order_by'] == str(date.fromisoformat(result['pipeline']['first_gap_on'])-timedelta(days=10))


def test_bundle_demand_explodes_to_components_and_kit_is_not_purchased(api):
    with Session(api.app.state.engine) as db:
        db.add(BundleComponent(tenant_id='f1', bundle_id='a', component_id='b', quantity=3)); db.commit()
        line, product, evidence = source()
        product['id'] = 'a'
        component = {**product, 'id': 'b', 'channels': {}}
        kit, leaf = replenishment.explode_bundles(db, api.app.state.user, [product, component])
        assert kit['is_bundle'] and leaf['account_channels']['bundle:a:wb']['units'] == 90
        assert replenishment.project(line, kit, evidence)['quantity'] is None
    response = api.post('/purchase-orders', json={'sku_id': 'a', 'supplier_id': 's', 'quantity': 1, 'unit_cost': '1', 'expected_on': (date.today()+timedelta(days=7)).isoformat()})
    assert response.status_code == 422 and 'Наборы' in response.json()['detail']


def test_assembled_kit_stock_covers_component_demand_once_per_kit():
    line, product, evidence = source()
    product['channels'] = {'wb': {'units': 30, 'stock': 0, 'sales_complete': True,
        'bundle_component': True, 'bundle_id': 'kit', 'bundle_available': 10}}
    result = replenishment.project(line, product, evidence)
    assert result['pipeline']['gross_need'] == 10 and result['quantity'] == 5


def test_missing_dated_stock_history_does_not_produce_actionable_purchase():
    line, product, evidence = source()
    evidence['stock_days'] = {}
    result = replenishment.project(line, product, evidence)
    assert result['quantity'] is None
    assert any('истории дней' in reason for reason in result['pipeline']['blockers'])


def test_manual_order_rejects_past_dates_incomplete_conditions_and_duplicate(api):
    body = {'sku_id': 'a', 'supplier_id': 's', 'quantity': 1, 'unit_cost': '1', 'expected_on': '2000-01-01'}
    assert api.post('/purchase-orders', json=body).status_code == 422
    body['expected_on'] = (date.today()+timedelta(days=7)).isoformat()
    assert api.post('/purchase-orders', json=body).status_code == 422
    with Session(api.app.state.engine) as db:
        db.add(PurchaseOrder(id='o', tenant_id='f1', sku_id='a', supplier_id='s', quantity=5, unit_cost=1, expected_on=date.today(), status='approved')); db.commit()
    from apps.api.supplier_sku_models import SKUProcurementParameter
    with Session(api.app.state.engine) as db:
        db.add(SKUProcurementParameter(tenant_id='f1', sku_id='a', supplier_id='s', production_days=0, delivery_days=1, moq=1, pack_units=1, shelf_life_days=180, safety_days=10, source_ref='Тест F1', effective_on=date.today())); db.commit()
    created = api.post('/purchase-orders', json=body)
    assert created.status_code == 201 and created.json()['warnings']
    assert api.patch('/purchase-orders/o', json={'version': 1, 'action': 'reschedule', 'expected_on': '2000-01-01', 'note': 'Тест F1'}).status_code == 422
