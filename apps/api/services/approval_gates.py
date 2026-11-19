"""Check and consume a review in the domain action's transaction, without commit."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import Approval, Notification
from ..approval_policy_models import ApprovalPolicy, ApprovalExecution, ApprovalPolicyBinding
from . import approval_objects as objects
from .audit import log

KINDS = ('idea', 'design_project', 'content_card', 'contract', 'purchase_order', 'packaging_label', 'price_change', 'advertising_change','expense_request')

GATED_KINDS = (*KINDS, 'launch_budget_overage')


def policy_dict(policy, kind=None):
    if policy is None:
        return {'object_type': kind, 'forbid_self_decision': kind in ('price_change','expense_request','purchase_order'), 'enabled': kind=='expense_request', 'roles': ['head'], 'mode': 'sequential',
                'amount_threshold': None, 'change_pct_threshold': None, 'threshold_roles': [], 'version': 0}
    return {key: (str(value) if isinstance(value, Decimal) else value)
            for key in ('object_type', 'enabled', 'forbid_self_decision', 'roles', 'mode', 'amount_threshold', 'change_pct_threshold', 'threshold_roles', 'version')
            for value in [getattr(policy, key)]}


def requirements(db, tenant, kind, row):
    # Lock order: domain object -> policy -> approval. Policy updates don't lock objects.
    # Read-only projections (snapshots of «Мой день», approvals lists) may not lock rows.
    query = select(ApprovalPolicy).where(ApprovalPolicy.tenant_id == tenant, ApprovalPolicy.object_type == kind)
    if "projection-request" not in db.info:
        query = query.with_for_update()
    policy = db.scalar(query.execution_options(populate_existing=True))
    config = policy_dict(policy, kind)
    if kind == 'launch_budget_overage':
        config = {**config, 'enabled': True, 'roles': ['head'], 'mode': 'sequential', 'forbid_self_decision': True}
    if kind=='expense_request':
        config={**config,'enabled':True}
        if 'head' not in config['roles']:config['roles']=[*config['roles'],'head']
    roles = list(config['roles'])
    amount = Decimal(row.quantity) * row.unit_cost if kind == 'purchase_order' else abs(row.amount) if kind in ('expense_request', 'launch_budget_overage') else None
    threshold = config['amount_threshold']
    percentage=None
    if kind in {'price_change','advertising_change'} and row.baseline_amount > 0:
        percentage=abs(row.amount-row.baseline_amount)*100/row.baseline_amount
    triggered = (amount is not None and threshold is not None and amount > Decimal(threshold)) or (kind in {'price_change','advertising_change'} and config['change_pct_threshold'] is not None and (percentage is None or percentage > Decimal(config['change_pct_threshold'])))
    if triggered:
        roles.extend(role for role in config['threshold_roles'] if role not in roles)
    return {**config, 'required_roles': roles, 'threshold_triggered': triggered,
            'amount': str(amount) if amount is not None else None, 'percentage': str(percentage) if percentage is not None else None}


def route_satisfies(route, mode, required):
    if mode != required['mode'] or not set(required['required_roles']).issubset(route):
        return False
    # Extra reviewers are allowed, but a sequential policy fixes the relative order.
    return mode != 'sequential' or [r for r in route if r in required['required_roles']] == required['required_roles']


def validate_route(db, tenant, kind, row, route, mode):
    required = requirements(db, tenant, kind, row)
    if required['enabled'] and not route_satisfies(route, mode, required):
        raise HTTPException(422, 'Маршрут не соответствует обязательной политике: ' + ', '.join(required['required_roles']))
    return required


required_route = requirements


def bind_approval(db, approval, required):
    if required['enabled']:
        db.flush()
        db.add(ApprovalPolicyBinding(tenant_id=approval.tenant_id, approval_id=approval.id,
            policy_version=required['version'], requirements=required))


def normalise(required):
    # Defaults added in v15 preserve older bindings when the new threshold is unset.
    return {**required,'forbid_self_decision':required.get('forbid_self_decision',required.get('object_type') in ('price_change','expense_request','purchase_order')),'change_pct_threshold':required.get('change_pct_threshold'),'percentage':required.get('percentage')}


def binding_current(db, approval, row=None):
    binding = db.scalar(select(ApprovalPolicyBinding).where(ApprovalPolicyBinding.tenant_id == approval.tenant_id,
        ApprovalPolicyBinding.approval_id == approval.id))
    row = row or objects.object_row(db, approval.object_type, approval.object_id, approval.tenant_id)
    if row is None: return False
    required = requirements(db, approval.tenant_id, approval.object_type, row)
    if not required['enabled']: return True
    return binding is not None and binding.policy_version == required['version'] and normalise(binding.requirements) == normalise(required)


def consume_gate(db, user, object_type, row, action):
    if object_type not in GATED_KINDS:
        raise ValueError('Unsupported approval gate object')
    if row.tenant_id != user['tenant_id']:
        raise HTTPException(404, 'Объект не найден')
    required = requirements(db, user['tenant_id'], object_type, row)
    if not required['enabled']:
        return None
    candidates = db.scalars(select(Approval).where(Approval.tenant_id == user['tenant_id'],
        Approval.object_type == object_type, Approval.object_id == row.id,
        Approval.object_version == objects.object_version(object_type,row), Approval.status == 'approved')
        .order_by(Approval.created_at.desc()).with_for_update().execution_options(populate_existing=True)).all()
    for approval in candidates:
        if not objects.current(db, approval, row) or not binding_current(db, approval, row) or not route_satisfies(approval.route, approval.mode, required):
            continue
        if db.scalar(select(ApprovalExecution.id).where(ApprovalExecution.tenant_id == user['tenant_id'],
            ApprovalExecution.approval_id == approval.id)):
            continue
        evidence = ApprovalExecution(tenant_id=user['tenant_id'], approval_id=approval.id,
            object_type=object_type, object_id=row.id, object_version=objects.object_version(object_type,row), action=action,
            actor=user['id'], policy_snapshot=required, object_snapshot=objects.snapshot(object_type, row))
        db.add(evidence)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'Согласование уже использовано; обновите объект')
        log(db, user, 'approval.gate_consumed', {'approval_id': approval.id, 'object_type': object_type,
            'object_id': row.id, 'object_version': row.version, 'action': action,
            'policy_version': required['version'], 'required_roles': required['required_roles']})
        return evidence
    raise HTTPException(409, 'Требуется завершённое согласование текущей версии по обязательному маршруту: ' + ', '.join(required['required_roles']))


def request_required(db, user, kind, row, description):
    """Open a mandatory domain approval inside the caller's transaction."""
    required = requirements(db, row.tenant_id, kind, row)
    approval = Approval(tenant_id=row.tenant_id, title=row.title, description=description,
        requester=user['id'], requester_roles=user['roles'], template_id='domain:' + kind,
        route=required['required_roles'], mode=required['mode'], object_type=kind, object_id=row.id,
        object_version=objects.object_version(kind, row), snapshot=objects.snapshot(kind, row))
    db.add(approval)
    db.flush()
    bind_approval(db, approval, required)
    for index, role in enumerate(approval.route if approval.mode == 'parallel' else approval.route[:1]):
        db.add(Notification(tenant_id=row.tenant_id, kind='approval.waiting', object_ref=f'{approval.id}:{index}',
                            role=role, title='Требуется согласование: ' + row.title))
    log(db, user, 'approval.created', {'id': approval.id, 'object_type': kind,
        'object_id': row.id, 'object_version': approval.object_version, 'route': approval.route})
    return approval
