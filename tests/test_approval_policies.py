from decimal import Decimal
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Approval, Audit
from apps.api.approval_policy_models import ApprovalPolicy, ApprovalExecution
from apps.api.services.approval_gates import bind_approval, consume_gate, requirements, route_satisfies
from apps.api.services import approval_objects as objects
from test_api import client, login
from test_object_approvals import FACTORIES


def config(**values):
    return {'version': 0, 'enabled': True, 'roles': ['head'], 'mode': 'sequential',
            'amount_threshold': None, 'threshold_roles': [], **values}


def insert(db, kind='idea', tenant='demo'):
    row = FACTORIES[kind](); row.tenant_id = tenant
    db.add(row); db.flush(); db.refresh(row)
    return row


def permit(db, row, kind='idea', tenant='demo', route=None):
    required = requirements(db, tenant, kind, row)
    a = Approval(tenant_id=tenant, title='Проверка', description='', requester='head', requester_roles=['head'],
                 template_id='template', route=route or required['required_roles'], mode=required['mode'],
                 object_type=kind, object_id=row.id, object_version=row.version,
                 snapshot=objects.snapshot(kind, row), status='approved')
    db.add(a); db.flush(); bind_approval(db, a, required)
    db.flush()
    return a


def user(tenant='demo'):
    return {'id': 'head', 'tenant_id': tenant, 'roles': ['head']}


def test_policy_defaults_permissions_cas_and_validation(client):
    login(client)
    values = client.get('/approval-policies').json()
    assert {v['object_type'] for v in values} == {'idea','design_project','content_card','contract','purchase_order','packaging_label','price_change','advertising_change','expense_request'}
    assert all(v['version'] == 0 and v['enabled']==(v['object_type']=='expense_request') for v in values)
    assert 'analyst' in next(v for v in values if v['object_type'] == 'idea')['allowed_roles']
    saved = client.put('/approval-policies/idea', json=config())
    assert saved.status_code == 200, saved.text
    assert saved.json()['version'] == 1
    assert client.put('/approval-policies/idea', json=config()).status_code == 409
    assert client.put('/approval-policies/idea', json=config(version=1, roles=['finance'])).status_code == 422
    assert client.put('/approval-policies/idea', json=config(version=1, amount_threshold='100', threshold_roles=['analyst'])).status_code == 422
    assert client.put('/approval-policies/purchase_order', json=config(amount_threshold='100.001', threshold_roles=['finance'])).status_code == 422
    assert client.put('/approval-policies/purchase_order', json=config(amount_threshold='NaN', threshold_roles=['finance'])).status_code == 422
    assert client.put('/approval-policies/idea', json=config(version=1, threshold_roles=['head'])).status_code == 422
    login(client, 'product_manager')
    assert client.put('/approval-policies/idea', json=config(version=1)).status_code == 403
    login(client, 'viewer')
    visible = client.get('/approval-policies').json()
    assert {v['object_type'] for v in visible} == {'content_card','price_change','advertising_change'}
    assert all('amount_threshold' not in v and 'change_pct_threshold' not in v for v in visible)


def test_decimal_threshold_strict_and_order(client):
    login(client)
    assert client.put('/approval-policies/purchase_order', json=config(roles=['buyer'], amount_threshold='60.00', threshold_roles=['finance', 'head'])).status_code == 200
    with Session(app.state.engine) as db:
        row = insert(db, 'purchase_order')
        value = requirements(db, 'demo', 'purchase_order', row)
        assert value['amount'] == '60' or Decimal(value['amount']) == Decimal('60.00')
        assert not value['threshold_triggered'] and value['required_roles'] == ['buyer']
        row.unit_cost = Decimal('20.01')
        value = requirements(db, 'demo', 'purchase_order', row)
        assert value['threshold_triggered'] and value['required_roles'] == ['buyer', 'finance', 'head']
        assert route_satisfies(['buyer', 'logistician', 'finance', 'head'], 'sequential', value)
        assert not route_satisfies(['head', 'finance', 'buyer'], 'sequential', value)
        assert not route_satisfies(['buyer', 'finance', 'head'], 'parallel', value)
        row.unit_cost = Decimal('19.99')
        assert not requirements(db, 'demo', 'purchase_order', row)['threshold_triggered']


def test_gate_atomic_consumption_replay_stale_and_tenant(client):
    login(client)
    assert client.put('/approval-policies/idea', json=config()).status_code == 200
    with Session(app.state.engine) as db:
        row = insert(db)
        with pytest.raises(HTTPException) as error: consume_gate(db, user(), 'idea', row, 'approve')
        assert error.value.status_code == 409
        a = permit(db, row)
        db.commit(); identity, approval_id = row.id, a.id
        row = objects.object_row(db, 'idea', identity, 'demo', lock=True)
        consume_gate(db, user(), 'idea', row, 'approve')
        db.rollback()
        assert not db.scalars(select(ApprovalExecution)).all()
        row = objects.object_row(db, 'idea', identity, 'demo', lock=True)
        evidence = consume_gate(db, user(), 'idea', row, 'approve')
        assert evidence.approval_id == approval_id and evidence.policy_snapshot['version'] == 1
        db.commit()
        with pytest.raises(HTTPException): consume_gate(db, user(), 'idea', row, 'approve')
        assert len(db.scalars(select(ApprovalExecution)).all()) == 1
        assert len(db.scalars(select(Audit).where(Audit.action == 'approval.gate_consumed')).all()) == 1
        foreign = insert(db, tenant='foreign')
        with pytest.raises(HTTPException) as error: consume_gate(db, user(), 'idea', foreign, 'approve')
        assert error.value.status_code == 404


@pytest.mark.parametrize('change', ['version', 'snapshot', 'policy', 'unbound', 'route'])
def test_old_or_insufficient_review_cannot_authorize(client, change):
    login(client)
    client.put('/approval-policies/idea', json=config())
    with Session(app.state.engine) as db:
        row = insert(db); a = permit(db, row)
        if change == 'version': row.version += 1
        elif change == 'snapshot': row.concept = 'Другие условия'
        elif change == 'policy': db.scalar(select(ApprovalPolicy)).version += 1
        elif change == 'unbound':
            from apps.api.approval_policy_models import ApprovalPolicyBinding
            db.delete(db.scalar(select(ApprovalPolicyBinding)))
        elif change == 'route': a.route = ['analyst']
        db.commit()
        with pytest.raises(HTTPException) as error: consume_gate(db, user(), 'idea', row, 'approve')
        assert error.value.status_code == 409
        assert not db.scalars(select(ApprovalExecution)).all()


def test_disabled_policy_and_tenant_configuration_independent(client):
    login(client)
    client.put('/approval-policies/idea', json=config())
    with Session(app.state.engine) as db:
        row = insert(db, tenant='foreign')
        assert consume_gate(db, user('foreign'), 'idea', row, 'approve') is None
        assert requirements(db, 'foreign', 'idea', row)['version'] == 0
    assert client.put('/approval-policies/idea', json=config(version=1, enabled=False)).status_code == 200
    with Session(app.state.engine) as db:
        row = insert(db)
        assert consume_gate(db, user(), 'idea', row, 'approve') is None
        assert not db.scalars(select(ApprovalExecution)).all()


def test_requirements_do_not_disclose_money_or_foreign_objects(client):
    login(client)
    client.put('/approval-policies/purchase_order', json=config(amount_threshold='60', threshold_roles=['finance']))
    with Session(app.state.engine) as db:
        row = insert(db, 'purchase_order'); foreign = insert(db, 'purchase_order', 'foreign')
        db.commit(); identity, foreign_id = row.id, foreign.id
    login(client, 'logistician')
    response = client.get('/approval-policies/purchase_order/objects/' + identity)
    assert response.status_code == 200
    assert 'amount' not in response.json() and 'amount_threshold' not in response.json()
    assert client.get('/approval-policies/purchase_order/objects/' + foreign_id).status_code == 404
    login(client, 'designer')
    assert client.get('/approval-policies/purchase_order/objects/' + identity).status_code == 403


def test_policy_changes_invalidate_pending_review_without_blocking_replacement(client):
    login(client)
    client.put('/approval-policies/idea', json=config())
    with Session(app.state.engine) as db:
        row = insert(db); db.commit(); identity = row.id
    route = client.post('/approval-templates', json={'name': 'Тест политики', 'roles': ['head']}).json()
    body = {'title': 'Согласовать идею', 'template_id': route['id'], 'object_type': 'idea',
            'object_id': identity, 'object_version': 1}
    old = client.post('/approvals', json=body).json()
    assert client.put('/approval-policies/idea', json=config(version=1, roles=['analyst', 'head'])).status_code == 200
    shown = next(a for a in client.get('/approvals').json() if a['id'] == old['id'])
    assert shown['effective_status'] == 'invalidated' and not shown['policy_current']
    assert client.post('/approvals/' + old['id'] + '/decision', json={'decision': 'approve', 'version': 1}).status_code == 409
    new = client.post('/approvals', json=body)
    assert new.status_code == 201, new.text
    assert new.json()['route'] == ['analyst', 'head']
    with Session(app.state.engine) as db:
        assert db.get(Approval, old['id']).status == 'invalidated'


def test_threshold_route_is_frozen_at_review_creation(client):
    login(client)
    assert client.put('/approval-policies/purchase_order', json=config(roles=['buyer'], amount_threshold='59.99', threshold_roles=['finance', 'head'])).status_code == 200
    with Session(app.state.engine) as db:
        row = insert(db, 'purchase_order'); db.commit(); identity = row.id
    route = client.post('/approval-templates', json={'name': 'Лёгкий шаблон', 'roles': ['head']}).json()
    result = client.post('/approvals', json={'title': 'Согласовать заказ', 'template_id': route['id'],
        'object_type': 'purchase_order', 'object_id': identity, 'object_version': 1})
    assert result.status_code == 201, result.text
    assert result.json()['route'] == ['buyer', 'finance', 'head']
