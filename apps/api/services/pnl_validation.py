"""Repeatable financial checks delivered by the existing transactional outbox."""
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..models import now
from ..pnl_validation_models import PnlValidationRun
from ..marketplace_work_models import MarketplaceFact
from ..pnl_models import PnlMonth
from ..workspace_models import OutboxEvent
from ..queue_models import QueueDelivery
from . import pnl
from .marketplace_work import digest
from .operations import exception_task, resolve_task

EVENT_TYPE = 'pnl.validation.requested'
SCAN_EVENT_TYPE = 'pnl.validation.scan.completed'
ALGORITHM = 'pnl-readiness-v1'


def system_user(tenant):
    return {'id': 'system:pnl-validation', 'tenant_id': tenant, 'roles': ['finance']}


def calculate(db, tenant, month):
    # All reads of one validation share a snapshot even when provider jobs commit.
    bind = db.get_bind()
    if bind.dialect.name == 'postgresql':
        options = {**bind.get_execution_options(), 'isolation_level': 'REPEATABLE READ', 'postgresql_readonly': True}
        with bind.engine.connect().execution_options(**options) as connection:
            with Session(bind=connection) as reader:
                return pnl.report(reader, system_user(tenant), month)
    return pnl.report(db, system_user(tenant), month)


def sqlite_write_transaction(db):
    if db.get_bind().dialect.name == 'sqlite':
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN IMMEDIATE')


def fingerprint(report):
    """Depends on evidence and decisions, never on the date-bearing source_hash."""
    readiness = report.get('readiness', {})
    source = readiness.get('sources', {})
    return digest({'algorithm': ALGORITHM, 'month': report['month'], 'version': report['version'], 'status': report['status'],
        'settings': report['settings'],
        'rows': [{'code': row['code'], 'amount': row['amount'], 'complete': row['complete'],
                  'basis': row['auto'].get('basis_hash'), 'manual': row.get('manual'), 'allocation': row.get('allocation'),
                  'issues': [issue['code'] for issue in row.get('issues', [])]} for row in report['rows']],
        'normalization': source.get('normalization'),
        'coverage': source.get('items'), 'source_state': source.get('state'),
        'bank': readiness.get('bank'),
        'blockers': sorted(str(item['key']) for item in report['blockers'])})


def present(run, current=None):
    return {'id': run.id, 'month': run.month.strftime('%Y-%m'), 'fingerprint': run.fingerprint,
            'state': run.state, 'created_at': run.created_at, 'checks': run.checks,
            'stale': current is not None and current != run.fingerprint}


def enqueue(db, tenant, month, report=None):
    start, _ = pnl.month_dates(month)
    sqlite_write_transaction(db)
    report = report or calculate(db, tenant, month)
    basis = fingerprint(report)
    run = db.scalar(select(PnlValidationRun).where(PnlValidationRun.tenant_id == tenant, PnlValidationRun.month == start,
                                                   PnlValidationRun.fingerprint == basis))
    if run:
        return present(run, basis)
    identity = str(uuid5(NAMESPACE_URL, f'pnl-validation-request:{tenant}:{month}:{basis}'))
    event = db.scalar(select(OutboxEvent).where(OutboxEvent.tenant_id == tenant, OutboxEvent.id == identity))
    if event is None:
        try:
            with db.begin_nested():
                event = OutboxEvent(id=identity, tenant_id=tenant, event_type=EVENT_TYPE, payload={'month': month, 'fingerprint': basis})
                db.add(event)
                db.flush()
        except IntegrityError:
            event = db.scalar(select(OutboxEvent).where(OutboxEvent.tenant_id == tenant, OutboxEvent.id == identity))
            if event is None:
                raise
    delivery = db.scalar(select(QueueDelivery).where(QueueDelivery.tenant_id == tenant, QueueDelivery.event_id == event.id))
    state = 'failed' if delivery and delivery.state == 'dead' else 'queued'
    return {'id': event.id, 'month': month, 'fingerprint': basis, 'state': state, 'created_at': event.created_at}


def request(db, user, month):
    # Use the same aggregate basis for every permitted role. Payroll detail never enters history.
    return enqueue(db, user['tenant_id'], month)


def history(db, user, month):
    start, _ = pnl.month_dates(month)
    current = fingerprint(calculate(db, user['tenant_id'], month))
    rows = db.scalars(select(PnlValidationRun).where(PnlValidationRun.tenant_id == user['tenant_id'], PnlValidationRun.month == start)
                      .order_by(PnlValidationRun.created_at.desc(), PnlValidationRun.id).limit(20))
    completed = [present(run, current) for run in rows]
    pending = []
    events = db.scalars(select(OutboxEvent).where(OutboxEvent.tenant_id == user['tenant_id'],
        OutboxEvent.event_type == EVENT_TYPE, OutboxEvent.processed_at.is_(None),
        OutboxEvent.payload['month'].as_string() == month).order_by(OutboxEvent.created_at.desc()).limit(20))
    for event in events:
        delivery = db.scalar(select(QueueDelivery).where(QueueDelivery.tenant_id == user['tenant_id'], QueueDelivery.event_id == event.id))
        pending.append({'id': event.id, 'month': month, 'fingerprint': event.payload['fingerprint'],
            'state': 'failed' if delivery and delivery.state == 'dead' else 'queued', 'created_at': event.created_at,
            'checks': None, 'stale': event.payload['fingerprint'] != current})
    return {'items': pending + completed}


def handle(db, event):
    month = event.payload['month']
    start, _ = pnl.month_dates(month)
    report = calculate(db, event.tenant_id, month)
    basis = fingerprint(report)
    existing = db.scalar(select(PnlValidationRun).where(PnlValidationRun.tenant_id == event.tenant_id,
        PnlValidationRun.month == start, PnlValidationRun.fingerprint == basis))
    if existing:
        return
    readiness = report.get('readiness', {})
    # Safe aggregate-only evidence: no row notes, person names, documents or payroll links.
    axes = {key: {name: value for name, value in readiness.get(key, {}).items()
                  if name in {'state', 'label', 'description', 'complete', 'total', 'confirmed', 'checked'}}
            for key in ('sources', 'review', 'reconciliation', 'closure')}
    state = 'ready' if report['can_close'] or report['status'] == 'closed' else 'needs_review'
    blockers = [{'key': item['key'], 'title': item['title']} for item in report['blockers']]
    checks = {'axes': axes, 'blockers': blockers, 'normalizer': 'ym-realization-compensated-v1',
              'closed_snapshot': report['status'] == 'closed', 'source_changed_while_queued': event.payload['fingerprint'] != basis}
    checks['evidence'] = {'month_version': report['version'], 'since': report['since'], 'until': report['until'],
        'settings_hash': digest(report['settings']), 'bank': readiness.get('bank'),
        'rows': [{'code': row['code'], 'basis_hash': row['auto'].get('basis_hash'),
                  'complete': row['complete'], 'manual_verified': row.get('manual', {}).get('verified', False)} for row in report['rows']]}
    run = PnlValidationRun(tenant_id=event.tenant_id, month=start, fingerprint=basis, algorithm=ALGORITHM,
                           state=state, checks=checks, event_id=event.id)
    db.add(run)
    ref = 'month:' + month
    actionable = [item for item in blockers if item['key'] != 'calendar']
    if actionable and report['status'] != 'closed':
        exception_task(db, event.tenant_id, 'pnl_validation', ref, f'P&L {month}: проверьте {len(actionable)} условий готовности', 'finance')
    else:
        resolve_task(db, event.tenant_id, 'pnl_validation', ref)
    db.flush()


def tick(engine, instant=None):
    """Ten-minute bounded scan; validation changes no financial values or approvals."""
    instant = instant or now()
    checked = queued = failed = 0
    with Session(engine) as db:
        tenants = set(db.scalars(select(MarketplaceFact.tenant_id).where(MarketplaceFact.kind.in_(('finance', 'sales'))).distinct()))
        tenants.update(db.scalars(select(PnlMonth.tenant_id).distinct()))
    for tenant in sorted(tenants):
        try:
            with Session(engine) as db:
                sqlite_write_transaction(db)
                if db.get_bind().dialect.name == 'postgresql':
                    locked = db.scalar(text('SELECT pg_try_advisory_xact_lock(hashtextextended(:key,0))'), {'key': 'pnl-validation-scan:' + tenant})
                    if not locked:
                        continue
                latest = db.scalar(select(func.max(OutboxEvent.created_at)).where(OutboxEvent.tenant_id == tenant, OutboxEvent.event_type == SCAN_EVENT_TYPE))
                if latest and (instant.replace(tzinfo=None) - latest.replace(tzinfo=None)).total_seconds() < 600:
                    continue
                slot = int(instant.timestamp()) // 600
                try:
                    with db.begin_nested():
                        db.add(OutboxEvent(id=str(uuid5(NAMESPACE_URL, f'pnl-validation-scan:{tenant}:{slot}')),
                            tenant_id=tenant, event_type=SCAN_EVENT_TYPE, payload={}, created_at=instant, processed_at=instant))
                        db.flush()
                except IntegrityError:
                    continue
                current = instant.date().replace(day=1)
                earliest = current
                for _ in range(3):
                    earliest = (earliest - timedelta(days=1)).replace(day=1)
                months = {value.strftime('%Y-%m') for value in db.scalars(select(MarketplaceFact.day).where(
                    MarketplaceFact.tenant_id == tenant, MarketplaceFact.kind.in_(('finance', 'sales')),
                    MarketplaceFact.day >= earliest, MarketplaceFact.day <= instant.date()).distinct())}
                months.update(value.strftime('%Y-%m') for value in db.scalars(select(PnlMonth.month).where(
                    PnlMonth.tenant_id == tenant, PnlMonth.month >= earliest, PnlMonth.month <= current)))
                for month in sorted(months):
                    result = enqueue(db, tenant, month)
                    checked += 1
                    queued += result['state'] == 'queued'
                # The scan marker commits with its requests, even if every basis was unchanged.
                db.commit()
        except Exception:
            # Per-tenant failure is visible in stage diagnostics; queue retry handles delivered jobs.
            failed += 1
    return {'checked': checked, 'queued': queued, 'failed': failed}
