"""Synthetic v54–57 evidence, only called by disposable restore fixtures."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.models import SKU, now
from apps.api.workspace_models import Supplier, ImportBatch, FinanceLine
from apps.api.domains.finance_mapping import Configure, Capture
from apps.api.services import supplier_sku_conditions as conditions
from apps.api.services import finance_mapping_runtime as mapping
from apps.api.services import buyer_conversations as conversations
from apps.api.services import shipment_plans as shipments


def seed(engine):
    user = {'id': 'fixture', 'tenant_id': 'restore_fixture', 'roles': ['head']}
    with Session(engine) as db:
        sku = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.code != 'RESTORE-LAUNCH'))
        supplier = db.scalar(select(Supplier).where(Supplier.tenant_id == user['tenant_id']))
        conditions.save(db, user, sku.id, supplier.id, conditions.Input.model_validate({
            'version': 0, 'sku_version': sku.version, 'supplier_version': supplier.version,
            'assignment': 'primary', 'state': 'active', 'lead_days': None, 'moq': None,
            'pack_units': None, 'conditions': 'Synthetic manual conditions',
            'source_ref': 'Synthetic operational register', 'effective_on': '2026-01-05',
            'idempotency_key': str(uuid4()),
        }))
        batch = ImportBatch(id='synthetic-mapping-batch', tenant_id=user['tenant_id'],
                            stream='finance:WB:Synthetic', source_key='synthetic-mapping-report',
                            payload_hash='c' * 64, payload={'synthetic': True}, revision=1, row_count=2)
        db.add(batch)
        for identity, article, amount, target in (
            ('synthetic-map-revenue', 'synthetic-revenue', '10.01', sku.id),
            ('synthetic-map-fee', 'synthetic-fee', '-0.03', None),
        ):
            db.add(FinanceLine(id=identity, tenant_id=user['tenant_id'], batch_id=batch.id,
                               source_id=identity, sku_id=target, day=date(2026, 1, 5),
                               channel='WB', account='Synthetic', article=article,
                               amount=Decimal(amount), quantity=1))
        db.flush()
        configured, _ = mapping.configure(db, user, Configure.model_validate({
            'channel': 'WB', 'account': 'Synthetic', 'version': 0,
            'rules': [
                {'source_article': 'synthetic-revenue', 'article_code': 'revenue', 'allocation': 'row_sku'},
                {'source_article': 'synthetic-fee', 'article_code': 'storage', 'allocation': 'revenue_proportional'},
            ], 'source_note': 'Synthetic selected report interpretation', 'idempotency_key': str(uuid4()),
        }).model_dump(mode='json'))
        request = {'policy_id': configured.policy_id, 'policy_version': 1,
                   'start': '2026-01-05', 'end': '2026-01-05',
                   'source_batches': [{'id': batch.id, 'revision': 1, 'payload_hash': batch.payload_hash}]}
        preview = mapping.preview(db, user, request)
        mapping.capture(db, user, Capture.model_validate({
            **request, 'source_hash': preview['source_hash'], 'preview_hash': preview['preview_hash'],
            'source_note': 'Synthetic explicitly captured interpretation', 'idempotency_key': str(uuid4()),
        }).model_dump(mode='json'))
        received = now() - timedelta(minutes=10)
        thread = conversations.create(db, user, conversations.Create.model_validate({
            'sku_id': sku.id, 'channel': 'WB', 'kind': 'question', 'source_id': 'synthetic-question',
            'source_ref': 'Synthetic manually registered question', 'received_at': received,
            'text': 'Synthetic question contact fixture@example.invalid', 'idempotency_key': str(uuid4()),
            'sla': {'basis': 'elapsed', 'minutes': 30, 'source_ref': 'Synthetic declared interval'},
        }))
        conversations.act(db, user, thread['id'], conversations.Action.model_validate({
            'version': 1, 'action': 'reply_recorded', 'text': 'Synthetic internally recorded answer',
            'source_id': 'synthetic-answer', 'source_ref': 'Synthetic answer register',
            'occurred_at': received + timedelta(minutes=5), 'idempotency_key': str(uuid4()),
        }))
        base = {'sku_version': sku.version, 'source_ref': 'Synthetic shipment register',
                'source_note': 'Synthetic quantities only'}
        evidence, _ = shipments.save(db, user, 'create', shipments.PlanInput.model_validate({
            **base, 'sku_id': sku.id, 'channel': 'WB', 'account_label': 'Synthetic',
            'origin_label': 'Synthetic origin', 'destination_label': 'Synthetic destination',
            'declared_slot': None, 'planned_on': '2026-01-05', 'planned_units': 10,
            'idempotency_key': str(uuid4()),
        }).model_dump(mode='json'))
        for version, action, units, final in ((1, 'sent', 10, False), (2, 'accepted', 8, True)):
            shipments.save(db, user, action, shipments.FactInput.model_validate({
                **base, 'version': version, 'units': units, 'accepted_final': final,
                'observed_on': '2026-01-05', 'idempotency_key': str(uuid4()),
            }).model_dump(mode='json'), evidence.plan_id)
        db.commit()
