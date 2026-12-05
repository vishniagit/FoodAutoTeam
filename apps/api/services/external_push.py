"""Empty RFC 8030 signals signed with RFC 8292 VAPID."""
import base64
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from secrets import compare_digest
from time import monotonic
from uuid import uuid4

import anyio
import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from sqlalchemy import and_, delete, false, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..external_access_models import PushDevice, PushPreference, PushReceipt
from ..local_account_models import LocalAccount
from ..models import Notification, NotificationRead, now
from ..workspace_models import Employee
from .audit import log
from .external_http import UnsafeEndpoint, https_url, post, validate
from .external_identity import current
from .external_tokens import utc

DEFAULT_START = 22 * 60
DEFAULT_END = 8 * 60
MAX_DEVICES = 10
TICK_BUDGET = 20
REQUEST_TIMEOUT = 5
BACKOFF = (60, 300, 1800, 21600)
MAX_FAILURE_AGE = timedelta(days=3)
PUSH_HOST_SUFFIXES = ('.push.services.mozilla.com', '.notify.windows.com', '.push.apple.com')


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def decode(value):
    raw = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
    if encode(raw) != value:
        raise ValueError('Non-canonical base64url')
    return raw


def public_key(key):
    return encode(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


@dataclass(frozen=True)
class Vapid:
    private: ec.EllipticCurvePrivateKey
    public: str
    subject: str


def vapid():
    subject = os.getenv('WEB_PUSH_SUBJECT', '')
    public = os.getenv('WEB_PUSH_VAPID_PUBLIC', '')
    try:
        private_bytes = decode(os.getenv('WEB_PUSH_VAPID_PRIVATE', ''))
        if len(private_bytes) != 32:
            return None
        private = ec.derive_private_key(int.from_bytes(private_bytes, 'big'), ec.SECP256R1())
        if (not compare_digest(public_key(private), public) or any(c.isspace() for c in subject)
                or not (subject.startswith('mailto:') and '@' in subject[7:]
                        or subject.startswith('https://') and https_url(subject).host)):
            return None
        return Vapid(private, public, subject)
    except (ValueError, TypeError):
        return None


def authorization(config, endpoint, at):
    url = https_url(endpoint)
    audience = str(url.copy_with(path='/', query=None)).rstrip('/')
    claims = {'aud': audience, 'exp': int((at + timedelta(hours=12)).timestamp()), 'sub': config.subject}
    signed = jwt.encode(claims, config.private, algorithm='ES256')
    return f'vapid t={signed}, k={config.public}'


def devices(db, user):
    return select(PushDevice).where(PushDevice.tenant_id == user['tenant_id'], PushDevice.subject == user['id'])


def device_view(row):
    return {'id': row.id, 'endpoint_hash': row.endpoint_hash, 'user_agent': row.user_agent,
            'created_at': utc(row.created_at),
            'last_delivered_at': utc(row.last_delivered_at) if row.last_delivered_at else None}


def quiet_pref(db, user):
    return db.scalar(select(PushPreference).where(PushPreference.tenant_id == user['tenant_id'],
                                                   PushPreference.subject == user['id']))


def status(db, user):
    from ..domains import notification_settings as prefs

    config = vapid()
    quiet = quiet_pref(db, user)
    settings = prefs.presentation(prefs.owned(db, user))
    return {'available': config is not None, 'public_key': config.public if config else None,
            'quiet_enabled': quiet is None or quiet.quiet_enabled,
            'quiet_start': settings['quiet_start'] if settings['quiet_start'] is not None else DEFAULT_START,
            'quiet_end': settings['quiet_end'] if settings['quiet_end'] is not None else DEFAULT_END,
            'devices': [device_view(row) for row in db.scalars(devices(db, user).order_by(PushDevice.created_at.desc()))]}


def set_quiet(db, user, enabled):
    row = quiet_pref(db, user)
    if row is None:
        row = PushPreference(tenant_id=user['tenant_id'], subject=user['id'], quiet_enabled=enabled)
        db.add(row)
    else:
        row.quiet_enabled = enabled
    log(db, user, 'push.quiet_hours_updated', {'enabled': enabled})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Настройки изменились. Обновите страницу.') from None
    return status(db, user)


def push_url(endpoint):
    url = https_url(endpoint)
    if url.port is not None or not (
        url.host == 'fcm.googleapis.com' or url.host.endswith(PUSH_HOST_SUFFIXES)
    ):
        raise UnsafeEndpoint('Укажите HTTPS-адрес службы push Google, Mozilla, Windows или Apple')
    return url


def serialize_subscriptions(db):
    if db.bind.dialect.name == 'postgresql':
        # Endpoint transfers and per-owner eviction share one short transaction lock.
        db.execute(select(func.pg_advisory_xact_lock(930071, 1)))
    elif db.bind.dialect.name == 'sqlite':
        db.execute(update(PushDevice).where(false()).values(updated_at=PushDevice.updated_at))


def subscribe(db, user, endpoint, p256dh, auth, agent):
    from .notification_inbox import access

    if vapid() is None:
        raise HTTPException(503, 'Push не настроен администратором')
    if user.get('demo'):
        raise HTTPException(403, 'Для подписки войдите в личную учётную запись')
    access(user)
    current(db, user['tenant_id'], user['id'], user['roles'])
    try:
        key = decode(p256dh)
        if len(key) != 65 or len(decode(auth)) != 16:
            raise ValueError
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
    except (ValueError, TypeError):
        raise HTTPException(422, 'Браузер передал недействительные ключи подписки') from None
    try:
        endpoint = anyio.run(validate, str(push_url(endpoint)))
    except UnsafeEndpoint as error:
        raise HTTPException(422, str(error)) from None
    digest = sha256(endpoint.encode()).hexdigest()
    serialize_subscriptions(db)
    row = db.scalar(select(PushDevice).where(PushDevice.endpoint_hash == digest).with_for_update())
    at = now()
    if row is not None and (row.tenant_id != user['tenant_id'] or row.subject != user['id']):
        remove(db, row)
        db.flush()
        row = None
    if row is None:
        row = PushDevice(id=str(uuid4()), tenant_id=user['tenant_id'], subject=user['id'], roles=user['roles'],
                         endpoint=endpoint, endpoint_hash=digest, p256dh=p256dh, auth=auth, user_agent=agent,
                         created_at=at)
        db.add(row)
    else:
        row.roles, row.user_agent = user['roles'], agent
        row.p256dh, row.auth = p256dh, auth
    excess = db.scalars(devices(db, user).where(PushDevice.id != row.id).order_by(
        func.coalesce(PushDevice.last_delivered_at, PushDevice.created_at).desc(),
        PushDevice.created_at.desc(), PushDevice.id.desc()
    ).offset(MAX_DEVICES - 1)).all()
    for old in excess:
        remove(db, old)
    log(db, user, 'push.device_subscribed', {'id': row.id})
    data = device_view(row)
    db.commit()
    return data


def unsubscribe(db, user, identity):
    row = db.scalar(devices(db, user).where(PushDevice.id == identity).with_for_update())
    if row is None:
        raise HTTPException(404, 'Устройство не найдено')
    remove(db, row)
    log(db, user, 'push.device_unsubscribed', {'id': identity})
    db.commit()


def remove(db, device):
    # SQLite does not always have foreign key enforcement enabled.
    db.execute(delete(PushReceipt).where(PushReceipt.device_id == device.id))
    db.delete(device)


def signals(device_id):
    return ~select(PushReceipt.device_id).where(
        PushReceipt.device_id == device_id,
        PushReceipt.notification_id == Notification.id,
        PushReceipt.event_count >= Notification.event_count,
    ).correlate(Notification, PushDevice).exists()


def mark_signalled(db, device_id, notices):
    existing = {row.notification_id: row for row in db.scalars(select(PushReceipt).where(
        PushReceipt.device_id == device_id, PushReceipt.notification_id.in_([identity for identity, _ in notices])
    ))}
    for identity, count in notices:
        if identity in existing:
            existing[identity].event_count = count
        else:
            db.add(PushReceipt(device_id=device_id, notification_id=identity, event_count=count))


def preference(db, user, at):
    from ..domains import notification_settings as prefs

    settings = prefs.presentation(prefs.owned(db, user))
    quiet = quiet_pref(db, user)
    if settings['quiet_start'] is None:
        settings = {**settings, 'quiet_start': DEFAULT_START, 'quiet_end': DEFAULT_END}
    return settings, (quiet is None or quiet.quiet_enabled) and prefs.quiet_at(settings, at)


def kind_filter(settings):
    from ..domains.notification_settings import KINDS, important

    if not settings['enabled']:
        return false()
    kinds = set(settings['kinds']) | {'task.assigned', 'task.mention'} | {kind for kind in KINDS if important(kind)}
    return or_(Notification.kind.in_(sorted(kinds)), Notification.kind.not_in(KINDS))


def send(config, endpoint, at, transport, timeout):
    try:
        push_url(endpoint)
        headers = {'Authorization': authorization(config, endpoint, at), 'TTL': '300'}
        return anyio.run(post, endpoint, headers, b'', transport, timeout)
    except (UnsafeEndpoint, TimeoutError, httpx.HTTPError, OSError):
        return None


def inbox_actor(db, tenant, subject, roles):
    from .access_policy_runtime import resolve
    from .access_scope_guard import bind_effective_actor
    from .notification_inbox import access

    try:
        user = current(db, tenant, subject, roles)
        user = bind_effective_actor(user, resolve(db, user))
        access(user)
    except HTTPException:
        return None
    return user


def fresh_notifications(user, settings, at, device_id, created_at):
    from .notification_inbox import query, unread_predicate

    return query(user).where(unread_predicate(user), kind_filter(settings), signals(device_id),
                             Notification.last_event_at > created_at, Notification.last_event_at <= at)


def record(db, device, code, at, notices):
    if code in {404, 410}:
        remove(db, device)
        log(db, {'tenant_id': device.tenant_id, 'id': 'worker:push'}, 'push.device_expired', {'id': device.id})
    elif code is not None and 200 <= code < 300:
        device.last_delivered_at = at
        device.failures, device.failure_since, device.next_attempt_at = 0, None, None
        mark_signalled(db, device.id, notices)
    else:
        since = utc(device.failure_since) if device.failure_since else at
        if at - since >= MAX_FAILURE_AGE:
            remove(db, device)
        else:
            device.failure_since = since
            device.failures += 1
            wait = BACKOFF[min(device.failures - 1, len(BACKOFF) - 1)]
            device.next_attempt_at = min(at + timedelta(seconds=wait), since + MAX_FAILURE_AGE)


def remove_inactive(db):
    employee_disabled = select(Employee.id).where(Employee.tenant_id == PushDevice.tenant_id,
        Employee.subject == PushDevice.subject, Employee.active.is_(False)).exists()
    local_active = select(LocalAccount.id).where(LocalAccount.tenant_id == PushDevice.tenant_id,
        'local:' + LocalAccount.id == PushDevice.subject, LocalAccount.active.is_(True),
        LocalAccount.password_hash.is_not(None), LocalAccount.password_hash != '').exists()
    for device in db.scalars(select(PushDevice).where(or_(employee_disabled,
            and_(PushDevice.subject.startswith('local:'), ~local_active)))):
        remove(db, device)
    db.commit()


def ready(at):
    return (or_(PushDevice.last_attempt_at.is_(None), PushDevice.last_attempt_at <= at - timedelta(minutes=1)),
            or_(PushDevice.next_attempt_at.is_(None), PushDevice.next_attempt_at <= at))


def candidates(db, at, deadline):
    # Preselect owners with possible work. Full inbox visibility and preferences
    # are checked before a device can occupy a slot in the delivery batch.
    seen = select(NotificationRead.id).where(NotificationRead.tenant_id == PushDevice.tenant_id,
        NotificationRead.subject == PushDevice.subject, NotificationRead.notification_id == Notification.id,
        NotificationRead.seen_event_count >= Notification.event_count).correlate(PushDevice, Notification).exists()
    fresh = select(Notification.id).where(Notification.tenant_id == PushDevice.tenant_id,
        or_(Notification.subject == PushDevice.subject, Notification.subject.is_(None)),
        Notification.resolved_at.is_(None), Notification.last_event_at > PushDevice.created_at,
        Notification.last_event_at <= at, signals(PushDevice.id), ~seen).correlate(PushDevice)
    rows = db.execute(select(PushDevice.id, PushDevice.tenant_id, PushDevice.subject, PushDevice.roles)
        .where(*ready(at), fresh.exists()).order_by(PushDevice.last_attempt_at.asc().nulls_first(), PushDevice.id))
    owners = defaultdict(list)
    for identity, tenant, subject, roles in rows:
        owners[tenant, subject, tuple(roles)].append(identity)
    eligible = {}
    for (tenant, subject, roles), identities in owners.items():
        if monotonic() >= deadline:
            break
        user = inbox_actor(db, tenant, subject, roles)
        if user is None:
            continue
        settings, quiet = preference(db, user, at)
        if quiet or not settings['enabled']:
            continue
        unread = fresh_notifications(user, settings, at, PushDevice.id, PushDevice.created_at)
        unread = unread.with_only_columns(Notification.id).correlate(PushDevice)
        for identity in db.scalars(select(PushDevice.id).where(PushDevice.id.in_(identities), unread.exists())
                                   .order_by(PushDevice.last_attempt_at.asc().nulls_first(), PushDevice.id)):
            eligible[identity] = user, settings
        if len(eligible) >= 25:
            break
    return list(eligible.items())[:25]


def claim(engine, identity, user, settings, at):
    with Session(engine) as db:
        if db.bind.dialect.name == 'sqlite':
            db.execute(update(PushDevice).where(PushDevice.id == identity).values(updated_at=PushDevice.updated_at))
        device = db.scalar(devices(db, user).where(PushDevice.id == identity, *ready(at))
                           .with_for_update(skip_locked=True))
        if device is None:
            return None
        fresh = fresh_notifications(user, settings, at, device.id, device.created_at)
        notices = db.execute(fresh.with_only_columns(Notification.id, Notification.event_count)).all()
        if not notices:
            return None
        endpoint = device.endpoint
        device.last_attempt_at = at
        db.commit()
        return endpoint, notices


def finish(engine, identity, started, code, at, notices):
    with Session(engine) as db:
        device = db.scalar(select(PushDevice).where(PushDevice.id == identity,
            PushDevice.last_attempt_at == started).with_for_update())
        if device is not None:
            # Keep a version per observed event so late commits and concurrent edits
            # can still be signalled after this delivery.
            record(db, device, code, at, notices)
            db.commit()


def tick(engine, instant=None, *, transport=None):
    deadline = monotonic() + TICK_BUDGET
    config = vapid()
    at = instant or now()
    with Session(engine) as db:
        remove_inactive(db)
        if config is None:
            return {'processed': 0, 'status': 'not_configured'}
        batch = candidates(db, at, deadline)
    processed = 0
    for identity, (user, settings) in batch:
        if monotonic() >= deadline:
            break
        started = instant or now()
        claimed = claim(engine, identity, user, settings, started)
        if claimed is None:
            continue
        timeout = min(REQUEST_TIMEOUT, deadline - monotonic())
        if timeout <= 0:
            break
        endpoint, notices = claimed
        code = send(config, endpoint, started, transport, timeout)
        finish(engine, identity, started, code, instant or now(), notices)
        processed += 1
    return {'processed': processed}
