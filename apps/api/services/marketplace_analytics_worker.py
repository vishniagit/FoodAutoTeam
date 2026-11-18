"""Daily calculations, a durable per-marketplace recalc request and sheet sync."""
from datetime import datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import now
from ..marketplace_analytics_models import MarketplaceAnalyticsControl as Control, MarketplaceAnalyticsSnapshot as Snapshot
from ..marketplace_work_models import MarketplaceAccount as Account
from .audit import log
from .facts_v3 import lock
from .finance_sources_download import SourceDownloadError
from .insights_v3 import MOSCOW
from .marketplace_analytics_data import inputs, load_offers, project_stock, provider_ready, stock_projection
from .marketplace_analytics_reconciliation import owner_loader, reconcile
from .marketplace_analytics import build_views, PARAMS, PARAMS_VERSION
from .pagination import utc

SHEET_IDS = {
    'wb': '1_H6gwfNhW6yDOivPqlU6i-L67rip_JFIcm4Eu7JPtEc',
    'ozon': '1Z1OWOILyC3qAXWP9uvD7hPWmIwhFV3XE4FV72OLJWEM',
}
RETENTION_DAYS = 400
CALCULATE_HOUR = 7
RECONCILE_HOUR = 10


def scope(model, tenant, provider):
    return model.tenant_id == tenant, model.provider == provider


def system(tenant):
    return {'id': 'system:marketplace-analytics', 'tenant_id': tenant}


def lock_provider(db, tenant, provider):
    lock(db, f'marketplace-analytics:{tenant}:{provider}')


def control(db, tenant, provider, *, create=False):
    if create:
        lock_provider(db, tenant, provider)
    row = db.scalar(select(Control).where(*scope(Control, tenant, provider)))
    if row is None and create:
        row = Control(tenant_id=tenant, provider=provider, sheet_id=SHEET_IDS[provider], enabled=False, version=1)
        db.add(row)
        db.flush()
        log(db, system(tenant), 'marketplace.analytics_control_initialized', {'provider': provider})
    return row


def latest(db, tenant, provider, view, day=None, since=None, until=None):
    stmt = select(Snapshot).where(*scope(Snapshot, tenant, provider), Snapshot.view == view)
    if day is not None:
        stmt = stmt.where(Snapshot.snapshot_date == day)
    if since is not None:
        stmt = stmt.where(Snapshot.snapshot_date >= since)
    if until is not None:
        stmt = stmt.where(Snapshot.snapshot_date <= until)
    return db.scalar(stmt.order_by(Snapshot.snapshot_date.desc()).limit(1))


def replace(db, tenant, provider, day, at, views):
    for view, (rows, summary) in views.items():
        row = latest(db, tenant, provider, view, day=day)
        if row is None:
            row = Snapshot(tenant_id=tenant, provider=provider, view=view, snapshot_date=day)
            db.add(row)
        row.rows, row.summary, row.computed_at, row.params_version = rows, summary, at, PARAMS_VERSION


def prune(db, tenant, provider, day):
    cutoff = day - timedelta(days=RETENTION_DAYS - 1)
    return db.execute(delete(Snapshot).where(*scope(Snapshot, tenant, provider), Snapshot.snapshot_date < cutoff)).rowcount


def calculate_views(db, tenant, provider, accounts, offers, day, *, replay_stock=False):
    p = PARAMS[provider]
    previous = latest(db, tenant, provider, 'dashboard', until=day-timedelta(days=1))
    projected = live_until = None
    if replay_stock:
        start = day - timedelta(days=p['trend_days'])
        end = day if p.get('stock_capture_before_hour') is not None else day + timedelta(days=1)
        projected = stock_projection(db, tenant, provider, list(accounts), offers, start, end, p)
        live_until = datetime.combine(day + timedelta(days=2), time.min, MOSCOW)
    rows, abc, stock_days = inputs(db, tenant, provider, accounts, offers, day, p,
                                   projected_stock=projected, live_until=live_until)
    views = build_views(provider, day, rows, abc, previous.summary if previous else None, p)
    for _, summary in views.values():
        summary['stock_history_days'] = stock_days
        summary['parameters'] = p
    return views, stock_days


def refresh(db, tenant, provider, control_row, accounts, at):
    local = at.astimezone(MOSCOW)
    p = PARAMS[provider]
    day = local.date() - timedelta(days=p['snapshot_lag_days'])
    ids = list(accounts)
    existing = latest(db, tenant, provider, 'dashboard', day)
    requested = control_row.requested_at is not None
    removed = prune(db, tenant, provider, day)
    # Re-read recent days when publishing so a late capture can replace the daily stock row.
    stock_due = control_row.last_stock_day != local.date()
    due = requested or local.hour >= CALCULATE_HOUR and (existing is None or existing.params_version != PARAMS_VERSION)
    sales_end = day - timedelta(days=not p['window_end_inclusive'])
    ready = due and provider_ready(db, tenant, ids, sales_end, p['revenue_field'])
    offers = load_offers(db, tenant, ids) if stock_due or ready else {}
    projected = 0
    if stock_due or ready:
        start = None if control_row.last_stock_day is None else control_row.last_stock_day - timedelta(days=1)
        published = existing or latest(db, tenant, provider, 'dashboard', until=day)
        rebuild_stock = bool(ready and p.get('stock_categories') and published and published.params_version != PARAMS_VERSION)
        if rebuild_stock:
            start = day - timedelta(days=p['trend_days'])
        projected = project_stock(db, tenant, provider, ids, offers, start, local.date(), replace_period=rebuild_stock)
        control_row.last_stock_day = local.date()
        if projected or stock_due:
            log(db, system(tenant), 'marketplace.analytics_stock_days',
                {'provider': provider, 'account_days': projected, 'through': str(local.date())})
    if ready:
        views, stock_days = calculate_views(db, tenant, provider, accounts, offers, day)
        checked = latest(db, tenant, provider, 'reconciliation', day) if existing else None
        evidence = checked.summary.get('owner_export') if checked else None
        if evidence:
            # Reuse today's downloaded workbook when a manual recalculation
            # replaces the native rows. Download remains once per Moscow day.
            result = reconcile(provider, views, evidence['rows'], evidence['blocks'])
            views['reconciliation'] = ([], {**result, 'owner_export': evidence})
        replace(db, tenant, provider, day, at, views)
        control_row.requested_at = None
        log(db, system(tenant), 'marketplace.analytics_computed',
            {'provider': provider, 'snapshot_date': str(day), 'views': list(views), 'stock_history_days': stock_days,
             'manual': requested, 'retention_deleted': removed})
        return day, 'rebuilt'
    if removed:
        log(db, system(tenant), 'marketplace.analytics_retention', {'provider': provider, 'deleted': removed})
    return day, 'waiting' if due else 'current'


def sync_sheet(engine, tenant, provider, day, at, loader):
    local = at.astimezone(MOSCOW)
    if local.hour < RECONCILE_HOUR:
        return False
    with Session(engine) as db:
        lock_provider(db, tenant, provider)
        row = control(db, tenant, provider)
        if not row or not row.enabled:
            return False
        previous = row.last_run_at
        if previous and utc(previous).astimezone(MOSCOW).date() == local.date():
            return False
        if latest(db, tenant, provider, 'dashboard', day) is None:
            return False
        version, sheet = row.version, row.sheet_id
        # Persist the daily claim before downloading. A slow Google response
        # must not block native recalculation or control changes.
        row.last_run_at, row.last_error = at, 'source_pending'
        log(db, system(tenant), 'marketplace.analytics_compare_started', {'provider': provider, 'snapshot_date': str(day)})
        db.commit()

    error = None
    try:
        source_day, rows, blocks = loader(sheet, provider)
        if source_day != day:
            error = 'snapshot_date_mismatch'
    except SourceDownloadError as exc:
        error = exc.code
    except (ValueError, LookupError, StopIteration, OSError):
        error = 'invalid_workbook'

    with Session(engine) as db:
        lock_provider(db, tenant, provider)
        row = control(db, tenant, provider)
        if not row or row.version != version or not row.last_run_at or utc(row.last_run_at) != utc(at):
            return False
        if error is None:
            snapshots = db.scalars(select(Snapshot).where(*scope(Snapshot, tenant, provider), Snapshot.snapshot_date == day,
                                                           Snapshot.view != 'reconciliation'))
            views = {r.view: (r.rows, r.summary) for r in snapshots}
            result = reconcile(provider, views, rows, blocks)
            result['owner_export'] = {'rows': rows, 'blocks': blocks}
            replace(db, tenant, provider, day, at, {'reconciliation': ([], result)})
        row.last_error = error
        log(db, system(tenant), 'marketplace.analytics_reconciled',
            {'provider': provider, 'snapshot_date': str(day), 'error': error})
        db.commit()
    return error is None


def tick(engine, *, at=None, loader=owner_loader):
    at = at or now()
    with Session(engine) as db:
        accounts = select(Account.tenant_id, Account.provider).where(Account.provider.in_(PARAMS))
        controls = select(Control.tenant_id, Control.provider).where(Control.provider.in_(PARAMS))
        pairs = list(db.execute(accounts.union(controls)))
    rebuilt = waiting = reconciled = 0
    for tenant, provider in pairs:
        with Session(engine) as db:
            row = control(db, tenant, provider, create=True)
            accounts = {account.id: account for account in db.scalars(select(Account).where(*scope(Account, tenant, provider)))}
            if not accounts:
                day = at.astimezone(MOSCOW).date() - timedelta(days=PARAMS[provider]['snapshot_lag_days'])
                removed = prune(db, tenant, provider, day)
                if removed:
                    log(db, system(tenant), 'marketplace.analytics_retention', {'provider': provider, 'deleted': removed})
                    db.commit()
                continue
            day, status = refresh(db, tenant, provider, row, accounts, at)
            db.commit()
        rebuilt += status == 'rebuilt'
        waiting += status == 'waiting'
        reconciled += sync_sheet(engine, tenant, provider, day, at, loader)
    return {'status': 'waiting_for_sales' if waiting else 'complete', 'rebuilt': rebuilt, 'waiting': waiting, 'reconciled': reconciled}
