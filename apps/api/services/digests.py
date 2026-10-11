"""Bounded internal role digests; caller commits policy-locked atomic effects."""
from datetime import datetime, time, timedelta
import hashlib
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only

from ..digest_models import DigestDelivery, DigestSchedule
from ..models import Notification, SKU, Task, now
from ..security import PERMISSIONS, permissions
from .pagination import fingerprint, utc
from .task_visibility import task_predicates
from ..domains.notifications import visible_query
from ..workspace_models import FinanceLine
from .digest_sections import build_sections, redact_sections, blank as blank_section

KINDS = {'digest.daily', 'digest.weekly'}
MAX_FINANCE_ROWS = 10000
ACTIVE = {'open', 'in_progress', 'waiting'}


def role_actor(tenant, role):
    return {'id': 'internal-role-digest', 'tenant_id': tenant, 'roles': [role]}


def scope(tenant, role):
    return fingerprint('role-digest', tenant, 'internal-role-digest', [role], sorted(PERMISSIONS.get(role, set())), {})


def windows(policy, at):
    if not policy.enabled:
        return []
    local = utc(at).astimezone(ZoneInfo(policy.timezone))
    minute = local.hour*60+local.minute
    midnight = datetime.combine(local.date(), time(), tzinfo=local.tzinfo)
    result = []
    if policy.daily_enabled and (policy.daily_weekdays_mask & (1 << local.weekday())) and minute >= policy.daily_minute:
        result.append(('daily', local.date().isoformat(), utc(midnight-timedelta(days=1)), utc(midnight)))
    if policy.weekly_enabled and (local.weekday() > policy.weekly_weekday or (local.weekday() == policy.weekly_weekday and minute >= policy.weekly_minute)):
        monday = midnight-timedelta(days=local.weekday())
        year, week, _ = local.isocalendar()
        result.append(('weekly', f'{year}-W{week:02}', utc(monday-timedelta(days=7)), utc(monday)))
    return result


def metrics(db, tenant, role, start, end, at):
    actor = role_actor(tenant, role)
    allowed = PERMISSIONS.get(role, set())
    counts = {'active_tasks': None, 'overdue_tasks': None, 'updated_tasks': None,
              'unresolved_notifications': None, 'unread_notifications': None}
    if 'tasks.read' in allowed:
        active, overdue, changed = db.execute(select(
            func.count(Task.id).filter(Task.status.in_(ACTIVE)),
            func.count(Task.id).filter(Task.status.in_(ACTIVE), Task.due_at < at),
            func.count(Task.id).filter(Task.updated_at >= start, Task.updated_at < end))
            .where(*task_predicates(actor))).one()
        counts.update(active_tasks=active, overdue_tasks=overdue, updated_tasks=changed)
    if 'notifications.read' in allowed:
        unresolved, unread = db.execute(visible_query(actor).with_only_columns(
            func.count(Notification.id), func.count(Notification.id).filter(Notification.read_at.is_(None)))
            .where(Notification.kind.not_in(KINDS), Notification.resolved_at.is_(None))).one()
        counts.update(unresolved_notifications=unresolved, unread_notifications=unread)
    return counts


def financials(db, tenant, role, start, end, zone):
    result = {'source': 'finance_lines:build_pnl', 'basis': 'sku_period', 'updated_at': None, 'missing_reason': None,
              'profit_missing_reason': None, 'totals': {'revenue': None, 'profit': None}, 'top': [], 'bottom': []}
    if 'finance.read' not in PERMISSIONS.get(role, set()):
        result['missing_reason'] = 'financial_access_required'
        return result
    from ..domains.finance import ARTICLES
    from .data_marts import build_pnl
    first, last = start.astimezone(ZoneInfo(zone)).date(), end.astimezone(ZoneInfo(zone)).date()
    lines = db.scalars(select(FinanceLine).where(FinanceLine.tenant_id == tenant,
        FinanceLine.day >= first, FinanceLine.day < last).order_by(FinanceLine.id).limit(MAX_FINANCE_ROWS+1)).all()
    result['updated_at'] = max((utc(line.updated_at).isoformat() for line in lines), default=None)
    if not lines:
        result['missing_reason'] = 'no_source_records'
        return result
    if len(lines) > MAX_FINANCE_ROWS:
        result['missing_reason'] = 'row_limit_exceeded'
        return result
    sku_ids = {line.sku_id for line in lines if line.sku_id}
    skus = db.scalars(select(SKU).options(load_only(SKU.id, SKU.code, SKU.name, raiseload=True))
        .where(SKU.tenant_id == tenant, SKU.id.in_(sku_ids))).all() if sku_ids else []
    calculation = build_pnl(lines, {sku.id: sku for sku in skus}, ARTICLES)
    if calculation['unmatched'] or not calculation['rows']:
        result['missing_reason'] = 'unresolved_ledger'
        return result
    result['totals']['revenue'] = calculation['totals']['revenue']
    if calculation['complete']:
        from decimal import Decimal
        result['totals']['profit'] = calculation['totals']['profit']
        from .operations import money
        grouped = {}
        for row in calculation['rows']:
            item = grouped.setdefault(row['sku_id'], {'sku_id': row['sku_id'], 'code': row['code'],
                'name': row['name'], 'revenue': Decimal(0), 'profit': Decimal(0)})
            item['revenue'] += Decimal(row['revenue'])
            item['profit'] += Decimal(row['profit'])
        rows = sorted(grouped.values(), key=lambda row: (row['profit'], row['sku_id']))
        def minimal(row):
            return {**{k: row[k] for k in ('sku_id', 'code', 'name')},
                'revenue': str(money(row['revenue'])), 'profit': str(money(row['profit'])),
                'margin_pct': str(money(row['profit']/row['revenue']*100)) if row['revenue'] > 0 else None}
        result['top'] = [minimal(row) for row in reversed(rows[-5:])]
        result['bottom'] = [minimal(row) for row in rows[:5]]
    else:
        result['profit_missing_reason'] = 'cost_missing'
    return result


def scan_role(db, tenant, role, *, as_of=None, expected_version=None):
    """Lock policy first; emit both rows in savepoint, no commit or external calls."""
    at = utc(as_of or now())
    if db.get_bind().dialect.name == 'sqlite':
        # A no-op write opens a real SQLite outer transaction before SAVEPOINT
        # and serializes policy reads; preserve version and update timestamp.
        db.execute(update(DigestSchedule).where(DigestSchedule.tenant_id == tenant, DigestSchedule.role == role)
            .values(version=DigestSchedule.version, updated_at=DigestSchedule.updated_at))
    policy = db.scalar(select(DigestSchedule).where(DigestSchedule.tenant_id == tenant,
        DigestSchedule.role == role).with_for_update().execution_options(populate_existing=True))
    if expected_version is not None and (policy is None or policy.version != expected_version):
        raise HTTPException(409, 'Digest schedule changed; refresh the policy')
    if policy is None or 'notifications.read' not in PERMISSIONS.get(role, set()):
        return {'created': 0, 'duplicates': 0, 'disabled': True}
    created = duplicate = 0
    for frequency, key, start, end in windows(policy, at):
        if db.scalar(select(DigestDelivery.id).where(DigestDelivery.tenant_id == tenant,
            DigestDelivery.role == role, DigestDelivery.frequency == frequency, DigestDelivery.window_key == key)):
            duplicate += 1
            continue
        counts = metrics(db, tenant, role, start, end, at)
        links = [{'page': 'notifications', 'title': 'Уведомления роли'}]
        if 'tasks.read' in PERMISSIONS.get(role, set()):
            links.append({'page': 'tasks', 'title': 'Доступные задачи'})
        finances = financials(db, tenant, role, start, end, policy.timezone)
        if 'finance.read' in PERMISSIONS.get(role, set()):
            links.append({'page': 'finance', 'title': 'Финансовый отчёт'})
        sections = build_sections(db, tenant, role, start, end, at, policy.timezone)
        grants = PERMISSIONS.get(role, set())
        for permission, page, title in [('sales.read', 'change-reviews', 'Решения по цене'),
            ('sales.read', 'sales', 'Продажи и реклама'), ('catalog.read', 'catalog', 'Каталог и остатки'),
            ('reviews.read', 'reviews', 'Отзывы покупателей')]:
            if permission in grants:
                links.append({'page': page, 'title': title})
        digest_scope = scope(tenant, role)
        source_hash = hashlib.sha256(json.dumps({'scope': digest_scope, 'period_start': start.isoformat(),
            'period_end': end.isoformat(), 'counts': counts, 'financials': finances, 'sections': sections}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        delivery_id, notification_id = str(uuid4()), str(uuid4())
        title = ('Ежедневная' if frequency == 'daily' else 'Еженедельная')+' внутренняя сводка: непрочитанных уведомлений роли — '+str(counts['unread_notifications'])+'.'
        try:
            with db.begin_nested():
                db.add(DigestDelivery(id=delivery_id, tenant_id=tenant, role=role, policy_id=policy.id,
                    policy_version=policy.version, frequency=frequency, window_key=key, timezone=policy.timezone,
                    period_start=start, period_end=end, as_of=at, counts=counts, links=links,
                    scope_hash=digest_scope, source_hash=source_hash, notification_id=notification_id, financials=finances, sections=sections))
                db.add(Notification(id=notification_id, tenant_id=tenant, kind='digest.'+frequency,
                    role=role, object_ref=delivery_id, title=title, created_at=at))
                db.flush()
            created += 1
        except IntegrityError:
            # A true window race may be replayed; unrelated DB failures must roll back.
            if not db.scalar(select(DigestDelivery.id).where(DigestDelivery.tenant_id == tenant,
                DigestDelivery.role == role, DigestDelivery.frequency == frequency, DigestDelivery.window_key == key)):
                raise
            duplicate += 1
    return {'created': created, 'duplicates': duplicate, 'disabled': not policy.enabled}


def scan_digests(db, tenant_id=None, *, as_of=None, limit=100):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Digest batch must contain 1..100 policies')
    at = utc(as_of or now())
    due = []
    for zone in ('UTC', 'Europe/Moscow'):
        local = at.astimezone(ZoneInfo(zone))
        minute = local.hour*60+local.minute
        year, week, _ = local.isocalendar()
        for frequency, key, eligibility in (
            ('daily', local.date().isoformat(), and_(DigestSchedule.daily_enabled.is_(True),
                DigestSchedule.daily_minute <= minute, DigestSchedule.daily_weekdays_mask.op('&')(1 << local.weekday()) != 0)),
            ('weekly', f'{year}-W{week:02}', and_(DigestSchedule.weekly_enabled.is_(True), or_(
                DigestSchedule.weekly_weekday < local.weekday(), and_(DigestSchedule.weekly_weekday == local.weekday(), DigestSchedule.weekly_minute <= minute))))):
            delivered = exists(select(DigestDelivery.id).where(DigestDelivery.tenant_id == DigestSchedule.tenant_id,
                DigestDelivery.role == DigestSchedule.role, DigestDelivery.frequency == frequency, DigestDelivery.window_key == key))
            due.append(and_(DigestSchedule.timezone == zone, eligibility, ~delivered))
    allowed_roles = [role for role, grants in PERMISSIONS.items() if 'notifications.read' in grants]
    query = select(DigestSchedule.tenant_id, DigestSchedule.role).where(DigestSchedule.enabled.is_(True),
        DigestSchedule.role.in_(allowed_roles), or_(*due))
    if tenant_id is not None:
        query = query.where(DigestSchedule.tenant_id == tenant_id)
    selected = db.execute(query.order_by(DigestSchedule.tenant_id, DigestSchedule.role).limit(limit)).all()
    totals = {'policies': len(selected), 'created': 0, 'duplicates': 0}
    for tenant, role in selected:
        result = scan_role(db, tenant, role, as_of=at)
        totals['created'] += result['created']; totals['duplicates'] += result['duplicates']
    return {**totals, 'batch_limit': limit, 'external_messages': False}


def read_sections(snapshot, user, role, *, scope_matches=True):
    if not scope_matches:
        return {kind: blank_section(kind, 'permission_scope_changed') for kind in ('prices', 'advertising', 'stock', 'reviews')}
    if snapshot is None:
        return {kind: blank_section(kind, 'legacy_snapshot_no_sections') for kind in ('prices', 'advertising', 'stock', 'reviews')}
    return redact_sections(snapshot, user, role)


def delivery_data(row, user):
    counts = dict(row.counts)
    tasks_allowed = 'tasks.read' in permissions(user) and 'tasks.read' in PERMISSIONS.get(row.role, set())
    current_scope = scope(row.tenant_id, row.role)
    scope_matches = current_scope == row.scope_hash
    if not tasks_allowed or not scope_matches:
        for key in ('active_tasks', 'overdue_tasks', 'updated_tasks'):
            counts[key] = None
    if not scope_matches:
        counts = {key: None for key in counts}
    finance_allowed = 'finance.read' in permissions(user) and 'finance.read' in PERMISSIONS.get(row.role, set()) and current_scope == row.scope_hash
    finances = row.financials if finance_allowed else {'source': 'finance_lines:build_pnl', 'missing_reason': 'financial_access_required' if 'finance.read' not in permissions(user) else 'permission_scope_changed', 'updated_at': None, 'totals': {'revenue': None, 'profit': None}, 'top': [], 'bottom': []}
    sections = read_sections(row.sections, user, row.role, scope_matches=scope_matches)
    section_redacted = row.sections is not None and sections != row.sections
    link_permissions = {'tasks': 'tasks.read', 'finance': 'finance.read', 'change-reviews': 'sales.read',
        'sales': 'sales.read', 'catalog': 'catalog.read', 'reviews': 'reviews.read', 'notifications': 'notifications.read'}
    grants = permissions(user) & PERMISSIONS.get(row.role, set())
    return {'id': row.id, 'role': row.role, 'frequency': row.frequency, 'window_key': row.window_key,
        'policy_version': row.policy_version, 'timezone': row.timezone, 'as_of': utc(row.as_of).isoformat(),
        'period_start': utc(row.period_start).isoformat(), 'period_end': utc(row.period_end).isoformat(),
        'counts': counts, 'financials': finances, 'sections': sections,
        'links': [link for link in row.links if scope_matches and link_permissions.get(link['page']) in grants and (link['page'] != 'finance' or finance_allowed)],
        'source_hash': row.source_hash if tasks_allowed and scope_matches and not section_redacted and (finance_allowed or row.financials.get('missing_reason') == 'financial_access_required') else None,
        'limitations': {'role_shared': True, 'personal_delivery': False, 'external_messages': False,
            'tasks': 'active_and_overdue_current_snapshot', 'updated_tasks': 'last_updated_at_half_open_period_not_completions',
            'notifications': 'current_unresolved_snapshot_excluding_digests', 'period': 'previous_local_day_or_previous_iso_week', 'calendar': 'configured_weekdays_not_official_work_calendar', 'ranking': row.financials.get('basis', 'sku_day_channel_rows_not_sku_totals'),
            'permission_missing': None if tasks_allowed else 'tasks.read'}}
