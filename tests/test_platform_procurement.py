from tests.xlsx_golden import golden
from apps.api.services.xlsx_export import MONEY
"""P20 offline acceptance: existing purchasing rules, CAS, permissions and inventory."""
import base64
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
import socket
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.main import app as full_app  # noqa: F401 register all existing models
from apps.api.domains.platform_v3 import procurement
from apps.api.models import ApprovalTemplate, Audit, Base, SKU, Task
from apps.api.approval_policy_models import ApprovalPolicy, ApprovalExecution
from apps.api.security import actor
from apps.api.workspace_models import PurchaseOrder, Receipt, Supplier, Quote
from tests.procurement_fixtures import register

ROOT = '/v3/supply/procurement'


@pytest.fixture
def client(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('P20 must not call external networks')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    engine = create_engine('sqlite:///' + str(tmp_path / 'procurement.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.state.engine = engine
    app.state.user = {'tenant_id': 'p20-test', 'id': 'head', 'roles': ['head'], 'demo': False}
    def identity():
        if app.state.user is None: raise HTTPException(401)
        return app.state.user
    app.dependency_overrides[actor] = identity
    app.include_router(procurement.router, prefix='/v3')
    with TestClient(app) as connection:
        yield connection
    engine.dispose()


def role(client, value, tenant='p20-test'):
    client.app.state.user = {'tenant_id': tenant, 'id': value, 'roles': [value], 'demo': False}


def supplier(client):
    result = client.post(ROOT + '/suppliers', json={'name': 'Тест P20 поставщик', 'country': 'Россия'})
    assert result.status_code == 201, result.text
    return result.json()


def setup_order(client):
    s = supplier(client)
    with Session(client.app.state.engine) as db:
        db.add(SKU(id='p20-sku', tenant_id='p20-test', code='P20=TEST', name='=Тестовый товар',
            category='Тест', stock=0, cost=Decimal('12.34'), price=100))
        register(db, 'p20-test', 'p20-sku', s['id'], moq=10, pack=5)
        db.add(ApprovalTemplate(id='p20-route', tenant_id='p20-test', name='P20 head', roles=['head']))
        db.add(ApprovalPolicy(tenant_id='p20-test', object_type='purchase_order', enabled=True,
            roles=['head'], mode='sequential', threshold_roles=[]))
        db.commit()
    conditions = client.get(ROOT + '/order-conditions', params={'sku_id': 'p20-sku', 'supplier_id': s['id']}).json()
    assert conditions['ready']
    response = client.post(ROOT + '/orders', json={'supplier_id': s['id'], 'sku_id': 'p20-sku',
        'quantity': 20, 'unit_cost': '12.34', 'expected_on': '2030-01-01',
        'conditions_fingerprint': conditions['fingerprint'], 'note': 'Тест P20 — удалить после проверки'})
    assert response.status_code == 201, response.text
    return s, response.json()


def test_supplier_creation_edit_profile_contacts_contract_history_and_cas(client):
    assert client.get(ROOT + '/suppliers').json()['items'] == []
    s = supplier(client)
    assert s['profile']['version'] == 0 and s['contracts'] == [] and s['orders'] == []
    body = {'name': 'Тест P20 поставщик изменён', 'country': 'Беларусь', 'language': 'Русский',
        'lead_days': 21, 'moq': 50, 'pack_size': 10, 'version': s['version']}
    response = client.put(ROOT + '/suppliers/' + s['id'], json=body)
    assert response.status_code == 200, response.text
    assert response.json()['name'] == body['name']
    assert client.put(ROOT + '/suppliers/' + s['id'], json=body).status_code == 409
    profile = {'version': 0, 'role': 'both', 'country': 'Беларусь', 'legal_name': 'ООО Тест P20',
        'legal_id': 'TEST-P20-INN', 'contacts': 'Контакт P20 — testing@example.invalid',
        'terms': 'Предоплата 50%', 'source_note': 'Синтетическая карточка теста P20'}
    response = client.put(ROOT + '/suppliers/' + s['id'] + '/profile', json=profile)
    assert response.status_code == 200, response.text
    assert client.put(ROOT + '/suppliers/' + s['id'] + '/profile', json=profile).status_code == 409
    card = client.get(ROOT + '/suppliers/' + s['id']).json()
    assert card['profile']['details']['legal_id'] == 'TEST-P20-INN'
    assert card['profile']['details']['contacts'] == profile['contacts']
    assert card['profile']['history'][0]['action'] == 'profile_updated'
    assert client.get(ROOT + '/suppliers/' + s['id'] + '/profile').json()['details']['legal_id'] == 'TEST-P20-INN'
    moved = client.patch(ROOT + '/suppliers/' + s['id'] + '/status', json={'version': card['version'], 'status': 'rfq'})
    assert moved.status_code == 200 and moved.json()['status'] == 'rfq'
    terms = {'payment': 'Предоплата 50%', 'quality': 'Качество по ГОСТ', 'liability': 'Сверка брака', 'delivery': 'Доставка на склад'}
    contract = {'supplier_id': s['id'], 'reference': 'P20-contract', 'title': 'Договор тест P20',
                'source_text': 'Текст синтетического договора теста P20', 'terms': terms}
    created = client.post(ROOT + '/contracts', json=contract)
    assert created.status_code == 201, created.text
    contract_id = created.json()['id']
    revised = client.put(ROOT + '/contracts/' + contract_id, json={**contract, 'version': created.json()['version'], 'title': 'Договор P20 редакция 2'})
    assert revised.status_code == 200, revised.text
    submitted = client.post(ROOT + '/contracts/' + contract_id + '/decision', json={'version': revised.json()['version'], 'action': 'submit'})
    assert submitted.status_code == 200, submitted.text
    card = client.get(ROOT + '/suppliers/' + s['id']).json()
    assert card['contracts'][0]['status'] == 'review'
    role(client, 'logistician')
    assert client.get(ROOT + '/suppliers/' + s['id']).status_code == 403
    role(client, 'finance')
    assert client.get(ROOT + '/suppliers/' + s['id']).status_code == 200
    assert client.put(ROOT + '/suppliers/' + s['id'] + '/profile', json=profile).status_code == 403
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'supplier.updated')) is not None
        assert db.scalar(select(Audit).where(Audit.action == 'manufacturer.updated')) is not None


def test_plan_order_approval_receipt_discrepancy_lot_stock_print_export_and_documents(client):
    s, order = setup_order(client)
    identity = order['id']
    card = client.get(ROOT + '/orders/' + identity).json()
    assert card['quantity'] == 20 and card['registered_stock'] == 0
    assert card['conditions_basis']['fingerprint'] == card['conditions']['fingerprint']
    response = client.patch(ROOT + '/orders/' + identity, json={'version': order['version'], 'action': 'approve'})
    assert response.status_code == 409, response.text  # core mandatory approval gate
    approval = client.post(ROOT + '/orders/' + identity + '/approvals', json={'title': 'P20 согласование заказа',
        'template_id': 'p20-route', 'object_type': 'purchase_order', 'object_id': identity, 'object_version': order['version']})
    assert approval.status_code == 201, approval.text
    approval = approval.json()
    assert client.get(ROOT + '/orders/' + identity + '/approvals').json()['items'][0]['id'] == approval['id']
    previous = client.app.state.user
    client.app.state.user = {**previous, 'id': 'second-head'}
    try:
        decision = client.post(ROOT + '/approvals/' + approval['id'] + '/decision', json={'version': approval['version'], 'decision': 'approve'})
    finally:
        client.app.state.user = previous
    assert decision.status_code == 200, decision.text
    approved = client.patch(ROOT + '/orders/' + identity, json={'version': order['version'], 'action': 'approve'})
    assert approved.status_code == 200, approved.text
    shipped = client.patch(ROOT + '/orders/' + identity, json={'version': approved.json()['version'], 'action': 'ship'})
    assert shipped.status_code == 200, shipped.text
    body = {'version': shipped.json()['version'], 'received': 15, 'defective': 2,
        'expires_on': str(date.today() + timedelta(days=180)), 'lot': 'P20-test-lot', 'close_order': True,
        'note': 'Получено меньше заказа, две единицы брак'}
    received = client.post(ROOT + '/orders/' + identity + '/receipt', json=body)
    assert received.status_code == 201, received.text
    assert received.json()['good_units'] == 13 and received.json()['outstanding'] == 5
    assert client.post(ROOT + '/orders/' + identity + '/receipt', json=body).status_code in (409, 422)
    receipt_id = received.json()['id']
    card = client.get(ROOT + '/orders/' + identity).json()
    assert card['registered_stock'] == 0 and card['status'] == 'received'
    lot = client.get(ROOT + '/receipts').json()['items'][0]
    assert lot['id'] == receipt_id and lot['remaining'] == 13 and lot['order_id'] == identity
    assert card['payment']['order_id'] == identity and not card['payment']['payment_authorization']
    attachments = client.get(ROOT + '/receipts/' + receipt_id + '/attachments').json()
    prefix = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n'
    document = prefix + b'xref\n0 2\n0000000000 65535 f \n0000000009 00000 n \ntrailer\n<< /Size 2 /Root 1 0 R >>\nstartxref\n' + str(len(prefix)).encode() + b'\n%%EOF\n'
    upload = client.post(ROOT + '/receipts/' + receipt_id + '/attachments', json={
        'object_version': attachments['object_version'], 'file_name': 'P20-receipt.pdf',
        'mime_type': 'application/pdf', 'content_base64': base64.b64encode(document).decode(), 'note': 'Тестовый акт расхождений'})
    assert upload.status_code == 201, upload.text
    download = client.get(ROOT + '/attachments/' + upload.json()['attachment']['id'] + '/download')
    assert download.status_code == 200 and download.content == document
    evidence = client.get(ROOT + '/receipts/' + receipt_id + '/evidence')
    assert evidence.status_code == 200 and evidence.json()['context']['remaining'] == 13
    from tests.test_receipt_evidence import png
    photo = base64.b64encode(png()).decode()
    recorded = client.post(ROOT + '/receipts/' + receipt_id + '/evidence', json={
        'receipt_version': evidence.json()['context']['receipt_version'],
        'sku_version': evidence.json()['context']['sku_version'], 'idempotency_key': 'p20-receipt-photo',
        'note': 'Фото расхождения P20', 'file_name': 'p20.png', 'mime_type': 'image/png', 'content_base64': photo})
    assert recorded.status_code == 201, recorded.text
    photo_id = recorded.json()['evidence']['attachment_id']
    assert client.get(ROOT + '/receipts/' + receipt_id + '/photos/' + photo_id + '/download').status_code == 200
    printed = client.get(ROOT + '/orders/' + identity + '/print')
    assert printed.status_code == 200 and '&lt;' not in printed.text and '=Тестовый товар' in printed.text
    export = client.post(ROOT + '/orders/' + identity + '/export')
    assert export.status_code == 200, export.text
    wb = golden(export, client.app.state.engine, 'purchase.exported')
    ws = wb['Заказ поставщику']
    assert ws['D2'].value == '=Тестовый товар' and ws['D2'].data_type == 's'
    assert ws['E2'].value == card['quantity'] and ws['J2'].value == 12.34 and ws['K2'].value == 246.8
    assert ws['J2'].number_format == MONEY and ws['F2'].is_date
    assert dict(wb['Условия выгрузки'].values)['Автор'] == 'Имя автора не указано'
    with Session(client.app.state.engine) as db:
        assert db.get(SKU, 'p20-sku').stock == 0
        assert db.get(Receipt, receipt_id).remaining == 13
        assert db.scalar(select(ApprovalExecution)) is not None
        tasks = {row.source for row in db.scalars(select(Task))}
        assert {'acceptance_mismatch', 'quality_claim', 'purchase_payment'} <= tasks
        assert {'purchase.created', 'purchase.received', 'attachment.created', 'receipt.evidence_recorded'} <= set(db.scalars(select(Audit.action)))


@pytest.mark.parametrize('path', ['/workspace', '/options', '/suppliers', '/receipts'])
def test_empty_and_role_denial(client, path):
    result = client.get(ROOT + path)
    assert result.status_code == 200, result.text
    assert result.json()['items'] == [] and result.headers['cache-control'] == 'no-store'
    role(client, 'designer')
    assert client.get(ROOT + path).status_code == 403
    role(client, 'marketplace_manager')
    assert client.get(ROOT + path).status_code == 403
    client.app.state.user = None
    assert client.get(ROOT + path).status_code == 401


def test_cost_redaction_tenant_guard_and_unchanged_write_roles(client):
    _, order = setup_order(client)
    identity = order['id']
    role(client, 'logistician')
    card = client.get(ROOT + '/orders/' + identity).json()
    assert 'unit_cost' not in card and 'total' not in card and card['payment'] is None
    exported = client.post(ROOT + '/orders/' + identity + '/export')
    assert exported.status_code == 200
    wb = load_workbook(BytesIO(base64.b64decode(exported.json()['content_base64'])))
    assert wb['Заказ поставщику'].max_column == 9
    assert client.post(ROOT + '/orders', json={}).status_code == 403
    assert client.patch(ROOT + '/orders/' + identity, json={'version': order['version'], 'action': 'approve'}).status_code == 403
    role(client, 'head', tenant='other-tenant')
    assert client.get(ROOT + '/orders/' + identity).status_code == 404
    assert client.post(ROOT + '/orders/' + identity + '/export').status_code == 404
    assert client.get(ROOT + '/orders/' + identity + '/print').status_code == 404
    assert client.get(ROOT + '/suppliers').json()['items'] == []


def test_quantity_stale_conditions_and_receipt_validation_leave_no_inventory(client):
    s, order = setup_order(client)
    invalid = client.post(ROOT + '/orders', json={'supplier_id': s['id'], 'sku_id': 'p20-sku',
        'quantity': 11, 'unit_cost': '12.34', 'expected_on': '2030-01-01'})
    assert invalid.status_code == 422
    invalid = client.post(ROOT + '/orders', json={'supplier_id': s['id'], 'sku_id': 'p20-sku',
        'quantity': 10, 'unit_cost': '12.34', 'expected_on': '2030-01-01', 'conditions_fingerprint': 'a' * 64})
    assert invalid.status_code == 409
    invalid = client.post(ROOT + '/orders/' + order['id'] + '/receipt', json={'version': order['version'],
        'received': 20, 'defective': 0, 'expires_on': '2030-01-01', 'lot': 'P20-invalid'})
    assert invalid.status_code == 422
    with Session(client.app.state.engine) as db:
        assert db.get(SKU, 'p20-sku').stock == 0
        assert db.scalar(select(Receipt)) is None
        assert len(list(db.scalars(select(PurchaseOrder)))) == 1


def test_replenishment_batch_preview_is_atomic_idempotent_and_checks_every_source(client):
    s, _ = setup_order(client)
    with Session(client.app.state.engine) as db:
        db.get(SKU, 'p20-sku').status = 'active'
        db.add(SKU(id='p20-second', tenant_id='p20-test', code='P20-SECOND', name='Тест P20 второй товар',
            category='Тест', stock=0, cost=Decimal('20'), price=100, status='active'))
        register(db, 'p20-test', 'p20-second', s['id'], moq=10, pack=5)
        db.commit()
    lines = []
    for sku_id in ('p20-sku', 'p20-second'):
        conditions = client.get(ROOT + '/order-conditions', params={'sku_id': sku_id, 'supplier_id': s['id']}).json()
        lines.append({'sku_id': sku_id, 'sku_version': conditions['sku_version'], 'supplier_id': s['id'],
            'supplier_version': conditions['supplier_version'], 'parameter_version': 1,
            'quantity': 10, 'unit_cost': '12.34', 'expected_on': '2030-01-01',
            'conditions_fingerprint': conditions['fingerprint']})
    body = {'idempotency_key': str(uuid4()), 'items': lines}
    preview = client.post(ROOT + '/orders/preview', json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()['total'] == '246.80' and preview.json()['external_writes'] == 0
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(PurchaseOrder)))) == 1  # preview creates nothing
    failed = client.post(ROOT + '/orders/batch', json={**body, 'items': [lines[0], {**lines[1], 'supplier_version': 999}]})
    assert failed.status_code == 409
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(PurchaseOrder)))) == 1
    created = client.post(ROOT + '/orders/batch', json=body)
    assert created.status_code == 201, created.text
    assert len(created.json()['orders']) == 2 and not created.json()['unchanged']
    replay = client.post(ROOT + '/orders/batch', json=body)
    assert replay.status_code == 201 and replay.json()['unchanged']
    assert replay.json()['orders'] == created.json()['orders']
    reused = client.post(ROOT + '/orders/batch', json={**body, 'items': [{**line, 'quantity': 20} for line in lines]})
    assert reused.status_code == 409
    with Session(client.app.state.engine) as db:
        db.get(Supplier, s['id']).version += 1
        db.commit()
    stale = client.post(ROOT + '/orders/batch', json={**body, 'idempotency_key': str(uuid4())})
    assert stale.status_code == 409
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(PurchaseOrder)))) == 3
    role(client, 'logistician')
    assert client.post(ROOT + '/orders/preview', json=body).status_code == 403
    assert client.post(ROOT + '/orders/batch', json=body).status_code == 403


@pytest.mark.parametrize('path', [
    '/suppliers/missing', '/suppliers/missing/profile', '/orders/missing', '/orders/missing/print',
    '/orders/missing/approvals', '/receipts/missing/evidence', '/receipts/missing/attachments',
    '/receipts/missing/photos/missing/download', '/attachments/missing/download',
    '/order-conditions?sku_id=missing&supplier_id=missing',
])
def test_detail_empty_and_unauthenticated(client, path):
    assert client.get(ROOT + path).status_code == 404
    client.app.state.user = None
    assert client.get(ROOT + path).status_code == 401


@pytest.mark.parametrize('method,path', [
    ('post', '/suppliers'), ('put', '/suppliers/missing'), ('patch', '/suppliers/missing'),
    ('patch', '/suppliers/missing/status'), ('put', '/suppliers/missing/profile'),
    ('post', '/orders'), ('post', '/orders/preview'), ('post', '/orders/batch'),
    ('patch', '/orders/missing'), ('post', '/orders/missing/receipt'), ('post', '/orders/missing/export'),
    ('post', '/orders/missing/approvals'), ('post', '/contracts'), ('put', '/contracts/missing'),
    ('post', '/contracts/missing/decision'), ('post', '/receipts/missing/evidence'),
    ('post', '/receipts/missing/attachments'),
])
def test_mutation_role_denial_and_unauthenticated(client, method, path):
    role(client, 'designer')
    assert getattr(client, method)(ROOT + path, json={}).status_code == 403
    client.app.state.user = None
    assert getattr(client, method)(ROOT + path, json={}).status_code == 401


def test_supplier_quote_rfq_use_local_core_exact_totals_role_and_tenant_guards(client):
    s = supplier(client)
    with Session(client.app.state.engine) as db:
        for identity, tenant in [('p20-quote-sku', 'p20-test'), ('other-quote-sku', 'other-tenant')]:
            db.add(SKU(id=identity, tenant_id=tenant, code=identity, name='Товар КП ' + identity,
                category='Тест', stock=0, cost=Decimal('10'), price=100, status='active'))
        db.add(Supplier(id='other-supplier', tenant_id='other-tenant', name='Другой поставщик',
            country='Россия', language='Русский', lead_days=7, moq=10, pack_size=5))
        db.commit()
    card = client.get(ROOT + '/suppliers/' + s['id']).json()
    assert card['quotes'] == []
    assert [product['id'] for product in card['products']] == ['p20-quote-sku']
    body = {'supplier_id': s['id'], 'sku_id': 'p20-quote-sku', 'quantity': 100,
        'unit_price': '2.50', 'shipping': '1000.00', 'duties': '50.00', 'tax': '75.00',
        'certification': '25.00', 'currency': 'USD', 'exchange_rate': '90.000000',
        'rate_date': '2026-11-15', 'source': 'Тест P20 синтетическое коммерческое предложение'}
    created = client.post(ROOT + '/supplier-quotes', json=body)
    assert created.status_code == 201, created.text
    card = client.get(ROOT + '/suppliers/' + s['id']).json()
    quote = card['quotes'][0]
    assert quote['id'] == created.json()['id']
    assert quote['tco_rub'] == '23650.00' and quote['unit_tco'] == '236.50'
    assert quote['sku_code'] == 'p20-quote-sku' and quote['currency'] == 'USD'
    rfq = client.get(ROOT + '/suppliers/' + s['id'] + '/rfq', params={'sku_id': 'p20-quote-sku'})
    assert rfq.status_code == 200, rfq.text
    assert not rfq.json()['sent'] and 'p20-quote-sku' in rfq.json()['text']
    assert 'Запрос коммерческого предложения' in rfq.json()['text']
    assert client.post(ROOT + '/supplier-quotes', json={**body, 'supplier_id': 'other-supplier'}).status_code == 404
    assert client.post(ROOT + '/supplier-quotes', json={**body, 'sku_id': 'other-quote-sku'}).status_code == 404
    assert client.get(ROOT + '/suppliers/' + s['id'] + '/rfq', params={'sku_id': 'other-quote-sku'}).status_code == 404
    assert client.get(ROOT + '/suppliers/other-supplier/rfq', params={'sku_id': 'p20-quote-sku'}).status_code == 404
    assert client.post(ROOT + '/supplier-quotes', json={**body, 'currency': 'RUB', 'exchange_rate': '90'}).status_code == 422
    role(client, 'finance')
    assert client.get(ROOT + '/suppliers/' + s['id']).json()['quotes'][0]['unit_tco'] == '236.50'
    assert client.post(ROOT + '/supplier-quotes', json=body).status_code == 403
    assert client.get(ROOT + '/suppliers/' + s['id'] + '/rfq', params={'sku_id': 'p20-quote-sku'}).status_code == 200
    role(client, 'product_manager')
    assert client.get(ROOT + '/suppliers/' + s['id']).json()['quotes'][0]['unit_tco'] == '236.50'
    role(client, 'designer')
    assert client.post(ROOT + '/supplier-quotes', json=body).status_code == 403
    assert client.get(ROOT + '/suppliers/' + s['id'] + '/rfq', params={'sku_id': 'p20-quote-sku'}).status_code == 403
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(Quote)))) == 1
        assert db.scalar(select(Audit).where(Audit.action == 'supplier.quote_created')) is not None
