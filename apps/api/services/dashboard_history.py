"""Manual local observations and descriptive differences, never causal trends."""
from ..security import effective_roles
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..dashboard_history_models import DashboardSnapshot
from ..security import permissions
from .audit import log
from .pagination import fingerprint, utc
from .role_dashboard import report


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def scope_hash(user):
    return fingerprint('dashboard-history', user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), {})


def query(user):
    return select(DashboardSnapshot).where(DashboardSnapshot.tenant_id == user['tenant_id'],
        DashboardSnapshot.actor == user['id'], DashboardSnapshot.scope_hash == scope_hash(user))


def current(db, user):
    source = report(db, user)
    cards = [{k: card.get(k) for k in ('code', 'title', 'value', 'unit', 'source', 'updated_at', 'missing_reason', 'basis')}
             for card in source['cards'][:6]]
    # Even if the report grows, snapshots retain only six aggregate cards, no actions.
    if 'finance.read' not in permissions(user):
        cards = [c for c in cards if c['unit'] != 'RUB' and c['code'] not in {'revenue', 'profit'}]
    payload = {'as_of': source['as_of'], 'period_start': source['period_start'], 'period_end': source['period_end'],
               'cards': cards, 'scope': source['scope'], 'storage': 'local_persisted_database', 'scope_hash': scope_hash(user)}
    payload['source_hash'] = digest({k: v for k, v in payload.items() if k != 'as_of'})
    return payload


def represent(row, user):
    # SQL scope selection is mandatory; this second guard also protects replays.
    if row.tenant_id != user['tenant_id'] or row.actor != user['id'] or row.scope_hash != scope_hash(user):
        raise HTTPException(409, 'Snapshot permission scope changed')
    data = dict(row.payload)
    data['cards'] = [dict(c) for c in row.payload['cards'][:6]
        if 'finance.read' in permissions(user) or (c['unit'] != 'RUB' and c['code'] not in {'revenue', 'profit'})]
    return {'id': row.id, **data}


def save(db, user, key, expected_source_hash=None):
    scope = scope_hash(user)
    request_hash = digest({'scope': scope, 'expected_source_hash': expected_source_hash})
    previous = db.scalar(select(DashboardSnapshot).where(DashboardSnapshot.tenant_id == user['tenant_id'],
        DashboardSnapshot.actor == user['id'], DashboardSnapshot.idempotency_key == key))
    if previous:
        if previous.scope_hash != scope or previous.request_hash != request_hash:
            raise HTTPException(409, 'Snapshot key already used for another request or permission scope')
        return {'snapshot': represent(previous, user), 'replayed': True}
    payload = current(db, user)
    if expected_source_hash is not None and payload['source_hash'] != expected_source_hash:
        raise HTTPException(409, 'Dashboard sources changed; refresh before saving')
    row = DashboardSnapshot(tenant_id=user['tenant_id'], actor=user['id'], roles=sorted(effective_roles(user)),
        permissions=sorted(permissions(user)), scope_hash=scope, as_of=utc(datetime.fromisoformat(payload['as_of'])),
        period_start=date.fromisoformat(payload['period_start']), period_end=date.fromisoformat(payload['period_end']),
        payload=payload, source_hash=payload['source_hash'], request_hash=request_hash, idempotency_key=key)
    db.add(row)
    try:
        db.flush()
        log(db, user, 'dashboard.snapshot_saved', {'snapshot_id': row.id, 'cards': len(payload['cards']), 'source_hash': row.source_hash})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Snapshot is already being saved; retry the same key') from None
    return {'snapshot': represent(row, user), 'replayed': False}


def list_snapshots(db, user, limit=25):
    return [represent(row, user) for row in db.scalars(query(user).order_by(DashboardSnapshot.as_of.desc(), DashboardSnapshot.id.desc()).limit(limit))]


def period_length(payload):
    try:
        return (date.fromisoformat(payload['period_end'])-date.fromisoformat(payload['period_start'])).days+1
    except (KeyError, ValueError, TypeError):
        return None


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        result = Decimal(value)
    except InvalidOperation:
        return None
    return result if result.is_finite() and len(result.as_tuple().digits) <= 30 and abs(result.adjusted()) <= 30 else None


def compare_cards(current_payload, previous_payload, reason=None):
    old_cards = {c['code']: c for c in previous_payload['cards']} if previous_payload else {}
    comparisons = []
    for card in current_payload['cards']:
        old = old_cards.get(card['code'])
        missing = reason
        if missing is None:
            if old is None:
                missing = 'metric_missing_in_history'
            elif any(old.get(k) != card.get(k) for k in ('unit', 'basis', 'source')):
                missing = 'metric_definition_changed'
            elif period_length(previous_payload) is None or period_length(current_payload) is None or min(period_length(previous_payload), period_length(current_payload)) <= 0:
                missing = 'invalid_period'
            elif period_length(previous_payload) != period_length(current_payload):
                missing = 'period_length_changed'
            elif card['unit'] == 'RUB' and all(previous_payload[k] == current_payload[k] for k in ('period_start', 'period_end')):
                missing = 'same_period'
            elif card.get('missing_reason') or old.get('missing_reason') or card.get('value') is None or old.get('value') is None:
                missing = 'incomplete_values'
        before = number(old.get('value')) if old else None
        after = number(card.get('value'))
        if missing is None and (before is None or after is None):
            missing = 'invalid_numeric_value'
        with localcontext() as context:
            context.prec = 80
            delta = after-before if missing is None else None
            percent = (delta/abs(before)*100).quantize(Decimal('0.01')) if delta is not None and before != 0 else None
        comparisons.append({'code': card['code'], 'unit': card['unit'], 'delta': str(delta) if delta is not None else None,
            'percent': str(percent) if percent is not None else None, 'missing_reason': missing,
            'percent_missing_reason': missing or ('zero_baseline' if before == 0 else None),
            'interpretation': 'snapshot_difference_not_completion_flow_or_causal_effect'})
    return comparisons


def compare(db, user):
    payload = current(db, user)
    at = utc(datetime.fromisoformat(payload['as_of']))
    previous = db.scalar(query(user).where(DashboardSnapshot.as_of >= at-timedelta(days=30),
        DashboardSnapshot.as_of <= at-timedelta(hours=24)).order_by(DashboardSnapshot.as_of.desc(), DashboardSnapshot.id.desc()).limit(1))
    reason = None
    if previous is None:
        latest = db.scalar(query(user).order_by(DashboardSnapshot.as_of.desc(), DashboardSnapshot.id.desc()).limit(1))
        if latest:
            age = at-utc(latest.as_of)
            reason = 'history_too_recent' if timedelta(0) <= age < timedelta(hours=24) else ('stale_history' if age > timedelta(days=30) else 'future_history')
        else:
            # Detect only this actor's scope change; no old values or other-role counts.
            changed = db.scalar(select(DashboardSnapshot.id).where(DashboardSnapshot.tenant_id == user['tenant_id'], DashboardSnapshot.actor == user['id']).limit(1))
            reason = 'permission_scope_changed' if changed else 'no_history'
    return {'current': payload, 'previous_id': previous.id if previous else None,
            'previous_as_of': utc(previous.as_of).isoformat() if previous else None,
            'comparisons': compare_cards(payload, previous.payload if previous else None, reason),
            'history_missing_reason': reason, 'window': {'minimum_hours': 24, 'maximum_days': 30, 'inclusive': True},
            'automatic_collection': False, 'external_realtime': False}
