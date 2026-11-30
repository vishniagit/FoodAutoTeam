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
    with Session(engine) as db:
        for sid, code, tenant in [('a', 'A100', 'f1'), ('b', 'B100', 'f1'), ('foreign', 'F100', 'other')]:
            db.add(SKU(id=sid, tenant_id=tenant, code=code, name='Тест F1 '+sid, category='Еда', stock=0, price=1, cost=1, status='active'))
        db.add(Supplier(id='s', tenant_id='f1', name='Тест F1', country='Россия', language='Русский', lead_days=1, moq=1, pack_size=1))
        db.commit()
    with TestClient(app) as client:
        yield client
    engine.dispose()


def stock(api, sid='a'):
    with Session(api.app.state.engine) as db:
        return db.get(SKU, sid).stock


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

def push(api, rows, day='2026-10-29'):
    key = api.post('/v3/settings/onec-stock/key').json()['key']
    response = api.post('/integrations/onec/stock', headers={'X-Integration-Key': key},
                        json={'as_of': day, 'rows': rows})
    assert response.status_code == 200, response.text
    return response.json()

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
