"""Fenced execution. Unknown external outcomes are reconciled, never resent."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, func, update, or_
from sqlalchemy.orm import Session
from ..models import SKU, now
from ..workspace_models import Review, PurchaseOrder, Supplier
from ..autopilot_models import AutopilotControl as Control, AutopilotPolicy as Policy, AutopilotAction as Action
from ..autopilot_schemas import Settings
from ..connectors.autopilot import MarketplaceExecutor, ExecutionError, enabled
from ..security import permissions
from .autopilot import EXTERNAL, can_operate, lease, transition, record, scan_tick
from .autopilot_planning import proposals
from .marketplace_work import instant, digest, configured_tenant, account_key
from .lifecycle import permitted_actor
from .marketplace_data_policy import business_day


def current_proposal(db, policy, action, at):
    if action.kind == 'finance':
        from .autopilot_finance import fact_snapshot, entries_for
        from ..marketplace_work_models import MarketplaceFact
        fact = db.scalar(select(MarketplaceFact).where(MarketplaceFact.tenant_id == action.tenant_id,
            MarketplaceFact.id == action.payload['fact_id']))
        return bool(fact and {**fact_snapshot(fact, None, policy.configuration_version), 'entries': entries_for(fact, policy)} == action.source_snapshot)
    if action.kind == 'development':
        from ..discovery_models import DevelopmentDossier
        from .development import evidence
        row = db.scalar(select(DevelopmentDossier).where(DevelopmentDossier.tenant_id == action.tenant_id,
            DevelopmentDossier.id == action.target_ref))
        return bool(row and {'dossier_id': row.id, 'version': row.version, 'stage': row.stage,
                            'source_hash': evidence(db, row)[-1]} == action.source_snapshot)
    values = dict(policy.settings)
    if action.sku_id:
        values['sku_ids'] = [action.sku_id]
    # Rebuild from current sources, including fresh history, expense validity,
    # source ownership and the current supplier / content / review versions.
    scoped = SimpleNamespace(id=policy.id, tenant_id=policy.tenant_id, kind=policy.kind,
        provider=policy.provider, settings=values, cursor='')
    candidates, _ = proposals(db, scoped, at, limit=100, target_id=action.target_ref if action.kind == 'reply' else None)
    return any(p['target_ref'] == action.target_ref and not p['blocked'] and
        digest(p['snapshot']) == action.source_hash and p['payload'] == action.payload for p in candidates)


def reserve(db, policy, action, control, at):
    amount = Decimal(action.result.get('requested_budget') or '0')
    if amount <= 0 or action.reserved_on is not None:
        return True
    day = at.astimezone(ZoneInfo('Europe/Moscow')).date()
    total = db.scalar(select(func.coalesce(func.sum(Action.reserved_amount), 0)).where(
        Action.tenant_id == action.tenant_id, Action.reserved_on == day))
    own = db.scalar(select(func.coalesce(func.sum(Action.reserved_amount), 0)).where(
        Action.tenant_id == action.tenant_id, Action.policy_id == policy.id, Action.reserved_on == day))
    cap = Decimal(policy.settings.get('daily_budget', '0'))
    if cap <= 0 or control.daily_budget <= 0 or total + amount > control.daily_budget or own + amount > cap:
        transition(db, action, 'blocked', 'daily_budget_exceeded')
        return False
    action.reserved_amount, action.reserved_on = amount, day
    record(db, action, 'budget_reserved', 'system:autopilot', amount=str(amount), day=str(day))
    return True


def internal(db, policy, action, user, at):
    if action.kind == 'finance':
        from .autopilot_finance import apply
        return apply(db, action)
    if action.kind == 'development':
        from ..discovery_models import DevelopmentDossier
        from .development import next_task
        row = db.scalar(select(DevelopmentDossier).where(DevelopmentDossier.tenant_id == action.tenant_id,
            DevelopmentDossier.id == action.target_ref).with_for_update())
        next_task(db, row)
        return {'state': 'succeeded', 'scope': 'next_task_created', 'external_writes': 0}
    if action.kind == 'purchase':
        from .approval_gates import requirements, consume_gate
        from .committee_launch import plan_for_sku
        from .operations import exception_task, emit
        from . import procurement_conditions
        product = db.scalar(select(SKU).where(SKU.tenant_id == action.tenant_id,
            SKU.id == action.sku_id).with_for_update())
        if product is None or product.status in ('paused', 'archived'):
            return {'state': 'blocked', 'reason': 'sku_switched_off'}
        supplier = db.scalar(select(Supplier).where(Supplier.tenant_id == action.tenant_id,
            Supplier.id == action.payload['supplier_id']).with_for_update())
        if not supplier or supplier.status in ('blocked', 'found'):
            return {'state': 'blocked', 'reason': 'supplier_terms_unconfirmed'}
        quantity = action.payload['quantity']
        if not 1 <= quantity <= 10000000 or quantity < supplier.moq or quantity % supplier.pack_size or Decimal(action.payload['unit_cost']) <= 0:
            return {'state': 'blocked', 'reason': 'order_quantity_invalid'}
        purchase = PurchaseOrder(sku_id=product.id, supplier_id=supplier.id,
                                 quantity=quantity, unit_cost=Decimal(action.payload['unit_cost']))
        try:
            plan = plan_for_sku(db, user, product.id, 'before_purchase', order=purchase)
        except HTTPException as error:
            if error.status_code not in (403, 409, 422):
                raise
            return {'state': 'blocked', 'reason': 'committee_purchase_blocked'}
        requires_launch_approval = plan is not None and plan.launched_on is None
        basis = {}
        if requires_launch_approval:
            basis = procurement_conditions.locked(db, action.tenant_id, product.id, supplier.id)
            try:
                procurement_conditions.validate_quantity(basis, quantity, require_complete=True)
            except HTTPException as error:
                if error.status_code != 422:
                    raise
                return {'state': 'blocked', 'reason': 'supplier_terms_unconfirmed'}
        row = PurchaseOrder(tenant_id=action.tenant_id, sku_id=action.sku_id, **{
            k: action.payload[k] for k in ('supplier_id', 'quantity')},
            unit_cost=Decimal(action.payload['unit_cost']), expected_on=date.fromisoformat(action.payload['expected_on']),
            status='draft', note='Автопилот: ' + action.id, conditions_basis=basis)
        db.add(row)
        db.flush()
        if requires_launch_approval or requirements(db, action.tenant_id, 'purchase_order', row)['enabled']:
            exception_task(db, action.tenant_id, 'purchase_order_approve', row.id, 'Утвердить заказ автопилота', 'head')
        else:
            consume_gate(db, user, 'purchase_order', row, 'approve')
            row.status, row.approved_by = 'approved', user['id']
            exception_task(db, action.tenant_id, 'purchase_payment', row.id, 'Подготовить оплату заказа автопилота', 'finance')
        exception_task(db, action.tenant_id, 'autopilot_supplier_send', row.id,
            'Передать поставщику заказ ' + row.id[:8] + ' и подтвердить срок', 'buyer')
        emit(db, action.tenant_id, 'purchase_order.created', {'order_id': row.id})
        return {'state': 'succeeded', 'order_id': row.id, 'order_status': row.status,
                'scope': 'internal_order', 'supplier_notified': False, 'external_writes': 0}
    if action.kind == 'shipment':
        from .shipment_plans import save
        from .operations import exception_task
        body = {'idempotency_key': action.id, 'sku_id': action.sku_id,
            'sku_version': action.source_snapshot['sku_version'], 'channel': {'wb': 'WB', 'ozon': 'Ozon'}[action.provider],
            'account_label': action.provider.upper(), 'origin_label': action.payload['origin'],
            'destination_label': action.payload['destination'], 'declared_slot': None,
            'planned_on': str(business_day(at)), 'planned_units': action.payload['quantity'],
            'source_ref': 'Автопилот ' + action.id, 'source_note': 'Расчёт по продажам, остаткам и доступным партиям; слот площадки не забронирован'}
        evidence, _ = save(db, user, 'create', body)
        task = exception_task(db, action.tenant_id, 'autopilot_shipment_booking', evidence.plan_id,
            'Забронировать слот и подтвердить поставку: ' + action.title, 'logistician')
        db.flush()
        return {'state': 'succeeded', 'plan_id': evidence.plan_id, 'scope': 'internal_plan',
                'marketplace_slot_booked': False, 'slot_task_id': task.id, 'external_writes': 0}
    return {'state': 'blocked', 'reason': 'executor_unavailable'}


def claim(engine, identity, at):
    from ..marketplace_work_models import MarketplaceAccount as Account
    with Session(engine) as db:
        lease(db)
        head = db.execute(select(Action.policy_id, Action.tenant_id).where(Action.id == identity)).first()
        if not head:
            return None
        control = db.scalar(select(Control).where(Control.tenant_id == head.tenant_id).with_for_update())
        policy = db.scalar(select(Policy).where(Policy.id == head.policy_id, Policy.tenant_id == head.tenant_id).with_for_update())
        action = db.scalar(select(Action).where(Action.id == identity).with_for_update().execution_options(populate_existing=True))
        if not policy or not action or policy.tenant_id != action.tenant_id:
            return None
        if action.status not in ('queued', 'running', 'verifying', 'uncertain') or instant(action.next_attempt_at) > at:
            return None
        if action.lease_until and instant(action.lease_until) > at:
            return None
        user = permitted_actor(db, policy)
        if not user or not can_operate(user, action.kind):
            if action.submitted_at is None:
                transition(db, action, 'blocked', 'authority_revoked')
            db.commit()
            return None
        submitted = action.submitted_at is not None
        if not submitted and action.kind in EXTERNAL and not enabled(action.provider, action.kind, action.tenant_id):
            transition(db, action, 'blocked', 'live_executor_disabled')
            db.commit()
            return None
        if action.kind in EXTERNAL:
            account = db.scalar(select(Account).where(Account.tenant_id == action.tenant_id, Account.id == action.account_id).with_for_update())
            if not account or action.tenant_id != configured_tenant() or account.account_key != account_key(action.provider):
                transition(db, action, 'uncertain' if submitted else 'blocked', 'account_identity_changed')
                action.next_attempt_at = at + timedelta(days=1)
                db.commit()
                return None
            if account.next_request_at and instant(account.next_request_at) > at:
                action.next_attempt_at = instant(account.next_request_at)
                db.commit()
                return None
        if not submitted:
            if not control or control.paused:
                return None
            if policy.mode not in ('auto', 'approval') or policy.version != action.policy_version:
                transition(db, action, 'blocked', 'policy_changed')
                db.commit()
                return None
            if policy.mode == 'approval' and not action.approved_by:
                transition(db, action, 'awaiting_approval', 'approval_required')
                db.commit()
                return None
            if not current_proposal(db, policy, action, at):
                transition(db, action, 'superseded', 'source_changed')
                db.commit()
                return None
            if not reserve(db, policy, action, control, at):
                db.commit()
                return None
        if action.kind not in EXTERNAL:
            result = internal(db, policy, action, user, at)
            action.result = {**action.result, **result}
            if result['state'] == 'blocked':
                action.reserved_amount, action.reserved_on = 0, None
            transition(db, action, result['state'], result.get('reason', 'internal_result_verified'))
            db.commit()
            return None
        account.next_request_at = at + timedelta(seconds=180)
        token = str(uuid4())
        action.lease_token, action.lease_until = token, at + timedelta(minutes=3)
        action.attempts += 1
        transition(db, action, 'verifying' if submitted else 'running', 'readback_pending' if submitted else 'preflight_pending')
        result = {'id': action.id, 'token': token, 'tenant': action.tenant_id, 'provider': action.provider,
                  'kind': action.kind, 'payload': action.payload, 'submitted': submitted}
        db.commit()
        return result


def persist(engine, job, *, state, reason, result=None, external_id=None, submit=False, retry_after=60):
    with Session(engine) as db:
        lease(db)
        head = db.execute(select(Action.tenant_id, Action.policy_id).where(Action.id == job['id'])).first()
        if not head:
            return False
        control = db.scalar(select(Control).where(Control.tenant_id == head.tenant_id).with_for_update())
        policy = db.scalar(select(Policy).where(Policy.tenant_id == head.tenant_id, Policy.id == head.policy_id).with_for_update())
        action = db.scalar(select(Action).where(Action.id == job['id'], Action.tenant_id == head.tenant_id, Action.lease_token == job['token']).with_for_update())
        if not action or not action.lease_until or instant(action.lease_until) <= now():
            return False
        if submit:
            user = permitted_actor(db, policy) if policy else None
            if not policy or policy.version != action.policy_version or policy.mode not in ('auto', 'approval') or not control or control.paused or not user or not can_operate(user, action.kind) or not current_proposal(db, policy, action, now()):
                transition(db, action, 'blocked', 'preflight_authority_or_source_changed')
                db.commit()
                return False
            action.submitted_at = now()
        if external_id is not None:
            action.external_id = external_id
        if result:
            action.result = {**action.result, **result}
        transition(db, action, state, reason)
        action.next_attempt_at = now() + timedelta(seconds=retry_after)
        if not submit:
            action.lease_until, action.lease_token = None, None
        if state in ('failed', 'blocked') and action.submitted_at is None:
            action.reserved_amount, action.reserved_on = 0, None
        if state == 'succeeded' and action.kind == 'reply':
            review = db.scalar(select(Review).where(Review.tenant_id == action.tenant_id, Review.id == action.payload['review_id']).with_for_update())
            if review and review.status in ('new', 'draft', 'escalated'):
                review.status, review.draft = 'answered', action.payload['text']
                review.version += 1
        if reason == 'source_rate_limited':
            from ..marketplace_work_models import MarketplaceAccount
            account = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.tenant_id == action.tenant_id,
                MarketplaceAccount.id == action.account_id).with_for_update())
            if account and (not account.next_request_at or instant(account.next_request_at) < action.next_attempt_at):
                account.next_request_at = action.next_attempt_at
        if state == 'succeeded' and action.kind in EXTERNAL:
            from ..marketplace_work_models import MarketplaceStream
            kind = {'price': 'prices', 'reply': 'reviews', 'ads': 'ads', 'content': 'catalog'}[action.kind]
            stream = db.scalar(select(MarketplaceStream).where(MarketplaceStream.tenant_id == action.tenant_id,
                MarketplaceStream.account_id == action.account_id, MarketplaceStream.kind == kind))
            if stream:
                stream.next_run_at = now()
        db.commit()
        return True


def execute(engine, job, executor_factory=MarketplaceExecutor):
    executor = None
    try:
        verifying = job['submitted']
        executor = MarketplaceExecutor(job['provider'], job['kind'], job['tenant'], read_only=True) if verifying and executor_factory is MarketplaceExecutor else executor_factory(job['provider'], job['kind'], job['tenant'])
        if job['submitted']:
            state = executor.read(job['payload'])
            matched = executor.matches(job['payload'], state)
            persist(engine, job, state='succeeded' if matched else 'uncertain',
                reason='external_result_verified' if matched else 'external_result_not_yet_verified',
                result={'external_writes': 1, 'verified': matched}, retry_after=300)
            return
        before, matched = executor.preflight(job['payload'])
        if matched:
            persist(engine, job, state='succeeded', reason='desired_state_already_present', result={'external_writes': 0, 'verified': True})
            return
        # Persist the possible-send boundary BEFORE the network operation.
        if not persist(engine, job, state='running', reason='submission_started', submit=True):
            return
        job['submitted'] = True
        external = executor.submit(job['payload'], before)
        persist(engine, job, state='verifying', reason='submission_accepted', external_id=external,
                result={'external_writes': 1}, retry_after=60)
    except ExecutionError as error:
        if verifying:
            state = 'uncertain'
        elif job['submitted']:
            # A definite 429 is still reconciled; automated resending is forbidden.
            state = 'uncertain' if error.uncertain or error.retry_after or error.code in ('source_timeout', 'source_unavailable') else 'failed'
        else:
            state = 'queued' if error.retry_after else 'blocked'
        persist(engine, job, state=state, reason=error.code, retry_after=error.retry_after or 300)
    except Exception:
        persist(engine, job, state='uncertain' if job['submitted'] else 'blocked', reason='executor_error', retry_after=300)
    finally:
        if executor:
            executor.close()


def tick(engine, at=None, executor_factory=MarketplaceExecutor):
    at = at or now()
    result = scan_tick(engine, at)
    with Session(engine) as db:
        ids = list(db.scalars(select(Action.id).where(Action.status.in_(('queued', 'running', 'verifying', 'uncertain')),
            Action.next_attempt_at <= at, or_(Action.lease_until.is_(None), Action.lease_until <= at))
            .order_by(Action.next_attempt_at, Action.id).limit(10)))
    result['attempted'] = len(ids)
    for identity in ids:
        try:
            job = claim(engine, identity, at)
            if job:
                execute(engine, job, executor_factory)
        except Exception:
            result['failed'] += 1
            with Session(engine) as db:
                lease(db)
                action = db.scalar(select(Action).where(Action.id == identity, Action.submitted_at.is_(None),
                    Action.status.in_(('queued', 'running'))).with_for_update())
                if action:
                    action.reserved_amount, action.reserved_on = 0, None
                    transition(db, action, 'blocked', 'internal_execution_failed')
                    db.commit()
    return result
