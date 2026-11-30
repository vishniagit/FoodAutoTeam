"""Durable ACL-partitioned snapshots; myday stays personal. Authorization precedes every read.

The key binds tenant, subject, roles, effective permissions, policy, payroll
grant and Moscow business date. A worker re-resolves the actor before publishing.
An old scope is never a fallback for a new one, including payroll revocation.
"""
from ..security import effective_roles
from copy import deepcopy
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, defer

from ..local_account_models import LocalAccount
from ..models import OIDCSession, now
from ..platform_snapshot_models import PlatformReadSnapshot as Snapshot
from ..security import enabled_actor, permissions
from .access_scope_guard import bind_effective_actor, context_for_actor
from .access_policy_runtime import resolve
from .audit import log
from .cash_ledger import can_payroll
from . import platform_core as core, platform_watermarks as marks
from .platform_read_session import ProjectionSession
from .durable_read_cache import cacheable

MAX_AGE = timedelta(minutes=30)
REFRESH_AFTER = timedelta(minutes=30)
MIN_REFRESH = timedelta(seconds=60)
LEASE = timedelta(minutes=5)
PERMISSIONS = {'insights': 'reports.read', 'pnl_month': 'finance.read', 'myday': 'tasks.read', 'product_economics': 'finance.read',
               'insight_analyses': 'reports.read', 'anomalies': 'reports.read',
               'expense_structure': 'finance.read', 'sales_focus': 'sales.read', 'sales_signals': 'sales.read', 'sales_prices': 'sales.read'}
BACKGROUND = frozenset({'sales_focus', 'sales_signals', 'sales_prices', 'insights', 'insight_analyses', 'anomalies'})
PREPARING_RESPONSE = {202: {
    'description': 'Снимок готовится. Повторите запрос через Retry-After секунд.',
    'headers': {'Retry-After': {'schema': {'type': 'integer'}}},
}}
MOSCOW = ZoneInfo('Europe/Moscow')


class SnapshotPreparing(HTTPException):
    def __init__(self):
        super().__init__(202, 'Готовим данные…', headers={'Retry-After': '2'})


async def preparing_response(_request, error):
    return Response(status_code=error.status_code, headers=error.headers)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str, separators=(',', ':')).encode()).hexdigest()


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def access_key(db, user, kind=None, *, at=None):
    context = context_for_actor(user)
    scope = [(d.mode, sorted(d.values), d.allow_unknown) for d in (context.brands, context.categories)]
    personal = kind in (None, 'myday')
    return digest([user['tenant_id'], user['id'] if personal else None,
                   sorted(user['roles']), sorted(permissions(user)), scope, context.blocked,
                   context.policy_hash if personal else None, can_payroll(db, user),
                   str((at or now()).astimezone(MOSCOW).date())])


def authorize(user, kind, params):
    if kind not in PERMISSIONS:
        raise HTTPException(422, 'Неизвестный вид снимка')
    core.authorize(user, PERMISSIONS[kind])
    if kind == 'myday':
        role = params['role']
        if role not in effective_roles(user) and not effective_roles(user) & {'head', 'admin'}:
            raise HTTPException(403, 'Рабочая роль не назначена')
    elif kind in ('insights', 'insight_analyses'):
        from .reports_v3 import authorize as reports_authorize
        reports_authorize(user)
        from .platform_core import period
        period(params['since']+':'+params['until'])
    elif kind == 'anomalies':
        if type(params.get('days')) is not int or not 1 <= params['days'] <= 28:
            raise HTTPException(422, 'Период аномалий: от 1 до 28 дней')
    elif kind == 'sales_prices':
        from ..report_schemas import ReportPeriod
        from datetime import date
        ReportPeriod(since=date.fromisoformat(params['since']), until=date.fromisoformat(params['until']))
    elif kind == 'sales_signals':
        from datetime import date
        from .sales_decision_metrics import window
        window(date.fromisoformat(params['since']), date.fromisoformat(params['until']))
    elif kind != 'sales_focus':
        from .pnl import month_dates
        month_dates(params['month'])


def watermark(db, tenant, kind=None):
    if kind == 'anomalies':
        from .anomalies import source_version
        return source_version(db, tenant)
    if kind == 'insight_analyses':
        return marks.version(db, tenant)
    if kind in ('sales_focus', 'sales_signals', 'sales_prices', 'insights'):
        return marks.version(db, tenant, domain='sales', prefixes=marks.SALES)
    if kind == 'myday':
        return marks.version(db, tenant)
    return marks.version(db, tenant, domain='finance', prefixes=marks.FINANCE)


def due(row, at, mark):
    if row is None or row.computed_at is None:
        return True
    age = at - aware(row.computed_at)
    if age < MIN_REFRESH:
        return False
    if row.watermark != mark:
        return True
    # Financial/monthly views depend on source versions and the Moscow date
    # in their key. Rebuilding unchanged months by TTL consumed idle CPU.
    # Only views with time-of-day freshness need periodic recalculation.
    interval = {'myday': timedelta(minutes=10), 'sales_signals': timedelta(minutes=5), 'insight_analyses': timedelta(minutes=30)}.get(row.kind)
    return interval is not None and age >= interval


def identity(db, user, kind, params, *, at=None):
    acl = access_key(db, user, kind, at=at)
    # My day now uses operational sales (the P1 basis), not accrual revenue.
    # Never serve a previously cached financial value under the sales label.
    if kind in ('myday', 'insights'):
        return (user['tenant_id'], kind, digest([acl, params, kind, 'mp2-settled-days'])), acl
    key = digest([acl, params, 'F4-v1'])
    return (user['tenant_id'], kind, key), acl


def enqueue(engine, user, kind, params, *, at=None):
    """A short independent transaction, never committing the caller's work."""
    at = at or now()
    with Session(engine) as db:
        authorize(user, kind, params)
        pk, acl = identity(db, user, kind, params, at=at)
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        insert = pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
        stmt = insert(Snapshot).values(tenant_id=pk[0], kind=kind, key=pk[2], subject=user['id'],
                                       access_key=acl, params=params, requested_at=at)
        stmt = stmt.on_conflict_do_update(index_elements=['tenant_id', 'kind', 'key'],
            set_={'requested_at': at, 'subject': user['id']}, where=Snapshot.requested_at.is_(None))
        db.execute(stmt)
        db.commit()
    return pk


def read(db, user, kind, params, compute=None, *, on_cold=None):
    authorize(user, kind, params)
    engine = db.get_bind()
    # Never retain the caller's connection while enqueue/refresh takes another.
    # A request projection already releases every SELECT independently.
    if cacheable(db) and not db.in_nested_transaction():
        db.rollback()
    at = now()
    in_background = kind in BACKGROUND
    with Session(engine) as lookup:
        pk, _ = identity(lookup, user, kind, params, at=at)
        row = lookup.get(Snapshot, pk)
        stale = due(row, at, watermark(lookup, user['tenant_id'], kind))
        queued = bool(row and row.requested_at)
        payload = row.payload if row is not None else None
        computed_at = aware(row.computed_at) if row is not None else None
        running = bool(row and row.lease_token and row.lease_until and aware(row.lease_until) > at)
        if in_background and payload is None:
            # Look up the same filters and current ACL under yesterday's key.
            # A different period, tenant or permission set cannot supply a fallback.
            previous, _ = identity(lookup, user, kind, params, at=at-timedelta(days=1))
            row = lookup.get(Snapshot, previous)
            if row is not None and row.payload is not None:
                payload, computed_at = row.payload, aware(row.computed_at)
    if stale and not queued:
        enqueue(engine, user, kind, params, at=at)
    if payload is not None:
        return {**deepcopy(payload), 'computed_at': computed_at, 'refreshing': running or (in_background and stale)}
    if in_background:
        raise SnapshotPreparing()
    if on_cold is not None:
        # A route-specific projection can answer from the same source without
        # building the full shared snapshot in the request.
        return {**on_cold(), 'computed_at': now(), 'refreshing': False}
    # Previously every cold read recalculated without persisting its result and
    # advertised refreshing forever when no worker served the key. Warm once
    # using the same lease/ACL/publication path as the worker.
    refresh(engine, pk)
    # A worker may be in REPEATABLE READ (myday -> cold pnl). Its outer
    # transaction cannot see a snapshot published by the independent writer.
    # Read publication in a short fresh transaction instead of expiring every
    # caller entity or calculating the heavy report a second time.
    with Session(engine) as published:
        row = published.get(Snapshot, pk)
        if row is not None and row.payload is not None:
            running = bool(row.lease_token and row.lease_until and aware(row.lease_until) > now())
            return {**deepcopy(row.payload), 'computed_at': aware(row.computed_at), 'refreshing': running}
    raise HTTPException(503, 'Данные готовятся; повторите запрос через несколько секунд',
                        headers={'Retry-After': '2'})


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
    if kind == 'anomalies':
        from .anomalies import calculate
        return calculate(db, user, days=params['days'])
    if kind == 'insight_analyses':
        from .insight_analyses import compute as analyses_compute
        return analyses_compute(db, user, **params)
    if kind == 'insights':
        from .insights_v3 import compute as insights_compute
        return insights_compute(db, user, **params)
    if kind == 'sales_focus':
        from .platform_sales_focus import overview
        return overview(db, user)
    if kind == 'sales_prices':
        from datetime import date
        from ..report_schemas import ReportPeriod
        from .platform_sales_ui import prices
        return prices(db, user, ReportPeriod(since=date.fromisoformat(params['since']), until=date.fromisoformat(params['until'])), params.get('provider', 'all'))
    if kind == 'sales_signals':
        from datetime import date
        from ..report_schemas import ReportPeriod
        from .platform_sales_reports import compute_signals
        return compute_signals(db, user, ReportPeriod(since=date.fromisoformat(params['since']), until=date.fromisoformat(params['until'])), params.get('provider', 'all'))
    if kind == 'pnl_month':
        from .platform_finance import monthly
        return monthly(db, user, params['month'])
    if kind == 'myday':
        from .platform_myday import myday
        return myday(db, user, params['role'], include_live=False)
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
    """Atomic cross-process claim; disconnected reads; publish after ACL/source checks."""
    if pk[1] not in PERMISSIONS:
        return False  # foreign row kinds (AI block contexts) are not ours to refresh or delete
    at = at or now()
    token = str(uuid4())
    with Session(engine) as db:
        # Conditional UPDATE works across workers, including SQLite test engines.
        row = db.execute(update(Snapshot).where(Snapshot.tenant_id == pk[0], Snapshot.kind == pk[1], Snapshot.key == pk[2],
            or_(Snapshot.lease_until.is_(None), Snapshot.lease_until <= at),
            or_(Snapshot.computed_at.is_(None), Snapshot.computed_at <= at-MIN_REFRESH))
            .values(lease_token=token, lease_until=at+LEASE).returning(Snapshot.subject, Snapshot.params)).first()
        if row is None:
            return False
        subject, params = row.subject, row.params
        db.commit()
    try:
        with ProjectionSession(engine) as db:
            user = current_actor(db, subject, pk[0])
            actual_pk, acl = identity(db, user, pk[1], params)
            if actual_pk != pk:
                raise HTTPException(403, 'Права снимка изменились')
            mark = watermark(db, pk[0], pk[1])
            payload = jsonable_encoder(compute(db, user, pk[1], params))
        with Session(engine) as db:
            # Revocation during a long calculation must also prevent publication.
            latest = current_actor(db, subject, pk[0])
            if identity(db, latest, pk[1], params)[0] != pk:
                raise HTTPException(403, 'Права снимка изменились')
            if watermark(db, pk[0], pk[1]) != mark:
                raise HTTPException(503, 'Источники обновляются; данные готовятся', headers={'Retry-After': '2'})
            row = db.get(Snapshot, pk, with_for_update=True, options=[defer(Snapshot.payload)])
            if row is None or row.lease_token != token:
                return False
            row.payload, row.watermark, row.computed_at = payload, mark, now()
            row.requested_at = row.lease_token = row.lease_until = None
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
                    # A nested cold snapshot may still be publishing. Its 503
                    # must be retryable immediately by the bounded GET backoff.
                    delay = 0 if isinstance(error, HTTPException) and error.status_code == 503 else 30
                    row.lease_token, row.lease_until = None, now() + timedelta(seconds=delay)
                    action = 'platform.snapshot_retry'
                log(db, {'tenant_id': pk[0], 'id': 'system:platform-snapshots'}, action, {'kind': pk[1], 'key': pk[2]})
                db.commit()
        raise


def tick(engine, *, at=None, months=None):
    """Only local reads; safe to run separately from marketplace worker stages."""
    at = at or now()
    today = at.astimezone(MOSCOW).date()
    day_start = datetime.combine(today, time.min, MOSCOW)
    previous_day_start = day_start-timedelta(days=1)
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
    seen, versions = set(), {}
    for tenant, subject in sorted(actors):
        try:
            with Session(engine) as db:
                user = current_actor(db, subject, tenant)
                desired = [('myday', {'role': role}) for role in user['roles']
                           if role in {'head', 'admin', 'marketplace_manager', 'designer'}]
                if 'sales.read' in permissions(user):
                    from ..marketplace_work_models import MarketplaceAccount
                    from .workspace_signals import weekly_end
                    # Match the HTTP rolling period when materialized data lags.
                    end = core.period('7d', db=db, user=user).until
                    providers = db.scalars(select(MarketplaceAccount.provider).where(
                        MarketplaceAccount.tenant_id == tenant).distinct()).all()
                    settled = weekly_end(db, tenant, today, providers)
                    windows = sorted({(end, 7), (end, 30), (settled, 7)})
                    desired += [('sales_focus', {})]
                    desired += [(kind, {'since': str(end-timedelta(days=days-1)), 'until': str(end), 'provider': 'all'})
                                for end, days in windows for kind in ('sales_signals', 'sales_prices')]
                if 'finance.read' in permissions(user):
                    desired += [(kind, {'month': month}) for kind in ('pnl_month', 'product_economics', 'expense_structure') for month in default_months]
                if 'reports.read' in permissions(user):
                    try:
                        authorize(user, 'anomalies', {'days': 28})
                        desired.append(('anomalies', {'days': 28}))
                    except HTTPException:
                        pass
                    # XF2: «Аналитика» keys carry the rolling 30-day window, so every new
                    # day starts cold and the first reader saw «Данные готовятся».
                    # Warm the default view (30 days, all marketplaces) ahead of time,
                    # with exactly the parameters the HTTP routes derive.
                    try:
                        from .insights_v3 import parameters as insight_parameters
                        view = insight_parameters(db, user)
                        authorize(user, 'insights', view)
                        desired += [('insights', view), ('insight_analyses', {
                            'since': view['since'], 'until': view['until'], 'provider': 'all', 'threshold': 90})]
                    except HTTPException:
                        pass
            for kind, params in desired:
                with Session(engine) as db:
                    pk, _ = identity(db, user, kind, params, at=at)
                    if pk in seen:
                        continue
                    seen.add(pk)
                    row = db.get(Snapshot, pk, options=[defer(Snapshot.payload)])
                    if (tenant, kind) not in versions:
                        versions[tenant, kind] = watermark(db, tenant, kind)
                    needs_refresh = due(row, at, versions[tenant, kind])
                if needs_refresh:
                    enqueue(engine, user, kind, params, at=at)
        except HTTPException:
            continue
    with Session(engine) as db:
        # The table also stores rows owned by other services (e.g. AI block contexts,
        # kind 'ai_block_context'). They are not snapshots: never refresh or discard them here.
        rows = list(db.scalars(select(Snapshot).where(Snapshot.kind.in_(tuple(PERMISSIONS))).options(defer(Snapshot.payload))))
        for tenant_kind in {(r.tenant_id, r.kind) for r in rows} - versions.keys():
            versions[tenant_kind] = watermark(db, *tenant_kind)
        pending = [(r.tenant_id, r.kind, r.key) for r in rows if
                   (r.lease_until is None or aware(r.lease_until) <= at) and
                   not (r.kind in BACKGROUND and r.computed_at is not None
                        and previous_day_start <= aware(r.computed_at) < day_start) and
                   (r.computed_at is None or at-aware(r.computed_at) >= MIN_REFRESH) and
                   (r.requested_at is not None or due(r, at, versions[r.tenant_id, r.kind]))]
    for pk in sorted(pending, key=lambda pk: (pk not in seen, pk[1] not in BACKGROUND)):
        try:
            refreshed += bool(refresh(engine, pk, at=at))
        except HTTPException as error:
            # 403: no access any more; 503: sources are being refreshed and the next tick retries. Neither is a failure.
            if error.status_code not in (403, 503):
                import logging
                logging.getLogger(__name__).warning('snapshot %s refused: HTTP %s %s', pk[1], error.status_code, str(error.detail)[:120])
            failed += error.status_code not in (403, 503)
        except Exception as error:
            # No exception payloads, credentials, or financial data in worker logs: kind, type and code location only.
            import logging, traceback
            frame = traceback.extract_tb(error.__traceback__)[-1]
            logging.getLogger(__name__).warning('snapshot %s failed: %s at %s:%s', pk[1], type(error).__name__,
                                                frame.filename.rsplit('/', 1)[-1], frame.lineno)
            failed += 1
    return {'refreshed': refreshed, 'failed': failed}
