"""HTTP checks for mounted internal modules on a migrated disposable database."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.models import SKU
from apps.api.workspace_models import Idea
from test_api import client, login


def test_financial_routes_reject_operational_roles(client):
    login(client, 'buyer')
    for path in ('/payout-reconciliation/report', '/payout-reconciliation/expected?limit=25',
                 '/order-payments/calendar?start=2026-10-05', '/order-payments/cash-options?limit=25'):
        assert client.get(path).status_code == 403, path
    assert client.get('/order-payments/orders/nonexistent').status_code == 404
    login(client, 'logistician')
    assert client.get('/sku-launch/requests-page?limit=25').status_code == 403


def test_mounted_receipt_registration_is_exact_and_idempotent(client):
    login(client)
    body = {'amount': '19.13', 'reference': 'SYNTHETIC-52', 'source_ref': 'Synthetic statement',
            'source_transaction_id': 'line-1', 'source_note': 'Disposable test entry',
            'idempotency_key': str(uuid4()), 'bank_account_label': 'Synthetic account',
            'received_on': date.today().isoformat(), 'channel': 'WB', 'account': 'Synthetic seller'}
    first = client.post('/payout-reconciliation/receipts', json=body)
    assert first.status_code in (200, 201), first.text
    second = client.post('/payout-reconciliation/receipts', json=body)
    assert second.status_code in (200, 201), second.text
    assert first.json()['id'] == second.json()['id']
    exact = client.get('/payout-reconciliation/receipts/' + first.json()['id']).json()
    assert exact['amount'] == '19.13' and exact['allocated'] == '0.00'
    assert exact['bank_verified'] is False
    assert len(client.get('/payout-reconciliation/receipts?limit=25').json()['items']) == 1


def test_mounted_launch_reservation_blocks_legacy_creation_without_automatic_activation(client):
    import os
    login(client)
    engine = create_engine(os.environ['DATABASE_URL'])
    with Session(engine) as db:
        idea = Idea(tenant_id='demo', title='Synthetic approved idea', status='approved',
                    concept='Synthetic approved concept', version=1, price=Decimal('999'),
                    cost=Decimal('111'), fees_pct=Decimal('30'), min_margin_pct=Decimal('20'), components={})
        db.add(idea)
        db.commit()
        source_id, source_version = idea.id, idea.version
        before = len(db.scalars(select(SKU).where(SKU.tenant_id == 'demo')).all())
    product = {'code': 'SYNTHETIC-LAUNCH', 'name': 'Synthetic draft product', 'category': 'Test category',
               'price': '25.13', 'cost': '4.01', 'channels': [], 'stock': 0}
    body = {'idea_id': source_id, 'idea_version': source_version, 'product': product,
            'source_note': 'Synthetic launch brief', 'price_source_ref': 'Synthetic price',
            'cost_source_ref': 'Synthetic cost', 'idempotency_key': str(uuid4())}
    response = client.post('/sku-launch/requests', json=body)
    assert response.status_code in (200, 201), response.text
    request_id = response.json()['id']
    assert response.json()['status'] == 'pending'
    assert client.post('/catalog', json=product).status_code == 409
    action = {'version': 1, 'action': 'approve', 'reason': 'Synthetic internal decision',
              'idempotency_key': str(uuid4())}
    approved = client.post('/sku-launch/requests/' + request_id + '/actions', json=action)
    assert approved.status_code == 200, approved.text
    with Session(engine) as db:
        assert len(db.scalars(select(SKU).where(SKU.tenant_id == 'demo')).all()) == before
    action = {'version': 2, 'action': 'create_draft', 'reason': 'Synthetic explicit creation',
              'idempotency_key': str(uuid4())}
    created = client.post('/sku-launch/requests/' + request_id + '/actions', json=action)
    assert created.status_code == 200, created.text
    with Session(engine) as db:
        sku = db.get(SKU, created.json()['sku_id'])
        assert sku.status == 'draft' and sku.stock == 0 and sku.ean is None
        assert str(sku.price) == '25.13' and str(sku.cost) == '4.01'
    engine.dispose()
