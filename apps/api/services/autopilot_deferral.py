"""Postpone a human decision and recheck its rule using only local evidence."""
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from fastapi import HTTPException

from ..autopilot_models import AutopilotPolicy
from ..connectors.mp_actions import contains
from ..models import Notification, now
from ..mp_action_models import MPAction
from . import ads_bid, mp_actions
from .lifecycle import permitted_actor
from .marketplace_data_policy import business_day
from .marketplace_work import instant

NOTICE = 'autopilot.decision_returned'
STALE = 'Правило больше не предлагает это решение на текущих данных'


def rule_lock(db, row):
    meta = row.payload.get('autopilot')
    if not meta or not meta.get('rule_id'):
        return None
    return db.scalar(select(AutopilotPolicy).where(AutopilotPolicy.tenant_id == row.tenant_id,
        AutopilotPolicy.id == meta['rule_id']).with_for_update().execution_options(populate_existing=True))


def lock_version(db, row, version, status):
    # A compare-and-swap serializes confirmation, postponement and early/automatic return.
    count = db.execute(update(MPAction).where(MPAction.id == row.id,
        MPAction.tenant_id == row.tenant_id, MPAction.version == version, MPAction.status == status,
        MPAction.response['bid_batch_leader'].as_string().is_(None)).values(version=MPAction.version),
        execution_options={'synchronize_session': False}).rowcount
    if not count:
        raise HTTPException(409, 'Решение уже изменилось. Обновите очередь.')
    db.refresh(row)


def access(db, user, identity):
    mp_actions.access(user, confirm=True)
    row = mp_actions.get(db, user, identity)
    if row.kind in (*ads_bid.ACTION_KINDS, 'ads_minus'):
        mp_actions.access(user, kind=row.kind)
    return row


def defer(db, user, identity, body):
    row = access(db, user, identity)
    if body.until <= business_day(now()):
        raise HTTPException(422, 'Выберите дату после сегодняшней по Москве')
    rule_lock(db, row)
    lock_version(db, row, body.version, 'draft')
    row.deferred_until, row.deferred_by, row.returned_at = body.until, user['id'], None
    mp_actions.transition(db, row, 'deferred', user['id'], deferred_until=body.until.isoformat(),
                          defer_reason=body.reason.strip() or None)
    db.commit()
    return mp_actions.output(row, db, user=user)


def still_proposed(db, row, policy):
    from .platform_autopilot import SAFE_MODE, trial

    meta = row.payload['autopilot']
    if (policy is None or policy.mode != SAFE_MODE or
            policy.configuration_version != meta.get('rule_version')):
        return False
    user = permitted_actor(db, policy)
    if not user:
        return False
    cursor = ''
    while True:
        try:
            page, drafts = trial(db, user, policy, cursor)
        except HTTPException as error:
            if error.status_code == 403:
                return False
            raise
        if any(draft.kind == row.kind and
               draft.payload['autopilot']['proposal_hash'] == meta.get('proposal_hash')
               for draft in drafts):
            return True
        next_cursor = page['next_cursor']
        if not next_cursor or next_cursor <= cursor:
            return False
        cursor = next_cursor


def manual_staleness(db, row):
    payload = row.payload
    snapshot = payload.get('before')
    if row.kind == 'price' and isinstance(snapshot, dict) and snapshot.get('price') is not None:
        from .marketplace_price_rules import current_price, linked_offers
        offers = linked_offers(db, row.tenant_id, row.provider, payload)
        if payload.get('account_id'):
            offers = [offer for offer in offers if offer.account_id == payload['account_id']]
        current = current_price(db, offers[0], row.provider) if len(offers) == 1 else None
        if current and instant(current[0].updated_at) > instant(row.created_at):
            _, price, discount, _ = current
            actual = {'price': price}
            before = {'price': snapshot['price']}
            if row.provider == 'wb' and 'discount' in snapshot:
                actual['discount'], before['discount'] = discount, snapshot['discount']
            if not contains({key: str(value) for key, value in actual.items()}, before):
                return 'Цена изменилась в локальном снимке кабинета'
    if row.kind in ads_bid.ACTION_KINDS or row.kind == 'ads_minus' and 'bid_evidence' in payload:
        return ads_bid.confirmation_issue(db, row.tenant_id, row.kind, payload)
    if 'factory' in payload:
        from .platform_factory import check_action
        reader = {'tenant_id': row.tenant_id, 'id': 'system:autopilot', 'roles': ['head']}
        try:
            errors = check_action(db, reader, row.provider, row.kind, row.subject, payload)
        except HTTPException as error:
            if error.status_code not in (404, 422):
                raise
            errors = [str(error.detail)]
        if errors:
            return errors[0]
    return None


def resume(db, row, policy, actor, at, *, early):
    details = dict(deferred_until=row.deferred_until.isoformat(), early_return=early)
    if (row.payload.get('autopilot') or {}).get('rule_id'):
        reason = None if still_proposed(db, row, policy) else STALE
    else:
        reason = manual_staleness(db, row)
    if reason:
        mp_actions.transition(db, row, 'obsolete', actor, error=reason, **details)
        return
    row.returned_at = at
    mp_actions.transition(db, row, 'draft', actor, **details)
    if not early and row.deferred_by:
        db.add(Notification(tenant_id=row.tenant_id, kind=NOTICE, object_ref=f'{row.id}:{row.version}',
            subject=row.deferred_by, role='personal', title='Решение вернулось после отложения', created_at=at))


def return_now(db, user, identity, version):
    row = access(db, user, identity)
    policy = rule_lock(db, row)
    lock_version(db, row, version, 'deferred')
    resume(db, row, policy, user['id'], now(), early=True)
    db.commit()
    return mp_actions.output(row, db, user=user)


def tick(engine, at=None):
    at = at or now()
    due = business_day(at)
    with Session(engine) as db:
        ids = list(db.scalars(select(MPAction.id).where(MPAction.status == 'deferred',
            MPAction.deferred_until <= due).order_by(MPAction.deferred_until, MPAction.id).limit(20)))
    counts = {'draft': 0, 'obsolete': 0}
    for identity in ids:
        with Session(engine) as db:
            row = db.get(MPAction, identity)
            if not row or row.status != 'deferred' or row.deferred_until > due:
                continue
            policy = rule_lock(db, row)
            try:
                lock_version(db, row, row.version, 'deferred')
            except HTTPException:
                continue  # Another worker or a person already handled this version.
            resume(db, row, policy, 'system:autopilot', at, early=False)
            db.commit()
            counts[row.status] += 1
    return {'returned': counts['draft'], 'obsolete': counts['obsolete']}
