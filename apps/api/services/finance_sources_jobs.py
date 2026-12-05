"""Daily durable link jobs. HTTP and workbook parsing never hold database locks."""
from datetime import timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, or_, update
from sqlalchemy.orm import Session
from ..models import now
from ..finance_source_models import FinancialLinkedSource as Source, FinancialSourceJob as Job, FinancialSourceRun as Run, FinancialSourceApplication as Application, FinancialSourceItem as Item
from .finance_sources import ACTIVE, utc, next_run, enqueue, owned
from .finance_source_access import source_owner, worker_scope
from .finance_sources_download import download, SourceDownloadError
from .finance_sources_review import canonical, content_hash, build_preview, apply_rows, financial
from .operations import exception_task, resolve_task
from . import cash_ledger as cash


def schedule(engine, instant=None):
    instant = utc(instant or now())
    with Session(engine) as db:
        if engine.dialect.name == 'sqlite':
            from .pnl_validation import sqlite_write_transaction
            sqlite_write_transaction(db)
        sources = list(db.scalars(select(Source).where(Source.enabled.is_(True), Source.initial_accepted_at.is_not(None),
            or_(Source.next_run_at.is_(None), Source.next_run_at <= instant)).order_by(Source.next_run_at, Source.id)
            .limit(50).with_for_update(skip_locked=True)))
        for source in sources:
            try: source_owner(db, source)
            except HTTPException:
                source.last_error_code = 'owner_access_revoked'; source.next_run_at = next_run(source.configuration, instant)
                continue
            zone = source.configuration.get('schedule', {}).get('timezone', 'Europe/Moscow')
            from zoneinfo import ZoneInfo
            slot = 'daily:' + instant.astimezone(ZoneInfo(zone)).date().isoformat() + ':v' + str(source.version)
            enqueue(db, source, slot)
            source.next_run_at = next_run(source.configuration, instant)
        db.commit()
    return len(sources)


def claim_job(engine, instant=None, *, source_id=None, tenant=None):
    instant = utc(instant or now())
    with Session(engine) as db:
        if engine.dialect.name == 'sqlite':
            from .pnl_validation import sqlite_write_transaction
            sqlite_write_transaction(db)
        query = select(Job.id, Job.source_id, Job.tenant_id).where(Job.state.in_(ACTIVE),
            Job.next_attempt_at <= instant, or_(Job.lease_until.is_(None), Job.lease_until <= instant))
        if source_id is not None: query = query.where(Job.source_id == source_id, Job.tenant_id == tenant)
        candidates = list(db.execute(query.order_by(Job.next_attempt_at, Job.created_at, Job.id).limit(20)))
        for identity, source_id, tenant in candidates:
            source = db.scalar(select(Source).where(Source.id == source_id, Source.tenant_id == tenant).with_for_update(skip_locked=True))
            if source is None: continue
            job = db.scalar(select(Job).where(Job.id == identity, Job.tenant_id == tenant, Job.state.in_(ACTIVE),
                or_(Job.lease_until.is_(None), Job.lease_until <= instant)).with_for_update(skip_locked=True))
            if job is None: continue
            if source.version != job.source_version or job.slot_key.startswith('daily:') and not source.enabled:
                job.state = 'failed'; job.error_code = 'source_configuration_changed'
                continue
            try: source_owner(db, source)
            except HTTPException:
                job.state = 'failed'; job.error_code = source.last_error_code = 'owner_access_revoked'
                continue
            token = str(uuid4())
            job.state = 'running'; job.lease_token = token; job.lease_until = instant + timedelta(seconds=180); job.attempts += 1
            source.last_checked_at = instant
            result = {'id': job.id, 'tenant': tenant, 'source_id': source.id, 'version': source.version,
                'document_id': source.document_id, 'provider': source.provider, 'configuration': canonical(source.configuration), 'token': token}
            db.commit()
            return result
        db.commit()
    return None


PERMANENT = frozenset({'owner_access_revoked', 'source_access_required', 'missing_sheet', 'schema_changed',
    'invalid_workbook', 'source_too_large', 'unsafe_redirect', 'invalid_google_url'})
FAST_ATTEMPTS, CATCH_UP, HANDOVER = 5, timedelta(hours=2), timedelta(minutes=30)


def record_failure(engine, lease, code, delay=None):
    with Session(engine) as db:
        source = owned(db, lease['tenant'], lease['source_id'], lock=True)
        job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']).with_for_update())
        if job is None: return
        attempt_at = now() + timedelta(seconds=delay or min(3600, 30 * 2**min(job.attempts, 6)))
        upcoming = utc(source.next_run_at) if source.next_run_at else None
        if code not in PERMANENT and job.attempts >= FAST_ATTEMPTS:
            # A transient failure (network, timeout, rate limit) outlasting the fast retries is tried every two hours
            # instead of waiting a whole day; the next daily slot takes over once it is close.
            attempt_at = max(attempt_at, now() + CATCH_UP)
        terminal = code in PERMANENT or job.attempts >= FAST_ATTEMPTS and (upcoming is None or attempt_at >= upcoming - HANDOVER)
        job.state = 'failed' if terminal else 'retry'; job.error_code = code
        job.next_attempt_at = attempt_at
        job.lease_token = None; job.lease_until = None
        source.last_error_code = code
        exception_task(db, source.tenant_id, 'finance_source_sync', source.id,
            'Финансовая таблица: проверьте доступ или структуру подключённого источника', 'finance')
        db.commit()


def process_one(engine, lease, *, fetch=download):
    try:
        # Recheck a queued/leased owner's current authority immediately before
        # network access. The final transaction fences a revocation mid-download.
        with Session(engine) as db:
            source = owned(db, lease['tenant'], lease['source_id'])
            job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']))
            if job is None or source.version != lease['version'] or utc(job.lease_until) <= utc(now()):
                return {'state': 'fenced'}
            source_owner(db, source)
        unit = lease['configuration'].get('profile') == 'unit_economics_v1'
        with TemporaryDirectory(prefix='codex-U1-' if unit else 'foodautoteam-finance-source-') as directory:
            target = Path(directory) / 'source.xlsx'
            downloaded = (fetch(lease['document_id'], target, provider=lease['provider']) if unit and fetch is download
                          else fetch(lease['document_id'], target))
            if unit:
                from .unit_workbook import read
                parsed = read(target)
                return process_unit(engine, lease, parsed, downloaded)
            from .calculation_import import read_linked_file
            from .cash_import import read_linked_statement
            book = read_linked_file(target, selected_sheets=lease['configuration']['selected_sheets'])
            parsed = read_linked_statement(target, lease['source_id'], profile=lease['configuration'].get('profile', 'team_finance_v1'), selected_sheets=lease['configuration']['selected_sheets'])
            parsed = canonical(parsed); book = canonical(book)
            import json
            if len(json.dumps({'parsed': parsed, 'book': book}, ensure_ascii=False).encode()) > 16*1024*1024:
                raise SourceDownloadError('source_too_large')
        # Same lock order as a human application: tenant ledger, source, then job.
        with Session(engine) as db:
            cash.ledger_lock(db, lease['tenant'])
            source = owned(db, lease['tenant'], lease['source_id'], lock=True)
            job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']).with_for_update())
            if job is None or source.version != lease['version'] or utc(job.lease_until) <= utc(now()):
                return {'state': 'fenced'}
            source_owner(db, source)
            with worker_scope(source) as actor:
                preview = build_preview(db, source, parsed)
            reserved_future = False
            for row in preview['rows']:
                if (row['target_type'] != 'operation' or row['target_id'] or row['reason'] == 'missing_from_source'
                        or not row['after'].get('planned') or not row['after'].get('paid_on')):
                    continue
                item = db.scalar(select(Item).where(Item.tenant_id==source.tenant_id,Item.source_id==source.id,Item.identity_key==row['id']))
                if item is None:
                    db.add(Item(tenant_id=source.tenant_id,source_id=source.id,identity_key=row['id'],target_type='operation',
                        target_id='',target_version=0,source_fingerprint=content_hash({'operations':[row['after']]}),
                        last_source=financial(row['after']),source_ref={**row['after'].get('source',{}),'pending_initial_review':True,'future_confirmation_required':True}))
                    reserved_future = True
            if reserved_future:
                db.flush()
                with worker_scope(source): preview = build_preview(db, source, parsed)
            content = content_hash(parsed)
            previous = db.get(Run, source.latest_run_id) if source.latest_run_id else None
            if previous and previous.source_version == source.version and previous.content_hash == content and previous.preview_hash == preview['preview_hash']:
                run = previous
            else:
                run = Run(tenant_id=source.tenant_id, source_id=source.id, job_id=job.id, source_version=source.version,
                    raw_hash=downloaded['raw_hash'], content_hash=content, preview_hash=preview['preview_hash'],
                    snapshot={'book': book, 'parsed': parsed, 'rows': preview['rows'], 'configuration': lease['configuration']}, summary=preview['summary'])
                db.add(run); db.flush()
                if previous is None or previous.content_hash != content: source.last_changed_at = now()
            source.latest_run_id = run.id; source.last_success_at = now(); source.last_error_code = ''
            job.run_id = run.id; job.state = 'succeeded'; job.error_code = ''; job.lease_token = None; job.lease_until = None
            # Only new, complete, known rows can enter an active source unattended.
            if source.enabled and source.initial_accepted_at:
                selected = {row['id'] for row in preview['rows'] if row['action'] == 'new' and row['selected_default']}
                if selected:
                    with worker_scope(source, applying=True) as actor:
                        result = apply_rows(db, actor, source, preview['rows'], selected, automatic=True)
                    db.add(Application(tenant_id=source.tenant_id, source_id=source.id, run_id=run.id, source_version=source.version,
                        preview_hash=run.preview_hash, request_key='auto:'+job.id, selected_rows=sorted(selected), result={**result, '_automatic': True}))
            if any(preview['summary'].get(key, 0) for key in ('changed', 'conflicts', 'invalid')) or any(row['reason']=='initial_review_required' for row in preview['rows']):
                exception_task(db, source.tenant_id, 'finance_source_review', source.id,
                    'Финансовая таблица: проверьте изменения сумм, статей или ручных правок', 'finance')
            else: resolve_task(db, source.tenant_id, 'finance_source_review', source.id)
            resolve_task(db, source.tenant_id, 'finance_source_sync', source.id)
            run_identity = run.id
            db.commit()
        return {'state': 'succeeded', 'run_id': run_identity}
    except SourceDownloadError as error:
        record_failure(engine, lease, error.code, error.retry_after)
    except HTTPException:
        record_failure(engine, lease, 'owner_access_revoked')
    except (ValueError, KeyError, TypeError) as error:
        code = 'missing_sheet' if str(error).startswith('missing_sheet') else 'schema_changed'
        record_failure(engine, lease, code)
    except Exception as error:
        # Type and code location only: no payloads, amounts or credentials in worker logs.
        import logging, traceback
        frame = traceback.extract_tb(error.__traceback__)[-1]
        logging.getLogger(__name__).warning('finance source %s failed: %s at %s:%s', lease.get('source_id'), type(error).__name__,
                                            frame.filename.rsplit('/', 1)[-1], frame.lineno)
        record_failure(engine, lease, 'source_processing_failed')
    return {'state': 'failed'}


def tick(engine, instant=None):
    scheduled = schedule(engine, instant)
    lease = claim_job(engine, instant)
    result = process_one(engine, lease) if lease else {'state': 'idle'}
    return {'scheduled': scheduled, 'processed': int(result['state'] == 'succeeded'), 'failed': int(result['state'] == 'failed')}


def process_unit(engine, lease, parsed, downloaded):
    from . import unit_sync as unit
    from .audit import log
    with Session(engine) as db:
        cash.ledger_lock(db, lease['tenant'])
        source = owned(db, lease['tenant'], lease['source_id'], lock=True)
        job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']).with_for_update())
        if job is None or source.version != lease['version'] or utc(job.lease_until) <= utc(now()): return {'state': 'fenced'}
        source_owner(db, source)
        with worker_scope(source) as actor:
            unit.propose(db, source, parsed, actor)
            preview = unit.preview(db, source, parsed)
            content = unit.content_hash(parsed)
            previous = db.get(Run, source.latest_run_id) if source.latest_run_id else None
            # Keep a run for every successful job, even when values are unchanged.
            run = Run(tenant_id=source.tenant_id, source_id=source.id, job_id=job.id, source_version=source.version,
                raw_hash=downloaded['raw_hash'], content_hash=content, preview_hash=preview['preview_hash'],
                snapshot={'parsed': parsed, 'rows': preview['rows'], 'configuration': lease['configuration']}, summary=preview['summary'])
            db.add(run); db.flush()
            if previous is None or previous.content_hash != content: source.last_changed_at = now()
            source.latest_run_id = run.id; source.last_success_at = now(); source.last_error_code = ''
            job.run_id = run.id; job.state = 'succeeded'; job.error_code = ''; job.lease_token = None; job.lease_until = None
            if source.enabled and source.initial_accepted_at:
                selected = {r['id'] for r in preview['rows'] if r['selected_default']}
                if selected:
                    with worker_scope(source, applying=True) as actor:
                        result = unit.apply_rows(db, actor, source, run, preview['rows'], selected)
                    db.add(Application(tenant_id=source.tenant_id, source_id=source.id, run_id=run.id, source_version=source.version,
                        preview_hash=run.preview_hash, request_key='auto:'+job.id, selected_rows=sorted(selected), result={**result, '_automatic': True}))
            unit.update_review_task(db, source, preview)
            resolve_task(db, source.tenant_id, 'finance_source_sync', source.id)
            log(db, actor, 'finance.unit_workbook_captured', {'run_id': run.id, 'summary': preview['summary']})
        identity = run.id
        db.commit()
    return {'state': 'succeeded', 'run_id': identity}
