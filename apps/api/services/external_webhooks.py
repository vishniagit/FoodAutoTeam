"""Transactional webhook outbox and bounded, signed delivery."""
import hashlib
import hmac
import json
import logging
import re
from collections import defaultdict
from datetime import timedelta
from secrets import token_urlsafe
from time import monotonic
from typing import Literal
from uuid import uuid4

import anyio
import httpx
from fastapi import HTTPException
from sqlalchemy import delete, event, inspect, or_, select, update
from sqlalchemy.orm import Session

from ..external_access_models import Webhook, WebhookAttempt, WebhookDelivery
from ..marketplace_work_models import MarketplaceJob
from ..models import Audit, Notification, now
from ..workspace_models import OutboxEvent
from .audit import log

LOGGER = logging.getLogger(__name__)
from .external_http import UnsafeEndpoint, post, validate
from .external_tokens import utc

Event = Literal['task.created', 'task.updated', 'task.closed', 'report.weekly_sent',
                'system.failed', 'system.recovered', 'marketplace.sync_failed', 'review.negative_received']
TASK_EDITS = {'task.fields_changed', 'task.status_changed', 'task.assigned', 'task.due_changed',
              'task.checklist_changed', 'task.stage_changed', 'task.deadline_retuned',
              'task.dependency_added', 'task.dependency_removed'}
TASK_CREATED = {'task.created', 'task.created_from_template'}
AUDIT_ACTIONS = TASK_EDITS | TASK_CREATED | {'telegram.weekly_report_sent', 'system.health_updated'}
BACKOFF = [60, 300, 1800, 7200, 21600]
MAX_FAILURES = 20
TICK_BUDGET = 30
REQUEST_TIMEOUT = 10
LEASE = timedelta(minutes=1)
ID = re.compile(r'[A-Za-z0-9._:-]{1,128}')


def identifiers(detail, keys):
    return {key: detail[key] for key in keys if isinstance(detail.get(key), str) and ID.fullmatch(detail[key])}


def events_for(row):
    if isinstance(row, Audit) and row.action in AUDIT_ACTIONS:
        detail = row.detail
        if row.action == 'system.health_updated':
            transitions = {}
            for change in detail.get('changes', []):
                if change.get('to') == 'ok' or change.get('notice') == 'recovered':
                    transitions[change.get('check')] = 'system.recovered'
                elif change.get('to') in {'warning', 'critical'} or (
                        change.get('notice') == 'alert' and change.get('check') not in transitions):
                    transitions[change.get('check')] = 'system.failed'
            return [(kind, {'check': check}) for check, kind in transitions.items()
                    if isinstance(check, str) and ID.fullmatch(check)]
        if row.action == 'telegram.weekly_report_sent':
            return [('report.weekly_sent', identifiers(detail, ('week',)))]
        kind = 'task.created' if row.action in TASK_CREATED else 'task.updated'
        if row.action == 'task.status_changed' and detail.get('to') in {'done', 'cancelled'}:
            kind = 'task.closed'
        payload = identifiers(detail, ('id',))
        if row.action == 'task.status_changed':
            payload |= identifiers(detail, ('from', 'to'))
        return [(kind, payload)] if 'id' in payload else []
    if isinstance(row, OutboxEvent) and row.event_type == 'review.negative_received':
        return [(row.event_type, identifiers(row.payload, ('review_id',)))]
    if isinstance(row, MarketplaceJob) and row.status == 'failed' and inspect(row).attrs.status.history.has_changes():
        return [('marketplace.sync_failed', identifiers({'stream_id': row.stream_id, 'job_id': row.id,
                                                          'kind': row.kind}, ('stream_id', 'job_id', 'kind')))]
    return []


def queue(db, hook, kind, payload, at):
    delivery = WebhookDelivery(id=str(uuid4()), tenant_id=hook.tenant_id, webhook_id=hook.id,
                               event=kind, payload=payload, next_at=at, created_at=at)
    db.add(delivery)
    return delivery


@event.listens_for(Session, 'before_flush')
def capture(db, _context, _instances):
    """Cover both log() and direct Audit producers, plus the two existing event sources."""
    pending = defaultdict(dict)
    for row in (*db.new, *db.dirty):
        if isinstance(row, Audit) and row not in db.new:
            continue
        if isinstance(row, OutboxEvent) and row not in db.new:
            continue
        for kind, payload in events_for(row):
            # One task may write several audit entries during a single edit.
            key = (kind, payload.get('id')) if payload.get('id') else (kind, str(uuid4()))
            pending[row.tenant_id][key] = pending[row.tenant_id].get(key, {}) | payload
    if not pending or not inspect(db.connection()).has_table(Webhook.__tablename__):
        return
    hooks = db.scalars(select(Webhook).where(Webhook.tenant_id.in_(pending), Webhook.enabled.is_(True)))
    at = now()
    for hook in hooks:
        for (kind, _), payload in pending[hook.tenant_id].items():
            if kind in hook.events:
                queue(db, hook, kind, payload, at)


def scoped(model, user):
    return select(model).where(model.tenant_id == user['tenant_id'])


def hook_for(db, user, identity):
    hook = db.scalar(scoped(Webhook, user).where(Webhook.id == identity).with_for_update())
    if hook is None:
        raise HTTPException(404, 'Вебхук не найден')
    return hook


def view(hook):
    return {k: getattr(hook, k) for k in ('id', 'name', 'url', 'enabled', 'events', 'failures')} | {
        'created_at': utc(hook.created_at),
    }


def delivery_view(row):
    result = {key: getattr(row, key) for key in ('id', 'webhook_id', 'event', 'status', 'attempts', 'code', 'error')}
    for key in ('created_at', 'last_at', 'next_at'):
        value = getattr(row, key)
        result[key] = utc(value) if value else None
    return result


def create(db, user, name, url, events, enabled):
    try:
        url = anyio.run(validate, url)
    except UnsafeEndpoint as error:
        raise HTTPException(422, str(error)) from None
    hook = Webhook(id=str(uuid4()), tenant_id=user['tenant_id'], name=name, url=url, events=events,
                   secret=token_urlsafe(32), enabled=enabled)
    db.add(hook)
    db.flush()
    log(db, user, 'webhook.created', {'id': hook.id, 'events': events, 'enabled': enabled})
    data = view(hook) | {'secret': hook.secret}
    db.commit()
    return data


def set_enabled(db, user, identity, enabled):
    hook = hook_for(db, user, identity)
    if hook.enabled != enabled:
        hook.enabled = enabled
        if enabled:
            hook.failures = 0
        log(db, user, 'webhook.status_changed', {'id': hook.id, 'enabled': enabled})
    data = view(hook)
    db.commit()
    return data


def test_event(db, user, identity):
    hook = hook_for(db, user, identity)
    if not hook.enabled:
        raise HTTPException(409, 'Сначала включите вебхук')
    row = queue(db, hook, 'webhook.test', {}, now())
    log(db, user, 'webhook.test_queued', {'id': hook.id, 'delivery_id': row.id})
    db.flush()
    data = delivery_view(row)
    db.commit()
    return data


def retry(db, user, identity, delivery_id):
    hook = hook_for(db, user, identity)
    row = db.scalar(scoped(WebhookDelivery, user).where(WebhookDelivery.webhook_id == hook.id,
                    WebhookDelivery.id == delivery_id).with_for_update())
    if row is None:
        raise HTTPException(404, 'Доставка не найдена')
    if not hook.enabled:
        raise HTTPException(409, 'Сначала включите вебхук')
    at = now()
    if row.lease_until and utc(row.lease_until) > at:
        raise HTTPException(409, 'Доставка уже отправляется')
    if row.status not in {'retry', 'failed'}:
        raise HTTPException(409, 'Повтор доступен после неудачной доставки')
    if row.status == 'failed':
        row.attempts = 0
    row.status, row.next_at, row.lease_until = 'pending', at, None
    log(db, user, 'webhook.retry_queued', {'id': hook.id, 'delivery_id': row.id})
    data = delivery_view(row)
    db.commit()
    return data


def send(url, secret, identity, event_type, payload, transport, timeout):
    body = json.dumps({'id': identity, 'event': event_type, 'data': payload},
                      ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {'Content-Type': 'application/json', 'X-SlimTeam-Event': event_type,
               'X-SlimTeam-Delivery': identity, 'X-SlimTeam-Signature': 'sha256=' + signature}
    try:
        code = anyio.run(post, url, headers, body, transport, timeout)
        return code, None if 200 <= code < 300 else 'http_status'
    except UnsafeEndpoint:
        return None, 'unsafe_address'
    except (TimeoutError, httpx.TimeoutException):
        return None, 'timeout'
    except (httpx.HTTPError, OSError):
        return None, 'network_error'
    except Exception:  # noqa: BLE001
        # An unexpected failure is still an attempt: otherwise the lease
        # expires and the delivery is retried every minute with no record.
        LOGGER.exception('webhook delivery %s failed unexpectedly', identity)
        return None, 'internal_error'


def record(db, hook, row, code, error, at):
    row.attempts += 1
    row.code, row.error, row.last_at = code, error, at
    row.lease_until = None
    if error is None:
        hook.failures = 0
        row.status = 'delivered'
    elif row.attempts <= len(BACKOFF):
        row.status = 'retry'
        row.next_at = at + timedelta(seconds=BACKOFF[row.attempts - 1])
    else:
        row.status = 'failed'
        if hook.enabled:
            hook.failures += 1
        if hook.enabled and hook.failures >= MAX_FAILURES:
            hook.enabled = False
            db.add(Notification(tenant_id=hook.tenant_id, kind='webhook.disabled',
                                object_ref=f'{hook.id}:{row.id}', role='head',
                                title='Вебхук отключён после 20 неудачных доставок'))
            log(db, {'tenant_id': hook.tenant_id, 'id': 'worker:webhooks'},
                'webhook.disabled', {'id': hook.id, 'delivery_id': row.id})
    db.add(WebhookAttempt(tenant_id=hook.tenant_id, webhook_id=hook.id, delivery_id=row.id,
                          status=row.status, code=code, error=error, created_at=at))


def ready(at):
    return (WebhookDelivery.status.in_(('pending', 'retry')), WebhookDelivery.next_at <= at,
            or_(WebhookDelivery.lease_until.is_(None), WebhookDelivery.lease_until <= at))


def lock_hook(db, hook_id):
    if db.bind.dialect.name == 'sqlite':
        db.execute(update(Webhook).where(Webhook.id == hook_id).values(enabled=Webhook.enabled, updated_at=Webhook.updated_at))
    return db.scalar(select(Webhook).where(Webhook.id == hook_id).with_for_update())


def claim(engine, hook_id, identity, at):
    with Session(engine) as db:
        hook = lock_hook(db, hook_id)
        if hook is None or not hook.enabled:
            return None
        row = db.scalar(select(WebhookDelivery).where(WebhookDelivery.id == identity,
            WebhookDelivery.tenant_id == hook.tenant_id, WebhookDelivery.webhook_id == hook.id, *ready(at))
            .with_for_update())
        if row is None:
            return None
        row.lease_until = at + LEASE
        claimed = (hook.url, hook.secret, row.id, row.event, row.payload, row.lease_until)
        db.commit()
        return claimed


def finish(engine, hook_id, identity, lease, result, at):
    with Session(engine) as db:
        hook = lock_hook(db, hook_id)
        if hook is None:
            return
        row = db.scalar(select(WebhookDelivery).where(WebhookDelivery.id == identity,
            WebhookDelivery.tenant_id == hook.tenant_id, WebhookDelivery.webhook_id == hook.id,
            WebhookDelivery.lease_until == lease).with_for_update())
        if row is not None:
            record(db, hook, row, *result, at)
            db.commit()


def tick(engine, instant=None, *, transport=None):
    deadline = monotonic() + TICK_BUDGET
    at = instant or now()
    with Session(engine) as db:
        cutoff = at - timedelta(days=30)
        db.execute(delete(WebhookAttempt).where(WebhookAttempt.created_at < cutoff))
        expired = select(WebhookDelivery.id).where(WebhookDelivery.created_at < cutoff)
        db.execute(delete(WebhookAttempt).where(WebhookAttempt.delivery_id.in_(expired)))
        db.execute(delete(WebhookDelivery).where(WebhookDelivery.created_at < cutoff))
        due = db.execute(select(WebhookDelivery.id, WebhookDelivery.webhook_id)
                         .join(Webhook, (Webhook.id == WebhookDelivery.webhook_id) &
                               (Webhook.tenant_id == WebhookDelivery.tenant_id))
                         .where(Webhook.enabled.is_(True), *ready(at))
                         .order_by(WebhookDelivery.next_at, WebhookDelivery.id).limit(10)).all()
        db.commit()
    count = 0
    for identity, hook_id in due:
        if monotonic() >= deadline:
            break
        claimed = claim(engine, hook_id, identity, instant or now())
        if claimed is None:
            continue
        *message, lease = claimed
        timeout = min(REQUEST_TIMEOUT, deadline - monotonic())
        if timeout <= 0:
            # The lease expires and the delivery is eligible again next cycle.
            break
        result = send(*message, transport, timeout)
        finish(engine, hook_id, identity, lease, result, instant or now())
        count += 1
    return {'processed': count}
