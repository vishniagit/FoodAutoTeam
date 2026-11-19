"""Standalone opt-in role aggregates/monthly capture; no personal impersonation."""
from ..security import effective_roles
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from types import SimpleNamespace
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator
from sqlalchemy import select, func, String, LargeBinary, text
from sqlalchemy.exc import IntegrityError, DBAPIError
from sqlalchemy.orm import Session

from ..automatic_capture_models import CapturePolicy as Policy, CaptureConfiguration as Configuration, CaptureEvidence as Evidence
from ..calendar_models import BusinessCalendar
from ..models import Task, SKU, now
from ..monthly_adoption_models import MonthlySurveyEvidence
from ..effort_models import TaskEffort
from ..security import PERMISSIONS, ROLES, permissions
from ..workspace_models import ContentCard, Idea, DesignProject, PurchaseOrder, Supplier, FinanceLine
from . import adoption_report as pure
from .monthly_adoption_runtime import parse_survey
from .task_visibility import task_predicates
from .role_dashboard import card, aggregate
from .audit import log
from .pagination import utc

MAX_BYTES = 2 * 1024 * 1024
CONFIG_BYTES = 32768
ALGORITHM = 'automatic-local-capture-v1'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def bytes_sql(db, column):
    value = func.cast(column, String)
    return func.octet_length(value) if db.bind.dialect.name == 'postgresql' else func.length(func.cast(value, LargeBinary))


def bounded(value, limit=MAX_BYTES):
    # Default serializer storage can exceed canonical UTF8; guard both.
    if max(len(canonical(value).encode()), len(json.dumps(value).encode())) > limit:
        raise HTTPException(413, 'Captured source exceeds the declared byte limit')
    return value


PROFILE_EXCLUDED = ('committee.', 'supplier_research.')


def profile(role):
    if role not in ROLES:
        raise HTTPException(422, 'Unknown declared application role')
    # Committee and supplier-research rights gate actions, not captured dashboard data;
    # keeping them out leaves accepted profiles stable when those packages change.
    allowed = sorted(code for code in PERMISSIONS[role] if not code.startswith(PROFILE_EXCLUDED))
    return {'role': role, 'permissions': allowed, 'profile_hash': digest({'role': role, 'permissions': allowed})}


class Settings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: StrictInt = Field(ge=0)
    kind: Literal['monthly_adoption', 'role_dashboard']
    profile_role: str
    enabled: StrictBool = False
    accepted_permissions: list[str] = Field(max_length=100)
    accepted_profile_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    calendar_version: StrictInt = Field(ge=1)
    calendar_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    run_minute: StrictInt = Field(ge=0, le=1439)
    expected_roles: list[str] = Field(default_factory=list, max_length=10)
    role_scope_source: str | None = Field(default=None, min_length=3, max_length=500)
    source_note: str = Field(min_length=3, max_length=500)
    idempotency_key: UUID

    @model_validator(mode='after')
    def validate_scope(self):
        declared = profile(self.profile_role)
        if self.accepted_permissions != declared['permissions'] or self.accepted_profile_hash != declared['profile_hash']:
            raise ValueError('Explicit current role permissions/hash must be accepted')
        for value in (self.source_note, self.role_scope_source):
            if value is not None and (value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)):
                raise ValueError('Plain bounded manual source required')
        if len(set(self.expected_roles)) != len(self.expected_roles) or any(role not in ROLES for role in self.expected_roles):
            raise ValueError('Explicit unique known roles required')
        if self.kind == 'monthly_adoption':
            if self.profile_role != 'head' or not self.expected_roles or not self.role_scope_source:
                raise ValueError('Monthly manager scope requires head profile and explicit role scope/source')
        elif self.expected_roles or self.role_scope_source is not None:
            raise ValueError('Dashboard does not declare monthly survey scope')
        return self


def authorize_read(user, kind, role):
    allowed = permissions(user)
    if 'tasks.read' not in allowed:
        raise HTTPException(403, 'No aggregate read access')
    if kind == 'monthly_adoption' and (not effective_roles(user) & {'head', 'admin'} or 'finance.read' not in allowed):
        raise HTTPException(403, 'Manager finance access required')
    if kind == 'role_dashboard':
        if role not in effective_roles(user) and not effective_roles(user) & {'head', 'admin'}:
            raise HTTPException(403, 'Role profile is outside current access')
        if 'finance.read' in profile(role)['permissions'] and 'finance.read' not in allowed:
            raise HTTPException(403, 'Current finance access required before snapshot access')


def authorize_write(user, body):
    if not effective_roles(user) & {'head', 'admin'} or 'automation.write' not in permissions(user):
        raise HTTPException(403, 'Explicit manager automation access required')
    authorize_read(user, body.kind, body.profile_role)
    if not set(body.accepted_permissions) <= permissions(user):
        raise HTTPException(403, 'Cannot grant a role profile beyond current permissions')


@contextmanager
def transaction(engine):
    with engine.connect() as connection:
        if connection.dialect.name == 'postgresql':
            connection = connection.execution_options(isolation_level='REPEATABLE READ')
        with Session(connection) as db:
            try:
                if connection.dialect.name == 'sqlite':
                    db.execute(text('BEGIN IMMEDIATE'))
                yield db
                db.commit()
            except (IntegrityError, DBAPIError) as error:
                db.rollback()
                if isinstance(error, IntegrityError) or getattr(error.orig, 'sqlstate', None) in {'40001', '40P01'}:
                    raise HTTPException(409, 'Concurrent policy/period change; reread or retry identical request') from None
                raise
            except Exception:
                db.rollback()
                raise


def calendar(db, tenant, lock=False):
    query = select(BusinessCalendar.version, BusinessCalendar.timezone, BusinessCalendar.workweek,
                   BusinessCalendar.start_minute, BusinessCalendar.end_minute, BusinessCalendar.overrides)
    query = query.where(BusinessCalendar.tenant_id == tenant,
                        bytes_sql(db, BusinessCalendar.workweek) <= CONFIG_BYTES,
                        bytes_sql(db, BusinessCalendar.overrides) <= CONFIG_BYTES)
    if lock:
        query = query.with_for_update()
    row = db.execute(query).mappings().first()
    if row is None:
        raise HTTPException(409, 'Choose a saved bounded company calendar; no automatic default')
    from ..domains.business_calendar import CalendarSettings
    try:
        value = CalendarSettings(**dict(row)).model_dump(mode='json')
    except (ValueError, TypeError):
        raise HTTPException(409, 'Saved calendar is invalid') from None
    return {**value, 'calendar_hash': digest(value)}


def own_policy(db, user, identity, lock=False):
    # ACL checked on scalar metadata BEFORE configuration JSON.
    meta = db.execute(select(Policy.kind, Policy.profile_role, Policy.requires_finance).where(Policy.tenant_id == user['tenant_id'], Policy.id == identity)).first()
    if meta is None:
        raise HTTPException(404, 'Capture policy not found')
    authorize_read(user, meta.kind, meta.profile_role)
    if meta.requires_finance and 'finance.read' not in permissions(user):
        raise HTTPException(403, 'Captured profile requires current finance access')
    query = select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.id == identity,
                                bytes_sql(db, Policy.configuration) <= CONFIG_BYTES)
    if lock:
        query = query.with_for_update()
    row = db.scalar(query.execution_options(populate_existing=True))
    if row is None or digest(row.configuration) != row.configuration_hash:
        raise HTTPException(409, 'Policy configuration is missing or invalid')
    latest = db.scalar(select(Configuration).where(Configuration.tenant_id == user['tenant_id'], Configuration.policy_id == row.id,
        Configuration.version == row.version, bytes_sql(db, Configuration.snapshot) <= CONFIG_BYTES))
    if latest is None or latest.configuration_hash != row.configuration_hash or digest(latest.snapshot) != latest.configuration_hash or latest.snapshot != row.configuration:
        raise HTTPException(409, 'Current configuration is not bound to its immutable evidence')
    if (row.kind, row.profile_role, row.enabled) != (row.configuration.get('kind'), row.configuration.get('profile_role'), row.configuration.get('enabled')):
        raise HTTPException(409, 'Current policy columns disagree with captured configuration')
    if row.requires_finance != ('finance.read' in row.configuration.get('accepted_permissions', [])):
        raise HTTPException(409, 'Policy financial classification disagrees with captured profile')
    return row


def present_policy(row):
    return {'id': row.id, 'kind': row.kind, 'profile_role': row.profile_role, 'version': row.version,
            'enabled': row.enabled, 'configuration': row.configuration, 'configuration_hash': row.configuration_hash,
            'last_attempt_at': row.last_attempt_at, 'external_writes': 0, 'scope': 'declared_role_profile_not_personal'}


def save(engine, user, body, identity=None):
    authorize_write(user, body)
    request = body.model_dump(mode='json')
    request_hash = digest(request)
    with transaction(engine) as db:
        old = db.scalar(select(Configuration).where(Configuration.tenant_id == user['tenant_id'],
            Configuration.idempotency_key == str(body.idempotency_key), bytes_sql(db, Configuration.snapshot) <= CONFIG_BYTES))
        if old:
            if old.request_hash != request_hash or (identity is not None and old.policy_id != identity):
                raise HTTPException(409, 'Configuration key belongs to another original body')
            if digest(old.snapshot) != old.configuration_hash:
                raise HTTPException(409, 'Configuration evidence is invalid')
            return {'id': old.policy_id, 'version': old.version, 'configuration': old.snapshot, 'unchanged': True}
        if db.scalar(select(Configuration.id).where(Configuration.tenant_id == user['tenant_id'], Configuration.idempotency_key == str(body.idempotency_key))):
            raise HTTPException(409, 'Configuration evidence exceeds the limit')
        row = own_policy(db, user, identity, True) if identity else None
        if row and (row.version != body.version or (row.kind, row.profile_role) != (body.kind, body.profile_role)):
            raise HTTPException(409, 'Policy version/scope changed')
        if not row and body.version != 0:
            raise HTTPException(409, 'New policy requires version zero')
        config = calendar(db, user['tenant_id'], True)
        if (body.calendar_version, body.calendar_hash) != (config['version'], config['calendar_hash']):
            raise HTTPException(409, 'Calendar changed; explicitly reconfirm')
        value = bounded({k: v for k, v in request.items() if k not in {'version', 'idempotency_key'}}, CONFIG_BYTES)
        instant = now()
        if row is None:
            row = Policy(id=str(uuid4()), tenant_id=user['tenant_id'], kind=body.kind, profile_role=body.profile_role,
                         version=1, created_at=instant, updated_at=instant, enabled=body.enabled,
                         requires_finance='finance.read' in body.accepted_permissions,
                         configuration=value, configuration_hash=digest(value))
            db.add(row)
        else:
            row.version += 1
            row.enabled = body.enabled
            row.requires_finance = 'finance.read' in body.accepted_permissions
            row.configuration = value
            row.configuration_hash = digest(value)
            row.updated_at = instant
        db.add(Configuration(id=str(uuid4()), tenant_id=user['tenant_id'], policy_id=row.id, version=row.version,
                             actor=user['id'], idempotency_key=str(body.idempotency_key), request_hash=request_hash,
                             configuration_hash=row.configuration_hash, snapshot=value, created_at=instant))
        db.flush()
        log(db, user, 'automatic_capture.configured', {'policy_id': row.id, 'version': row.version, 'enabled': row.enabled})
        return {**present_policy(row), 'unchanged': False}


def monthly_source(db, user, month, zone, config, instant):
    """Bounded scalar projections; neither notes nor names are frozen."""
    end = date(month.year + int(month.month == 12), 1 if month.month == 12 else month.month + 1, 1)
    survey_where = (MonthlySurveyEvidence.tenant_id == user['tenant_id'], MonthlySurveyEvidence.business_month == month)
    count = db.scalar(select(func.count()).select_from(MonthlySurveyEvidence).where(*survey_where))
    survey_bytes = db.scalar(select(func.coalesce(func.sum(bytes_sql(db, MonthlySurveyEvidence.evidence)), 0))
        .where(*survey_where))
    effort_where = (TaskEffort.tenant_id == user['tenant_id'], TaskEffort.status == 'active', TaskEffort.worked_on >= month, TaskEffort.worked_on < end)
    effort_bytes = db.scalar(select(func.coalesce(func.sum(bytes_sql(db, TaskEffort.baseline_snapshot)), 0)).where(*effort_where))
    if survey_bytes + effort_bytes > MAX_BYTES:
        frozen = pure.freeze(month, zone, instant, expected_roles=tuple(config['expected_roles']), role_scope_source=config['role_scope_source'], source_complete=False)
        return {'frozen': frozen, 'source_versions': {'blockers': ['source_byte_limit_exceeded']},
                'basis': 'registered_effort_current_task_status_manual_surveys_no_static_norm_counts'}
    surveys = db.execute(select(MonthlySurveyEvidence.id, MonthlySurveyEvidence.evidence_hash, MonthlySurveyEvidence.evidence)
        .where(*survey_where, bytes_sql(db, MonthlySurveyEvidence.evidence) <= 16384,
               func.length(MonthlySurveyEvidence.id) <= 128, func.length(MonthlySurveyEvidence.evidence_hash) == 64)
        .order_by(MonthlySurveyEvidence.id).limit(1001)).all()
    rows = db.execute(select(TaskEffort.id, TaskEffort.task_id, TaskEffort.role, TaskEffort.type_code, TaskEffort.worked_on,
        TaskEffort.minutes, TaskEffort.final_for_task, TaskEffort.version, TaskEffort.baseline_snapshot,
        Task.status.label('task_status'), Task.version.label('task_version'))
        .outerjoin(Task, (Task.id == TaskEffort.task_id) & (Task.tenant_id == user['tenant_id']))
        .where(TaskEffort.tenant_id == user['tenant_id'], TaskEffort.status == 'active', TaskEffort.worked_on >= month,
               TaskEffort.worked_on < end, func.length(TaskEffort.id) <= 128, func.length(TaskEffort.task_id) <= 128,
               func.length(TaskEffort.role) <= 50, func.length(TaskEffort.type_code) <= 80,
               (TaskEffort.baseline_snapshot.is_(None)) | (bytes_sql(db, TaskEffort.baseline_snapshot) <= 16384))
        .order_by(TaskEffort.id).limit(1001)).all()
    total_effort = db.scalar(select(func.count()).select_from(TaskEffort).where(TaskEffort.tenant_id == user['tenant_id'],
        TaskEffort.status == 'active', TaskEffort.worked_on >= month, TaskEffort.worked_on < end))
    complete = count == len(surveys) and total_effort == len(rows) and count + total_effort <= 1000
    versions = {'surveys': [[r.id, r.evidence_hash] for r in surveys] if complete else [],
                'effort': [[r.id, r.version, r.task_status, r.task_version] for r in rows] if complete else [],
                'blockers': [] if complete else ['source_count_or_record_size_limit'], 'normative_counts': 'not_declared_automatically'}
    points = []
    parsed = []
    try:
        if complete:
            inputs_size = sum(len(canonical(r.evidence).encode()) for r in surveys) + sum(len(canonical(r.baseline_snapshot).encode()) for r in rows)
            if inputs_size > MAX_BYTES:
                raise ValueError('Source byte limit')
            original = [parse_survey(row.evidence) for row in surveys]
            if any(pure.evidence_hash(value) != row.evidence_hash for value, row in zip(original, surveys)):
                raise ValueError('Registered survey fingerprint mismatch')
            # Verify original correction chains before removing free text; changing notes
            # changes fingerprints, so rebuild sanitized internal links explicitly.
            pure.freeze(month, zone, instant, surveys=original, expected_roles=tuple(config['expected_roles']),
                        role_scope_source=config['role_scope_source'])
            previous = {}
            for value in sorted(original, key=lambda item: (item.actor_ref, item.role, item.revision)):
                key = (value.actor_ref, value.role)
                clean = replace(value, actor_ref=digest({'tenant': user['tenant_id'], 'actor': value.actor_ref}),
                    note='', correction_reason='registered_correction' if value.revision > 1 else '',
                    source_ref='registered_manual_survey', previous_hash=previous.get(key))
                parsed.append(clean)
                previous[key] = pure.evidence_hash(clean)
            groups = defaultdict(list)
            for row in rows:
                groups[row.task_id].append(row)
            ids = set(groups)
            all_ops = db.execute(select(TaskEffort.id, TaskEffort.task_id).where(TaskEffort.tenant_id == user['tenant_id'],
                TaskEffort.status == 'active', TaskEffort.task_id.in_(ids), func.length(TaskEffort.id) <= 128).limit(1001)).all() if ids else []
            all_operation_count = db.scalar(select(func.count()).select_from(TaskEffort).where(TaskEffort.tenant_id == user['tenant_id'],
                TaskEffort.status == 'active', TaskEffort.task_id.in_(ids))) if ids else 0
            if len(all_ops) > 1000 or all_operation_count != len(all_ops):
                raise ValueError('Operation count limit')
            for task_id, group in groups.items():
                first = group[0]
                if any((r.role, r.type_code) != (first.role, first.type_code) for r in group):
                    raise ValueError('Inconsistent effort group')
                baseline = first.baseline_snapshot
                amount = Decimal(baseline['minutes_per_task']) if baseline else None
                period = date.fromisoformat(baseline['period_end']) if baseline else None
                basis = baseline['basis'] if baseline else None
                points.append(pure.MeasuredTaskPoint(task_id, first.role, first.type_code, month,
                    min(r.worked_on for r in group), max(r.worked_on for r in group), sum((r.minutes for r in group), Decimal(0)),
                    {r.id for r in group} == {r.id for r in all_ops if r.task_id == task_id},
                    first.task_status == 'done' and any(r.final_for_task for r in group),
                    all(r.baseline_snapshot == baseline for r in group), amount, period, basis, 'registered_effort_record', max(r.version for r in group)))
        frozen = pure.freeze(month, zone, instant, surveys=parsed, measurements=points,
                             expected_roles=tuple(config['expected_roles']), role_scope_source=config['role_scope_source'], source_complete=complete)
    except (ValueError, KeyError, TypeError, ArithmeticError):
        versions['blockers'] = ['invalid_or_oversized_registered_source']
        frozen = pure.freeze(month, zone, instant, expected_roles=tuple(config['expected_roles']),
                             role_scope_source=config['role_scope_source'], source_complete=False)
    return bounded({'frozen': frozen, 'source_versions': versions,
                    'basis': 'registered_effort_current_task_status_manual_surveys_no_static_norm_counts'})


def dashboard_source(db, user, instant):
    """Same existing card formulas; SQL aggregates without task actions/titles."""
    start = instant - timedelta(days=6)
    active = ('open', 'in_progress', 'waiting')
    total, active_count, overdue, waiting, done, fresh = db.execute(select(func.count(Task.id),
        func.count(Task.id).filter(Task.status.in_(active)), func.count(Task.id).filter(Task.status.in_(active), Task.due_at < instant),
        func.count(Task.id).filter(Task.status == 'waiting'), func.count(Task.id).filter(Task.status == 'done'), func.max(Task.updated_at))
        .where(*task_predicates(user))).one()
    result = [card(code, title, value if total else None, 'tasks.visible', fresh,
                   reason=None if total else 'no_visible_tasks', basis=basis)
        for code, title, value, basis in (
            ('active_tasks', 'Активные задачи', active_count, 'current_persisted_state'),
            ('overdue_tasks', 'Просроченные задачи', overdue, 'due_at_strictly_before_as_of'),
            ('waiting_tasks', 'Задачи в ожидании', waiting, 'current_persisted_state'),
            ('done_tasks', 'Завершено сейчас', done, 'current_status_snapshot_not_completion_history'))]
    allowed = permissions(user)
    if 'finance.read' in allowed:
        from ..domains.finance import ARTICLES
        from .data_marts import build_pnl
        columns = (FinanceLine.id, FinanceLine.sku_id, FinanceLine.day, FinanceLine.channel, FinanceLine.account,
                   FinanceLine.article, FinanceLine.amount, FinanceLine.quantity, FinanceLine.updated_at)
        lines = db.execute(select(*columns).where(FinanceLine.tenant_id == user['tenant_id'], FinanceLine.day >= start.date(),
            FinanceLine.day <= instant.date(), func.length(FinanceLine.article) <= 100, func.length(FinanceLine.account) <= 200,
            func.length(FinanceLine.id) <= 128, func.length(FinanceLine.channel) <= 20,
            (FinanceLine.sku_id.is_(None)) | (func.length(FinanceLine.sku_id) <= 128))
            .order_by(FinanceLine.id).limit(10001)).all()
        total_lines = db.scalar(select(func.count()).select_from(FinanceLine).where(FinanceLine.tenant_id == user['tenant_id'],
            FinanceLine.day >= start.date(), FinanceLine.day <= instant.date()))
        complete = total_lines == len(lines) and len(lines) <= 10000
        ids = {r.sku_id for r in lines if r.sku_id} if complete else set()
        # Labels are irrelevant to the two totals. Preserve parent membership
        # without transferring potentially private/unbounded product names.
        skus = {identity: SimpleNamespace(id=identity, code='', name='') for identity in
            db.scalars(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids)))} if ids else {}
        calculation = build_pnl(lines, skus, ARTICLES) if complete else None
        fresh = max((utc(r.updated_at) for r in lines), default=None)
        reason = 'source_limit_exceeded' if not complete else ('no_source_records' if not lines else
            ('unresolved_ledger' if calculation['unmatched'] or not calculation['rows'] else None))
        for field, title in (('revenue', 'Чистая выручка за период'), ('profit', 'Расчётная прибыль за период')):
            missing = reason or ('cost_missing' if field == 'profit' and not calculation['complete'] else None)
            result.append(card(field, title, None if missing else calculation['totals'][field], 'finance_lines:build_pnl', fresh,
                               reason=missing, unit='RUB', basis='inclusive_utc_registered_dates_7d'))
    else:
        for permission, model, predicate, code, title in (
            ('content.read', ContentCard, ContentCard.status != 'approved', 'content_pending', 'Карточки без утверждения'),
            ('ideas.read', Idea, Idea.status == 'draft', 'idea_drafts', 'Идеи в черновике'),
            ('design.read', DesignProject, DesignProject.status != 'approved', 'design_pending', 'Дизайн без утверждения'),
            ('procurement.read', PurchaseOrder, PurchaseOrder.status.in_(['approved', 'ordered', 'in_transit']), 'orders_active', 'Заказы в работе'),
            ('suppliers.read', Supplier, Supplier.status == 'found', 'suppliers_found', 'Новые поставщики'),
            ('catalog.read', SKU, SKU.status != 'archived', 'catalog_current', 'Неархивные SKU')):
            if permission not in allowed or ('viewer' in effective_roles(user) and permission != 'catalog.read'):
                continue
            value, fresh, reason = aggregate(db, user['tenant_id'], model, predicate)
            result.append(card(code, title, value, model.__tablename__, fresh, reason=reason))
            if len(result) == 6:
                break
    return bounded({'as_of': instant.isoformat(), 'period_start': start.date().isoformat(), 'period_end': instant.date().isoformat(),
                    'cards': result, 'scope': 'declared_role_profile_not_personal', 'external_realtime': False})


def capture_one(engine, identity, instant=None):
    instant = utc(instant or now())
    with transaction(engine) as db:
        # Disabled scalar check before any calendar/domain source collection.
        meta = db.execute(select(Policy.tenant_id, Policy.kind, Policy.profile_role, Policy.enabled).where(Policy.id == identity)).first()
        if meta is None or not meta.enabled:
            return {'state': 'disabled', 'captured': False}
        service_user = {'id': 'automatic-capture:' + identity, 'tenant_id': meta.tenant_id, 'roles': [meta.profile_role]}
        row = own_policy(db, service_user, identity, True)
        if not row.enabled:
            return {'state': 'disabled', 'captured': False}
        config = row.configuration
        row.last_attempt_at = instant  # technical only, not source/version/hash
        current_profile = profile(row.profile_role)
        if (config['accepted_profile_hash'] != current_profile['profile_hash'] or config['accepted_permissions'] != current_profile['permissions']):
            return {'state': 'profile_reconfirmation_required', 'captured': False}
        selected_calendar = calendar(db, row.tenant_id, True)
        if (config['calendar_version'], config['calendar_hash']) != (selected_calendar['version'], selected_calendar['calendar_hash']):
            return {'state': 'calendar_reconfirmation_required', 'captured': False}
        local = instant.astimezone(ZoneInfo(selected_calendar['timezone']))
        if local.hour * 60 + local.minute < config['run_minute'] or instant < utc(row.created_at):
            return {'state': 'not_due', 'captured': False}
        if row.kind == 'monthly_adoption':
            if local.day != 1:
                return {'state': 'missed_monthly_run_no_backfill', 'captured': False}
            previous = local.date().replace(day=1) - timedelta(days=1)
            month = previous.replace(day=1)
            period = month.isoformat()
        else:
            period = local.date().isoformat()
        existing = db.scalar(select(Evidence.id).where(Evidence.tenant_id == row.tenant_id, Evidence.policy_id == row.id, Evidence.business_period == period))
        if existing:
            return {'state': 'already_captured', 'captured': False, 'id': existing}
        source = monthly_source(db, service_user, month, selected_calendar['timezone'], config, instant) if row.kind == 'monthly_adoption' else dashboard_source(db, service_user, instant)
        snapshot = bounded({'algorithm': ALGORITHM, 'kind': row.kind, 'business_period': period,
            'policy_id': row.id, 'policy_version': row.version,
            'captured_at': instant.isoformat(), 'profile': current_profile, 'calendar': selected_calendar,
            'source': source, 'company_accepted': False, 'external_writes': 0,
            'personal_snapshot': False, 'missed_periods_reconstructed': False})
        source_hash = digest({'source': source, 'profile': current_profile, 'calendar': selected_calendar})
        evidence = Evidence(id=str(uuid4()), tenant_id=row.tenant_id, policy_id=row.id, kind=row.kind,
            profile_role=row.profile_role, business_period=period, policy_version=row.version,
            requires_finance=row.requires_finance,
            source_hash=source_hash, snapshot_hash=digest(snapshot), snapshot=snapshot, created_at=instant)
        db.add(evidence)
        db.flush()
        log(db, service_user, 'automatic_capture.recorded', {'id': evidence.id, 'policy_id': row.id, 'period': period})
        return {'state': 'captured', 'captured': True, 'id': evidence.id}


def tick(engine, instant=None, batch=25):
    if type(batch) is not int or not 1 <= batch <= 100:
        raise ValueError('Bounded batch required')
    with Session(engine) as db:
        ids = list(db.scalars(select(Policy.id).where(Policy.enabled.is_(True))
            .order_by(Policy.last_attempt_at.asc().nullsfirst(), Policy.id).limit(batch)))
    result = {'attempted': len(ids), 'captured': 0, 'failed': 0, 'external_writes': 0}
    for identity in ids:
        try:
            result['captured'] += int(capture_one(engine, identity, instant)['captured'])
        except Exception:
            result['failed'] += 1  # bounded generic code; no exception/source text retained
            try:
                with transaction(engine) as db:
                    db.execute(Policy.__table__.update().where(Policy.id == identity).values(last_attempt_at=instant or now()))
            except Exception:
                pass  # A technical bookkeeping failure must not suppress the next policy.
    return result


def evidence_exact(db, user, identity):
    meta = db.execute(select(Evidence.kind, Evidence.profile_role, Evidence.requires_finance).where(Evidence.tenant_id == user['tenant_id'], Evidence.id == identity)).first()
    if meta is None:
        raise HTTPException(404, 'Capture not found')
    authorize_read(user, meta.kind, meta.profile_role)
    if meta.requires_finance and 'finance.read' not in permissions(user):
        raise HTTPException(403, 'Historical profile requires current finance access')
    row = db.scalar(select(Evidence).where(Evidence.tenant_id == user['tenant_id'], Evidence.id == identity,
                                           bytes_sql(db, Evidence.snapshot) <= MAX_BYTES))
    if row is None or digest(row.snapshot) != row.snapshot_hash:
        raise HTTPException(409, 'Captured evidence exceeds bounds or fails integrity')
    snapshot = row.snapshot
    captured_profile = snapshot.get('profile') if isinstance(snapshot, dict) else None
    if not isinstance(captured_profile, dict) or not isinstance(captured_profile.get('permissions'), list):
        raise HTTPException(409, 'Captured role profile is malformed')
    captured_permissions = captured_profile['permissions']
    if (captured_profile.get('role') != row.profile_role or len(captured_permissions) > 100 or
            any(not isinstance(value, str) or not 1 <= len(value) <= 100 for value in captured_permissions) or
            row.requires_finance != ('finance.read' in captured_permissions) or
            captured_profile.get('profile_hash') != digest({'role': row.profile_role, 'permissions': captured_permissions})):
        raise HTTPException(409, 'Historical role/finance classification disagrees with frozen profile')
    if (snapshot.get('policy_id'), snapshot.get('policy_version'), snapshot.get('kind'), snapshot.get('business_period')) != (row.policy_id, row.policy_version, row.kind, row.business_period):
        raise HTTPException(409, 'Captured evidence identity does not match its snapshot')
    if digest({key: snapshot.get(key) for key in ('source', 'profile', 'calendar')}) != row.source_hash:
        raise HTTPException(409, 'Captured source hash does not match frozen sources')
    try:
        replay = pure.replay(row.snapshot['source']['frozen']) if row.kind == 'monthly_adoption' else {'valid': True, 'basis': 'frozen_card_observation_not_current_recalculation'}
    except (ValueError, TypeError, KeyError):
        raise HTTPException(409, 'Captured monthly replay source is invalid') from None
    return {'id': row.id, 'policy_id': row.policy_id, 'policy_version': row.policy_version,
            'business_period': row.business_period, 'snapshot': row.snapshot, 'source_hash': row.source_hash,
            'immutable': True, 'replay': replay, 'source_current': None}


def configuration_exact(db, user, policy_id, identity):
    # Configuration declarations can contain a previously financial profile.
    # Require manager finance access before selecting any historical JSON.
    if not effective_roles(user) & {'head', 'admin'} or not {'automation.write', 'finance.read'} <= permissions(user):
        raise HTTPException(403, 'Manager financial configuration access required')
    own_policy(db, user, policy_id)
    row = db.scalar(select(Configuration).where(Configuration.tenant_id == user['tenant_id'], Configuration.policy_id == policy_id,
        Configuration.id == identity, bytes_sql(db, Configuration.snapshot) <= CONFIG_BYTES))
    if row is None:
        raise HTTPException(404, 'Bounded configuration evidence not found')
    if not isinstance(row.snapshot, dict) or digest(row.snapshot) != row.configuration_hash:
        raise HTTPException(409, 'Configuration fingerprint mismatch')
    if row.version > 1:
        previous = db.scalar(select(Configuration).where(Configuration.tenant_id == user['tenant_id'], Configuration.policy_id == policy_id,
            Configuration.version == row.version - 1, bytes_sql(db, Configuration.snapshot) <= CONFIG_BYTES))
        if previous is None or digest(previous.snapshot) != previous.configuration_hash:
            raise HTTPException(409, 'Immediate configuration predecessor is missing or invalid')
    return {'id': row.id, 'policy_id': row.policy_id, 'version': row.version, 'created_at': row.created_at,
            'configuration': row.snapshot, 'immutable': True,
            'integrity': 'selected_and_immediate_predecessor_hashes_verified_not_full_chain'}


def preview(engine, user, identity, instant=None):
    instant = utc(instant or now())
    with transaction(engine) as db:
        row = own_policy(db, user, identity, True)
        # Manual preview is explicit and allowed for disabled policies, but never
        # changes technical clocks or generates capture evidence/audit.
        config = row.configuration
        selected = calendar(db, row.tenant_id, True)
        declared = profile(row.profile_role)
        if config['accepted_profile_hash'] != declared['profile_hash'] or config['accepted_permissions'] != declared['permissions']:
            raise HTTPException(409, 'Current profile must be explicitly reconfirmed')
        if (config['calendar_version'], config['calendar_hash']) != (selected['version'], selected['calendar_hash']):
            raise HTTPException(409, 'Saved calendar must be explicitly reconfirmed')
        service_user = {'id': 'declared-profile:' + row.id, 'tenant_id': row.tenant_id, 'roles': [row.profile_role]}
        local = instant.astimezone(ZoneInfo(selected['timezone']))
        month = (local.date().replace(day=1) - timedelta(days=1)).replace(day=1)
        source = monthly_source(db, service_user, month, selected['timezone'], config, instant) if row.kind == 'monthly_adoption' else dashboard_source(db, service_user, instant)
        return {'policy_id': row.id, 'policy_version': row.version, 'kind': row.kind, 'profile_role': row.profile_role,
                'source': source, 'as_of': instant.isoformat(), 'manual_preview': True, 'immutable_capture': False,
                'enabled': row.enabled, 'external_writes': 0, 'source_current': True}
