"""Durable, actor-specific snapshots. Authorization always precedes a read.

The key binds tenant, subject, roles, effective permissions, policy, payroll
grant and Moscow business date. A worker re-resolves the actor before publishing.
An old scope is never a fallback for a new one, including payroll revocation.
"""
from copy import deepcopy
from datetime import timedelta, timezone
from hashlib import sha256
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.orm import Session, defer

from ..local_account_models import LocalAccount
from ..marketplace_work_models import MarketplaceJob, MarketplaceOffer
from ..models import Audit, OIDCSession, SKU, now
from ..platform_snapshot_models import PlatformReadSnapshot as Snapshot
from ..report_models import FactSKUDay
from ..security import enabled_actor, permissions
from .access_scope_guard import bind_effective_actor, context_for_actor
from .access_policy_runtime import resolve
from .audit import log
from .cash_ledger import can_payroll
from . import platform_core as core

MAX_AGE = timedelta(minutes=10)
REFRESH_AFTER = timedelta(minutes=9)
LEASE = timedelta(minutes=5)
PERMISSIONS = {'pnl_month': 'finance.read', 'myday': 'tasks.read', 'product_economics': 'finance.read',
               'expense_structure': 'finance.read'}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str, separators=(',', ':')).encode()).hexdigest()


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def access_key(db, user):
    return digest([user['tenant_id'], user['id'], sorted(user['roles']), sorted(permissions(user)),
                   context_for_actor(user).policy_hash, can_payroll(db, user),
                   str(now().astimezone(ZoneInfo('Europe/Moscow')).date())])


def authorize(user, kind, params):
    core.authorize(user, PERMISSIONS[kind])
    if kind == 'myday':
        role = params['role']
        if role not in user['roles'] and not set(user['roles']) & {'head', 'admin'}:
            raise HTTPException(403, 'Рабочая роль не назначена')
    else:
        from .pnl import month_dates
        month_dates(params['month'])


def watermark(db, tenant):
    # Snapshot bookkeeping must not invalidate itself or the next actor's work.
    queries = [select(literal('audit'), func.count(), func.max(Audit.created_at)).where(
        Audit.tenant_id == tenant, ~Audit.action.like('platform.snapshot%'),
        ~Audit.action.like('auth.%'), Audit.action != 'platform.prefs.updated')]
    for model in (MarketplaceJob, FactSKUDay, SKU, MarketplaceOffer):
        queries.append(select(literal(model.__tablename__), func.count(), func.max(model.updated_at))
                       .where(model.tenant_id == tenant))
    return digest([tuple(row) for row in db.execute(union_all(*queries))])


def identity(db, user, kind, params):
    acl = access_key(db, user)
    # My day now uses operational sales (the P1 basis), not accrual revenue.
    # Never serve a previously cached financial value under the sales label.
    key = digest([acl, params, 'operational-p34-v3-accrual-movers-f6b']) if kind == 'myday' else digest([acl, params])
    return (user['tenant_id'], kind, key), acl


def enqueue(engine, user, kind, params, *, at=None):
    """A short independent transaction, never committing the caller's work."""
    at = at or now()
    with Session(engine) as db:
        authorize(user, kind, params)
        pk, acl = identity(db, user, kind, params)
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        insert = pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
        stmt = insert(Snapshot).values(tenant_id=pk[0], kind=kind, key=pk[2], subject=user['id'],
                                       access_key=acl, params=params, requested_at=at)
        stmt = stmt.on_conflict_do_update(index_elements=['tenant_id', 'kind', 'key'],
            set_={'requested_at': at}, where=Snapshot.requested_at.is_(None))
        changed = db.execute(stmt).rowcount
        if changed:
            log(db, user, 'platform.snapshot_requested', {'kind': kind, 'key': pk[2]})
        db.commit()
    return pk


def read(db, user, kind, params, compute):
    authorize(user, kind, params)
    pk, _ = identity(db, user, kind, params)
    row = db.get(Snapshot, pk)
    at = now()
    stale = (row is None or row.payload is None or row.watermark != watermark(db, user['tenant_id'])
             or at - aware(row.computed_at) >= MAX_AGE)
    if stale:
        enqueue(db.get_bind(), user, kind, params, at=at)
    if row is not None and row.payload is not None:
        # A queued request (or failed worker) is not an active calculation.
        running = bool(row.lease_token and row.lease_until and aware(row.lease_until) > at)
        return {**deepcopy(row.payload), 'computed_at': aware(row.computed_at), 'refreshing': running}
    # Previously every cold read recalculated without persisting its result and
    # advertised refreshing forever when no worker served the key. Warm once
    # using the same lease/ACL/publication path as the worker.
    if refresh(db.get_bind(), pk):
        db.expire_all()
        row = db.get(Snapshot, pk)
        return {**deepcopy(row.payload), 'computed_at': aware(row.computed_at), 'refreshing': False}
    db.expire_all()
    row = db.get(Snapshot, pk)
    running = bool(row and row.lease_token and row.lease_until and aware(row.lease_until) > now())
    return {**compute(), 'computed_at': now(), 'refreshing': running}


def current_actor(db, subject, tenant):
    if subject.startswith('local:'):
        account = db.scalar(select(LocalAccount).where(LocalAccount.id == subject[6:], LocalAccount.tenant_id == tenant))
        if account is None:
            raise HTTPException(403, 'Учётная запись недоступна')
        roles = account.roles
    else:
        session = db.scalar(select(OIDCSession).where(OIDCSession.subject == subject, OIDCSession.tenant_id == tenant,
            OIDCSession.expires_at > now()).order_by(OIDCSession.expires_at.desc()).limit(1))
        if session is None:
            raise HTTPException(403, 'Сессия недоступна')
        roles = session.roles
    actor = enabled_actor(db, {'id': subject, 'tenant_id': tenant, 'roles': roles, 'demo': False})
    return bind_effective_actor(actor, resolve(db, actor))


def compute(db, user, kind, params):
    authorize(user, kind, params)
    if kind == 'pnl_month':
        from .platform_finance import monthly
        return monthly(db, user, params['month'])
    if kind == 'myday':
        from .platform_myday import myday
        return myday(db, user, params['role'])
    if kind == 'expense_structure':
        from . import expense_structure, pnl
        # Nested open dictionaries in this legacy response have meaningful wire
        # order. JSONB reorders object keys; retain the original JSON bytes in
        # the snapshot envelope so cold/warm response bodies remain identical.
        response = expense_structure.report(db, user, *pnl.month_dates(params['month']))
        return {'response_json': json.dumps(jsonable_encoder(response), ensure_ascii=False, separators=(',', ':'))}
    from .product_economics import sources
    return sources(db, user, params['month'])


def refresh(engine, pk, *, at=None):
    """Claim briefly; calculate on a consistent read; publish payload + audit atomically."""
    at = at or now()
    token = str(uuid4())
    with Session(engine) as db:
        row = db.scalar(select(Snapshot).options(defer(Snapshot.payload)).where(Snapshot.tenant_id == pk[0], Snapshot.kind == pk[1], Snapshot.key == pk[2],
            or_(Snapshot.lease_until.is_(None), Snapshot.lease_until <= at)).with_for_update(skip_locked=True))
        if row is None:
            return False
        subject, params = row.subject, row.params
        row.lease_token, row.lease_until = token, at + LEASE
        log(db, {'tenant_id': pk[0], 'id': 'system:platform-snapshots'},
            'platform.snapshot_claimed', {'kind': pk[1], 'key': pk[2]})
        db.commit()
    try:
        with Session(engine) as db:
            if engine.dialect.name == 'postgresql':
                db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            user = current_actor(db, subject, pk[0])
            actual_pk, acl = identity(db, user, pk[1], params)
            if actual_pk != pk:
                raise HTTPException(403, 'Права снимка изменились')
            mark = watermark(db, pk[0])
            payload = jsonable_encoder(compute(db, user, pk[1], params))
        with Session(engine) as db:
            # Revocation during a long calculation must also prevent publication.
            latest = current_actor(db, subject, pk[0])
            if identity(db, latest, pk[1], params)[0] != pk:
                raise HTTPException(403, 'Права снимка изменились')
            row = db.get(Snapshot, pk, with_for_update=True, options=[defer(Snapshot.payload)])
            if row is None or row.lease_token != token:
                return False
            row.payload, row.watermark, row.computed_at = payload, mark, now()
            row.requested_at = row.lease_token = row.lease_until = None
            log(db, latest, 'platform.snapshot_updated', {'kind': pk[1], 'key': pk[2]})
            db.commit()
        return True
    except Exception as error:
        with Session(engine) as db:
            row = db.get(Snapshot, pk, with_for_update=True, options=[defer(Snapshot.payload)])
            if row is not None and row.lease_token == token:
                if isinstance(error, HTTPException) and error.status_code == 403:
                    db.delete(row)
                    action = 'platform.snapshot_discarded'
                else:
                    # Keep the last valid payload. Retry with a bounded delay.
                    row.lease_token, row.lease_until = None, now() + timedelta(seconds=30)
                    action = 'platform.snapshot_retry'
                log(db, {'tenant_id': pk[0], 'id': 'system:platform-snapshots'}, action, {'kind': pk[1], 'key': pk[2]})
                db.commit()
        raise


def tick(engine, *, at=None, months=None):
    """Only local reads; safe to run separately from marketplace worker stages."""
    at = at or now()
    today = at.astimezone(ZoneInfo('Europe/Moscow')).date()
    previous = today.replace(day=1)-timedelta(days=1)
    third = previous.replace(day=1)-timedelta(days=1)
    default_months = sorted(set([str(today)[:7], str(previous)[:7], str(third)[:7], *(months or [])]))
    from .pnl import month_dates
    for month in default_months:
        month_dates(month)
    refreshed, failed = 0, 0
    with Session(engine) as db:
        subjects = set(db.execute(select(LocalAccount.tenant_id, LocalAccount.id).where(
            LocalAccount.active.is_(True), LocalAccount.password_hash.is_not(None))).all())
        actors = {(tenant, 'local:'+subject) for tenant, subject in subjects}
        actors.update(db.execute(select(OIDCSession.tenant_id, OIDCSession.subject).where(OIDCSession.expires_at > at)).all())
    for tenant, subject in sorted(actors):
        try:
            with Session(engine) as db:
                user = current_actor(db, subject, tenant)
                desired = [('myday', {'role': role}) for role in user['roles']
                           if role in {'head', 'admin', 'marketplace_manager', 'designer'}]
                if 'finance.read' in permissions(user):
                    desired += [(kind, {'month': month}) for kind in ('pnl_month', 'product_economics', 'expense_structure') for month in default_months]
            for kind, params in desired:
                with Session(engine) as db:
                    pk, _ = identity(db, user, kind, params)
                    row = db.get(Snapshot, pk, options=[defer(Snapshot.payload)])
                    due = (row is None or row.computed_at is None or
                           at-aware(row.computed_at) >= REFRESH_AFTER or row.watermark != watermark(db, tenant))
                if due:
                    enqueue(engine, user, kind, params, at=at)
        except HTTPException:
            continue
    with Session(engine) as db:
        rows = list(db.scalars(select(Snapshot).options(defer(Snapshot.payload))))
        marks = {tenant: watermark(db, tenant) for tenant in {r.tenant_id for r in rows}}
        pending = [(r.tenant_id, r.kind, r.key) for r in rows if
                   (r.lease_until is None or aware(r.lease_until) <= at) and
                   (r.requested_at is not None or r.computed_at is None or
                    at-aware(r.computed_at) >= REFRESH_AFTER or r.watermark != marks[r.tenant_id])]
    for pk in pending:
        try:
            refreshed += bool(refresh(engine, pk, at=at))
        except HTTPException as error:
            failed += error.status_code != 403
        except Exception:
            # No exception payloads, credentials, or financial data in worker logs.
            failed += 1
    return {'refreshed': refreshed, 'failed': failed}
