from tests.xlsx_golden import golden
"""P20 facades: SQLite records only; outbound connections are forbidden."""
from base64 import b64decode
from datetime import date, timedelta
from io import BytesIO
import socket
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.main import app as full_app  # noqa: F401 -- register core models
from apps.api.models import Audit, Base, SKU
from apps.api.security import actor, PERMISSIONS
from apps.api.domains.platform_v3 import procurement_ops as facade
from apps.api.workspace_models import PurchaseOrder, Receipt, Supplier

ROOT = '/v3/supply/procurement'


@pytest.fixture
def client(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('P20 tests prohibit outbound connections')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    engine = create_engine('sqlite:///' + str(tmp_path / 'p20.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.state.engine = engine
    app.state.user = {'id': 'p20-user', 'tenant_id': 'p20', 'roles': ['head']}

    def identity():
        if app.state.user is None:
            raise HTTPException(401, 'Требуется вход')
        return app.state.user

    app.dependency_overrides[actor] = identity
    app.include_router(facade.router, prefix='/v3')
    with TestClient(app) as connection:
        yield connection
    engine.dispose()


def seed(client):
    with Session(client.app.state.engine) as db:
        db.add(SKU(id='sku', tenant_id='p20', code='=P20', name='Тест P20', category='Еда',
                   price=100, cost=20, stock=30, status='active', version=1))
        db.add(Supplier(id='supplier', tenant_id='p20', name='Тест P20 поставщик', country='Россия',
                        language='Русский', lead_days=7, moq=1, pack_size=1, version=1))
        db.add(PurchaseOrder(id='order', tenant_id='p20', supplier_id='supplier', sku_id='sku',
                             quantity=100, unit_cost=20, expected_on=date.today(), status='approved', version=1))
        db.add(Receipt(id='receipt', tenant_id='p20', order_id='order', received=30, defective=0,
                       remaining=30, lot='P20-LOT', expires_on=date.today()+timedelta(days=180), note='Тест P20'))
        db.commit()


def plan(**extra):
    return {'sku_id': 'sku', 'sku_version': 1, 'channel': 'WB', 'account_label': 'Тест P20',
            'origin_label': 'Тестовый склад', 'destination_label': 'Тестовый склад площадки',
            'planned_on': str(date.today()), 'planned_units': 10,
            'source_ref': 'Тест P20 документ', 'source_note': 'Тестовая ручная запись P20',
            'idempotency_key': str(uuid4()), **extra}


def fact(version=1, **extra):
    return {'version': version, 'sku_version': 1, 'units': 10, 'observed_on': str(date.today()),
            'source_ref': 'Тест P20 документ', 'source_note': 'Тестовая ручная запись P20',
            'idempotency_key': str(uuid4()), **extra}


def condition(**extra):
    return {'version': 0, 'sku_version': 1, 'supplier_version': 1, 'assignment': 'primary',
            'state': 'active', 'lead_days': 7, 'moq': 1, 'pack_units': 1,
            'source_ref': 'Тест P20 документ', 'effective_on': str(date.today()),
            'idempotency_key': str(uuid4()), **extra}


@pytest.mark.parametrize('path', [
    '/capabilities', '/shipment-plans', '/conditions', '/parameters', '/parameters/suggestions',
    '/parameters/stock-check', '/risks/orders', '/inventory/quarantine', '/inventory/disposals',
    '/inventory/lots', '/inventory/issues', '/lot-allocations', '/lot-allocations/options',
])
def test_reads_empty_populated_and_anonymous(client, path):
    empty = client.get(ROOT + path)
    assert empty.status_code == 200, empty.text
    assert empty.headers['cache-control'] == 'no-store'
    seed(client)
    populated = client.get(ROOT + path)
    assert populated.status_code == 200, populated.text
    client.app.state.user = None
    assert client.get(ROOT + path).status_code == 401


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer', 'buyer', 'logistician', 'finance', 'viewer', 'product_manager'])
def test_capabilities_and_endpoint_permissions_match_core(client, role):
    client.app.state.user['roles'] = [role]
    rights = PERMISSIONS[role]
    result = client.get(ROOT + '/capabilities')
    assert result.status_code == (200 if rights & {'procurement.read', 'suppliers.read'} else 403)
    assert client.get(ROOT + '/inventory/quarantine').status_code == (200 if 'procurement.read' in rights else 403)
    assert client.get(ROOT + '/lot-allocations').status_code == (200 if 'finance.read' in rights else 403)
    if result.status_code == 200:
        values = result.json()
        assert values['shipment_write'] == (role in {'head', 'admin', 'logistician'})
        assert values['conditions_write'] == (role in {'head', 'admin', 'buyer'})
        assert values['disposal_approve'] == (role in {'head', 'admin'})


def test_shipment_lifecycle_replay_cas_evidence_and_export(client):
    seed(client)
    body = plan()
    created = client.post(ROOT + '/shipment-plans', json=body)
    assert created.status_code == 201, created.text
    identity = created.json()['plan_id']
    assert client.post(ROOT + '/shipment-plans', json=body).json()['unchanged']
    assert client.put(ROOT + '/shipment-plans/' + identity, json=plan(version=99)).status_code == 409
    revised = client.put(ROOT + '/shipment-plans/' + identity, json=plan(version=1, planned_units=12))
    assert revised.status_code == 200, revised.text
    assert client.post(ROOT + '/shipment-plans/' + identity + '/sent', json=fact(2, units=12)).status_code == 200
    accepted = client.post(ROOT + '/shipment-plans/' + identity + '/accepted',
                           json=fact(3, units=10, accepted_final=True))
    assert accepted.status_code == 200, accepted.text
    detail = client.get(ROOT + '/shipment-plans/' + identity).json()
    assert detail['plan']['accepted_units'] == 10
    assert detail['plan']['task_id']  # mismatch generates the existing logistics task
    assert client.get(ROOT + '/shipment-plans/' + identity + '/history').json()['items']
    proof = client.get(ROOT + '/shipment-plans/evidence/' + accepted.json()['id'])
    assert proof.status_code == 200 and proof.json()['immutable']
    export = client.post(ROOT + '/shipment-plans/export', json={'ids': [identity]})
    assert export.status_code == 200, export.text
    book = golden(export, client.app.state.engine, 'platform.shipments.exported')
    sheet = book['Поставки']
    assert (sheet['I2'].value, sheet['J2'].value, sheet['K2'].value) == (12, 12, 10)
    assert sheet['B2'].value == '=P20' and sheet['B2'].data_type == 's'
    assert sheet['H2'].is_date
    assert dict(book['Условия выгрузки'].values)['Автор'] == 'Имя автора не указано'
    assert client.post(ROOT + '/shipment-plans/export', json={'ids': [identity, identity]}).status_code == 422
    assert client.post(ROOT + '/shipment-plans/export', json={'ids': ['absent']}).status_code == 404
    with Session(client.app.state.engine) as db:
        assert db.get(SKU, 'sku').stock == 30
        assert len(list(db.scalars(select(Audit).where(Audit.action.like('procurement.shipment_%'))))) == 4
    other = client.post(ROOT + '/shipment-plans', json=plan()).json()['plan_id']
    cancel = {k: v for k, v in fact().items() if k not in {'units', 'observed_on'}}
    assert client.post(ROOT + '/shipment-plans/' + other + '/cancel', json=cancel).status_code == 200
    assert client.get(ROOT + '/shipment-plans/' + other).json()['plan']['cancelled']


def test_conditions_history_cas_audit_and_tenant(client):
    seed(client)
    path = ROOT + '/conditions/pair/sku/supplier'
    assert client.get(path).json()['binding'] is None
    body = condition()
    created = client.put(path, json=body)
    assert created.status_code == 200, created.text
    assert client.put(path, json=body).json()['unchanged']
    detail = client.get(path).json()['binding']
    assert detail['moq'] == 1 and detail['source_current']
    identity = detail['id']
    assert client.get(ROOT + '/conditions/bindings/' + identity).status_code == 200
    history = client.get(ROOT + '/conditions/bindings/' + identity + '/history').json()['items']
    assert client.get(ROOT + '/conditions/history/' + history[0]['id']).json()['immutable']
    assert client.put(path, json=condition(version=0, moq=2)).status_code == 409
    assert client.put(path, json=condition(version=1, moq=2)).status_code == 200
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'procurement.sku_conditions_changed')))) == 2
    client.app.state.user['tenant_id'] = 'other'
    assert client.get(path).status_code == 404
    assert client.get(ROOT + '/conditions').json()['items'] == []


def test_new_audit_failure_rolls_back_service_changes(client, monkeypatch):
    seed(client)
    def reject(*args):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(facade, 'log', reject)
    with pytest.raises(RuntimeError, match='injected audit failure'):
        client.post(ROOT + '/shipment-plans', json=plan())
    assert client.get(ROOT + '/shipment-plans').json()['items'] == []
    with pytest.raises(RuntimeError, match='injected audit failure'):
        client.put(ROOT + '/conditions/pair/sku/supplier', json=condition())
    assert client.get(ROOT + '/conditions/pair/sku/supplier').json()['binding'] is None


def test_parameters_save_cas_and_source_requirement(client):
    seed(client)
    params = client.get(ROOT + '/parameters').json()
    assert params['items'][0]['moq'] is None  # absence is not invented as zero
    item = {'sku_id': 'sku', 'version': 0, 'supplier_id': 'supplier', 'unit_price': '20.15',
            'production_days': 7, 'delivery_days': 1, 'moq': 10, 'pack_units': 5,
            'shelf_life_days': 180, 'safety_days': 7, 'source_ref': 'Тест P20 документ',
            'effective_on': str(date.today())}
    saved = client.post(ROOT + '/parameters/batch', json={'items': [item]})
    assert saved.status_code == 200, saved.text
    assert client.get(ROOT + '/parameters').json()['items'][0]['unit_price'] == '20.150000'
    assert client.post(ROOT + '/parameters/batch', json={'items': [item]}).status_code == 409
    item['version'] = 1
    item['source_ref'] = '   '
    assert client.post(ROOT + '/parameters/batch', json={'items': [item]}).status_code == 422


def test_quarantine_disposal_and_inventory_issue_are_atomic_and_idempotent(client):
    seed(client)
    path = ROOT + '/inventory/lots/receipt/quarantine'
    body = {'version': 1, 'active': True, 'reason': 'Тест P20 дефект упаковки'}
    assert client.put(path, json=body).status_code == 200
    assert client.put(path, json=body).status_code == 409
    assert client.get(ROOT + '/inventory/plan?sku_id=sku&quantity=1').json()['shortage'] == 1
    disposal_body = {'reference': 'P20-DISPOSAL', 'receipt_id': 'receipt', 'receipt_version': 2,
                     'quantity': 5, 'reason': 'Тест P20 дефект', 'disposition': 'destruction'}
    created = client.post(ROOT + '/inventory/disposals', json=disposal_body)
    assert created.status_code == 201, created.text
    assert client.post(ROOT + '/inventory/disposals', json=disposal_body).json()['unchanged']
    identity = created.json()['id']
    action = {'version': 1, 'action': 'approve', 'reason': 'Тест P20 проверено'}
    assert client.patch(ROOT + '/inventory/disposals/' + identity, json=action).status_code == 200
    action.update(version=2, action='execute', execution_reference='P20-ACT')
    assert client.patch(ROOT + '/inventory/disposals/' + identity, json=action).json()['status'] == 'executed'
    assert client.patch(ROOT + '/inventory/disposals/' + identity, json=action).status_code == 409
    assert client.put(path, json={'version': 3, 'active': False, 'reason': 'Тест P20 остаток проверен'}).status_code == 200
    issue = {'reference': 'P20-ISSUE', 'sku_id': 'sku', 'quantity': 3, 'purpose': 'Тест P20 выдача'}
    issued = client.post(ROOT + '/inventory/issues', json=issue)
    assert issued.status_code == 201, issued.text
    assert client.post(ROOT + '/inventory/issues', json=issue).json()['unchanged']
    with Session(client.app.state.engine) as db:
        assert db.get(SKU, 'sku').stock == 30
        from apps.api.warehouse_stock_models import InventoryExpectedMovement
        assert sum(db.scalars(select(InventoryExpectedMovement.quantity))) == -8
        assert db.get(Receipt, 'receipt').remaining == 22
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'inventory.issued')))) == 1


def test_risk_preview_record_history_unknown_demand_and_cas(client):
    seed(client)
    body = {'version': 1, 'expected_on': str(date.today()+timedelta(days=7)), 'horizon_days': 14}
    preview = client.post(ROOT + '/risks/order/preview', json=body)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data['preview_hash']
    recorded = client.post(ROOT + '/risks/order/record', json={
        **body, 'preview_hash': data['preview_hash'], 'business_date': data['business_date'],
    })
    assert recorded.status_code == 201, recorded.text
    history = client.get(ROOT + '/risks/order/history').json()['items']
    assert len(history) == 1
    assert client.get(ROOT + '/risks/evidence/' + recorded.json()['id']).status_code == 200
    assert client.post(ROOT + '/risks/order/preview', json={**body, 'version': 99}).status_code == 409


@pytest.mark.parametrize('role', ['marketplace_manager', 'designer', 'buyer', 'logistician', 'finance'])
def test_write_denials_do_not_expand_core_roles(client, role):
    seed(client)
    client.app.state.user['roles'] = [role]
    assert client.post(ROOT + '/shipment-plans', json=plan()).status_code == (201 if role == 'logistician' else 403)
    result = client.put(ROOT + '/conditions/pair/sku/supplier', json=condition())
    assert result.status_code == (200 if role == 'buyer' else 403)


def test_other_tenant_cannot_export_plan(client):
    seed(client)
    identity = client.post(ROOT + '/shipment-plans', json=plan()).json()['plan_id']
    client.app.state.user['tenant_id'] = 'other'
    assert client.post(ROOT + '/shipment-plans/export', json={'ids': [identity]}).status_code == 404


def test_lot_allocation_preview_record_read_preserves_money_and_stock(client):
    seed(client)
    with Session(client.app.state.engine) as db:
        db.add(Receipt(id='receipt-2', tenant_id='p20', order_id='order', received=10, defective=0,
                       remaining=10, lot='P20-LOT-2', expires_on=date.today()+timedelta(days=180), note='Тест P20'))
        db.get(SKU, 'sku').stock = 40
        db.commit()
    body = {'receipts': [{'receipt_id': identity, 'receipt_version': 1, 'order_version': 1}
                         for identity in ['receipt', 'receipt-2']],
            'charges': [{'charge_id': 'freight', 'kind': 'freight', 'method': 'quantity',
                         'amount': '100.01', 'source_ref': 'Тест P20 накладная'}],
            'effective_on': str(date.today()), 'base_cost_source': 'Тест P20 заказ'}
    preview = client.post(ROOT + '/lot-allocations/preview', json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()['result']['totals'] == {
        'purchase_cost': '800.00', 'additional_cost': '100.01', 'total_cost': '900.01',
    }
    request = {**body, 'preview_hash': preview.json()['preview_hash'], 'idempotency_key': 'P20-ALLOCATION'}
    saved = client.post(ROOT + '/lot-allocations', json=request)
    assert saved.status_code == 200, saved.text
    assert client.post(ROOT + '/lot-allocations', json=request).json()['unchanged']
    identity = saved.json()['id']
    read = client.get(ROOT + '/lot-allocations/' + identity)
    assert read.status_code == 200 and read.json()['result']['totals']['total_cost'] == '900.01'
    assert len(client.get(ROOT + '/lot-allocations/options').json()['items']) == 2
    with Session(client.app.state.engine) as db:
        assert db.get(SKU, 'sku').stock == 40
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'lot_allocation.recorded')))) == 1
