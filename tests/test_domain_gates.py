"""Approval gates protect domain transitions and commit evidence atomically."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.security import actor
from apps.api.models import Audit, SKU, now
from apps.api.workspace_models import (
    ContentCard, DesignProject, Idea, PurchaseOrder, QualityDocument, Supplier,
)
from apps.api.contract_models import SupplierContract
from apps.api.approval_policy_models import ApprovalExecution
from test_api import client, login


KINDS = ('idea', 'design_project', 'content_card', 'contract', 'purchase_order')


def object_fixture(client, kind):
    login(client)
    with Session(app.state.engine) as db:
        sku = db.scalar(select(SKU).where(SKU.tenant_id == 'demo'))
        supplier = Supplier(tenant_id='demo', name='Gate supplier', country='RU',
                            language='Russian', lead_days=10, moq=1, pack_size=1)
        db.add(supplier)
        db.flush()
        factories = {
            'idea': lambda: Idea(title='Gate idea', concept='Concept', price=Decimal('100'),
                                cost=Decimal('20'), fees_pct=Decimal('10'),
                                min_margin_pct=Decimal('10'), components={}, status='committee'),
            'design_project': lambda: DesignProject(sku_id=sku.id, preset_id='preset',
                                source_asset_id='source', result_asset_id='result', title='Gate design',
                                brief='Brief', settings={}, status='review'),
            'content_card': lambda: ContentCard(sku_id=sku.id, channel='WB', title='Gate content',
                                description='Description', facts={}),
            'contract': lambda: SupplierContract(supplier_id=supplier.id, reference='GATE-REF',
                                title='Gate contract', terms={}, source_text='Terms', status='review'),
            'purchase_order': lambda: PurchaseOrder(supplier_id=supplier.id, sku_id=sku.id,
                                quantity=3, unit_cost=Decimal('20'), expected_on=date(2030, 1, 1)),
        }
        if kind == 'purchase_order':
            from procurement_fixtures import register
            from apps.api.services.procurement_conditions import Context
            register(db,'demo',sku.id,supplier.id,lead=10,moq=1,pack=1)
            db.flush()
        row = factories[kind]()
        row.tenant_id = 'demo'
        if kind == 'purchase_order':row.conditions_basis=Context(db,'demo').resolve(sku.id,supplier.id)
        db.add(row)
        db.add(QualityDocument(tenant_id='demo', sku_id=sku.id, kind='declaration',
                              number='GATE-DOC', valid_from=now().date()-timedelta(days=1),
                              valid_until=now().date()+timedelta(days=30), file_ref='manual'))
        db.commit()
        return row.id, type(row), row.status


def execute(client, kind, identity, version=1):
    if kind == 'content_card':
        return client.post(f'/content-cards/{identity}/approve', json={'version': version})
    path = {
        'idea': f'/ideas/{identity}',
        'design_project': f'/design/projects/{identity}',
        'contract': f'/contracts/{identity}/decision',
        'purchase_order': f'/purchase-orders/{identity}',
    }[kind]
    call = client.post if kind == 'contract' else client.patch
    return call(path, json={'version': version, 'action': 'approve'})


def review(client, kind, identity, version=1):
    template = client.post('/approval-templates', json={'name': 'Gate review', 'roles': ['head']}).json()
    result = client.post('/approvals', json={'title': 'Gate review', 'template_id': template['id'],
                         'object_type': kind, 'object_id': identity, 'object_version': version})
    assert result.status_code == 201, result.text
    approval = result.json()
    previous = app.dependency_overrides.get(actor)
    app.dependency_overrides[actor] = lambda: {'id': 'second-head', 'tenant_id': 'demo', 'roles': ['head'], 'demo': True}
    try:
        result = client.post(f"/approvals/{approval['id']}/decision",
                             json={'version': approval['version'], 'decision': 'approve'})
    finally:
        if previous is None: app.dependency_overrides.pop(actor, None)
        else: app.dependency_overrides[actor] = previous
    assert result.status_code == 200, result.text
    return approval['id']


def enable(client, kind):
    result = client.put(f'/approval-policies/{kind}',
                        json={'version': 0, 'enabled': True, 'roles': ['head']})
    assert result.status_code == 200, result.text


@pytest.mark.parametrize('kind', KINDS)
def test_domain_action_requires_current_review_and_records_proof(client, kind):
    identity, model, initial_status = object_fixture(client, kind)
    enable(client, kind)
    result = execute(client, kind, identity)
    assert result.status_code == 409, result.text
    with Session(app.state.engine) as db:
        assert db.get(model, identity).status == initial_status
        assert db.get(model, identity).version == 1
        assert not db.scalars(select(ApprovalExecution)).all()
    approval_id = review(client, kind, identity)
    result = execute(client, kind, identity)
    assert result.status_code == 200, result.text
    with Session(app.state.engine) as db:
        row = db.get(model, identity)
        assert row.status == 'approved' and row.version == 2
        proof = db.scalar(select(ApprovalExecution))
        assert proof.approval_id == approval_id
        assert proof.object_id == identity and proof.object_version == 1
        assert proof.policy_snapshot['required_roles'] == ['head']
        assert proof.object_snapshot['status'] == initial_status
    stored = next(item for item in client.get('/approvals').json() if item['id'] == approval_id)
    assert stored['effective_status'] == 'executed'
    assert execute(client, kind, identity, version=2).status_code == 422
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(ApprovalExecution)).all()) == 1


@pytest.mark.parametrize('kind', KINDS)
def test_stale_domain_request_rolls_back_consumed_review(client, kind):
    identity, model, initial_status = object_fixture(client, kind)
    enable(client, kind)
    review(client, kind, identity)
    result = execute(client, kind, identity, version=2)
    assert result.status_code == 409, result.text
    with Session(app.state.engine) as db:
        assert not db.scalars(select(ApprovalExecution)).all()
        assert not db.scalars(select(Audit).where(Audit.action == 'approval.gate_consumed')).all()
        assert db.get(model, identity).version == 1
        assert db.get(model, identity).status == initial_status
    # The failed request hasn't spent the approved review.
    assert execute(client, kind, identity).status_code == 200


@pytest.mark.parametrize('kind', KINDS)
def test_snapshot_modified_without_version_cannot_pass_gate(client, kind):
    identity, model, initial_status = object_fixture(client, kind)
    enable(client, kind)
    review(client, kind, identity)
    with Session(app.state.engine) as db:
        row = db.get(model, identity)
        if kind == 'purchase_order': row.quantity += 1
        else: row.title += ' revised'
        db.commit()
    assert execute(client, kind, identity).status_code == 409
    with Session(app.state.engine) as db:
        assert not db.scalars(select(ApprovalExecution)).all()
        assert db.get(model, identity).status == initial_status


def test_downstream_domain_failure_rolls_back_review_and_transition(client, monkeypatch):
    identity, model, initial_status = object_fixture(client, 'idea')
    enable(client, 'idea')
    review(client, 'idea', identity)

    def unavailable_calendar(*args, **kwargs):
        raise HTTPException(422, 'Calendar unavailable')

    from apps.api.domains import growth
    monkeypatch.setattr(growth, 'exception_task', unavailable_calendar)
    response = execute(client, 'idea', identity)
    assert response.status_code == 422
    with Session(app.state.engine) as db:
        assert db.get(model, identity).version == 1
        assert db.get(model, identity).status == initial_status
        assert not db.scalars(select(ApprovalExecution)).all()
        assert not db.scalars(select(Audit).where(Audit.action == 'approval.gate_consumed')).all()


def test_contract_signature_cannot_skip_gated_domain_approval(client):
    identity, model, _ = object_fixture(client, 'contract')
    enable(client, 'contract')
    signing = {'version': 1, 'action': 'sign', 'signed_reference': 'SIGN-TEST',
               'signed_on': now().date().isoformat()}
    assert client.post(f'/contracts/{identity}/decision', json=signing).status_code == 422
    review(client, 'contract', identity)
    # Finishing the review alone still leaves the contract on its domain review stage.
    assert client.post(f'/contracts/{identity}/decision', json=signing).status_code == 422
    with Session(app.state.engine) as db:
        assert db.get(model, identity).status == 'review'
        assert not db.scalars(select(ApprovalExecution)).all()
    assert execute(client, 'contract', identity).status_code == 200
    signing['version'] = 2
    response = client.post(f'/contracts/{identity}/decision', json=signing)
    assert response.status_code == 200, response.text
    with Session(app.state.engine) as db:
        assert db.get(model, identity).status == 'signed'
        assert len(db.scalars(select(ApprovalExecution)).all()) == 1


@pytest.mark.parametrize('kind', KINDS)
def test_unconfigured_gate_preserves_existing_domain_flow(client, kind):
    identity, _, _ = object_fixture(client, kind)
    result = execute(client, kind, identity)
    assert result.status_code == 200, result.text
    with Session(app.state.engine) as db:
        assert not db.scalars(select(ApprovalExecution)).all()


@pytest.mark.parametrize('kind, role', [('idea', 'product_manager'),
    ('design_project', 'designer'), ('content_card', 'designer'),
    ('contract', 'buyer'), ('purchase_order', 'buyer')])
def test_review_does_not_grant_domain_execution_permission(client, kind, role):
    identity, model, initial_status = object_fixture(client, kind)
    enable(client, kind)
    review(client, kind, identity)
    login(client, role)
    assert execute(client, kind, identity).status_code == 403
    with Session(app.state.engine) as db:
        assert not db.scalars(select(ApprovalExecution)).all()
        assert db.get(model, identity).status == initial_status
