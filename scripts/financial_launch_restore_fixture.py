"""Explicit synthetic v51–53 sources; never points at the business database."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.models import SKU
from apps.api.workspace_models import Idea, PurchaseOrder, Supplier
from apps.api.domains.payout_reconciliation import ExpectedInput, ReceiptInput, Preview, Record
from apps.api.services import order_payments, payout_reconciliation, sku_launch


def seed(engine):
    user = {'id': 'fixture', 'tenant_id': 'restore_fixture', 'roles': ['head']}
    with Session(engine) as db:
        sku = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id']))
        supplier = db.scalar(select(Supplier).where(Supplier.tenant_id == user['tenant_id']))
        order = PurchaseOrder(id='synthetic-payment-order', tenant_id=user['tenant_id'], supplier_id=supplier.id,
                              sku_id=sku.id, quantity=2, unit_cost=Decimal('25.13'),
                              expected_on=date(2026, 1, 5), status='approved', version=1,
                              approved_by='synthetic', note='Synthetic previously approved order')
        db.add(order)
        db.flush()
        base = {'order_version': 1, 'source_ref': 'Synthetic internal terms', 'source_note': 'Synthetic readiness only'}
        order_payments.save(db, user, order.id, order_payments.TermsInput.model_validate({
            **base, 'version': 0, 'idempotency_key': str(uuid4()),
            'stages': [{'stage_id': 'full', 'label': 'Synthetic obligation', 'due_on': '2026-01-05', 'amount': '50.26'}],
        }), 'terms')
        order_payments.save(db, user, order.id, order_payments.ActionInput.model_validate({
            **base, 'version': 1, 'idempotency_key': str(uuid4()),
        }), 'confirm')
        order_payments.save(db, user, order.id, order_payments.PaymentInput.model_validate({
            **base, 'version': 2, 'idempotency_key': str(uuid4()), 'stage_id': 'full',
            'amount': '10.01', 'paid_on': '2026-01-05',
        }), 'payment')
        common = {'amount': '17.13', 'reference': 'SYNTHETIC-PAIR', 'source_ref': 'Synthetic document',
                  'source_transaction_id': 'synthetic-row', 'source_note': 'Synthetic registered facts',
                  'channel': 'WB', 'account': 'Synthetic seller'}
        expected, _ = payout_reconciliation.create(db, user, 'expected', ExpectedInput.model_validate({
            **common, 'idempotency_key': str(uuid4()), 'expected_on': '2026-01-05',
        }).model_dump(mode='json'))
        receipt, _ = payout_reconciliation.create(db, user, 'receipt', ReceiptInput.model_validate({
            **common, 'idempotency_key': str(uuid4()), 'received_on': '2026-01-05',
            'bank_account_label': 'Synthetic bank label',
        }).model_dump(mode='json'))
        pair = Preview.model_validate({'expected_id': expected.id, 'expected_version': 1,
                                      'receipt_id': receipt.id, 'receipt_version': 1,
                                      'date_window_days': 0, 'tolerance': '0.00'}).model_dump(mode='json')
        preview = payout_reconciliation.preview(db, user, pair)
        payout_reconciliation.record(db, user, Record.model_validate({
            **pair, 'preview_hash': preview['preview_hash'], 'action': 'allocate', 'allocation': '17.13',
            'accept_shortfall': False, 'source_note': 'Synthetic full allocation', 'idempotency_key': str(uuid4()),
        }).model_dump(mode='json'))
        idea = Idea(id='synthetic-launch-idea', tenant_id=user['tenant_id'], title='Synthetic approved idea',
                    concept='Synthetic approved source, no external approval', status='approved', version=1,
                    price=Decimal('999.00'), cost=Decimal('111.00'), fees_pct=Decimal('30'),
                    min_margin_pct=Decimal('20'), components={})
        db.add(idea)
        db.flush()
        request = sku_launch.create(db, user, sku_launch.Create.model_validate({
            'idea_id': idea.id, 'idea_version': 1, 'idempotency_key': str(uuid4()),
            'product': {'code': 'RESTORE-LAUNCH', 'name': 'Synthetic authored draft', 'category': 'Synthetic',
                        'price': '25.13', 'cost': '4.01', 'stock': 0, 'channels': []},
            'source_note': 'Synthetic launch request', 'price_source_ref': 'Synthetic authored price',
            'cost_source_ref': 'Synthetic authored cost',
        }))
        for version, action in ((1, 'approve'), (2, 'create_draft')):
            sku_launch.action(db, user, request['id'], sku_launch.Action.model_validate({
                'version': version, 'action': action, 'reason': 'Synthetic internal decision',
                'idempotency_key': str(uuid4()),
            }))
        db.commit()
