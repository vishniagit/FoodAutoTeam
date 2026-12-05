"""Linked financial sources: configuration and durable requests, never HTTP in a transaction."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, update, func
from ..models import now
from ..finance_source_models import FinancialLinkedSource as Source, FinancialSourceJob as Job, FinancialSourceRun as Run, FinancialSourceApplication as Application, FinancialSourceItem as Item
from ..calculation_models import CalculationImport
from .finance_sources_download import google_document, SourceDownloadError
from .finance_source_access import source_owner
from .operations import claim
from .audit import log

ACTIVE = ('queued', 'running', 'retry')
DEFAULT_SHEETS = ['затраты факт', 'план затрат', 'ДДС']


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def next_run(configuration, instant=None):
    schedule = configuration.get('schedule', {})
    zone = ZoneInfo(schedule.get('timezone', 'Europe/Moscow'))
    local = utc(instant or now()).astimezone(zone)
    target = local.replace(hour=schedule.get('hour', 9), minute=schedule.get('minute', 0), second=0, microsecond=0)
    if target <= local: target += timedelta(days=1)
    return target.astimezone(timezone.utc)


def owned(db, tenant, identity, *, lock=False):
    query = select(Source).where(Source.tenant_id == tenant, Source.id == identity)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None: raise HTTPException(404, 'Источник не найден')
    return row


def private_access(db, user, source):
    from .cash_ledger import payroll_required
    from .calculation_center import whole_workspace
    whole_workspace(user)
    if source.configuration.get('private', True): payroll_required(db, user)


def failing_sources(db, tenant, since):
    """Names of enabled linked files with an error and no success since `since`; None if none are enabled."""
    sources = list(db.scalars(select(Source).where(Source.tenant_id == tenant, Source.enabled.is_(True))))
    if not sources:
        return None
    since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
    def stale(stamp):
        return stamp is None or (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)) < since
    return [source.name for source in sources if source.last_error_code and stale(source.last_success_at)]


def latest_job(db, source):
    return db.scalar(select(Job).where(Job.tenant_id == source.tenant_id, Job.source_id == source.id).order_by(Job.created_at.desc(), Job.id.desc()).limit(1))


def job_view(job):
    return {'id': job.id, 'state': job.state, 'error_code': job.error_code, 'next_attempt_at': job.next_attempt_at} if job else None


def present(db, source):
    job = latest_job(db, source)
    run = db.get(Run, source.latest_run_id) if source.latest_run_id else None
    pending_initial = db.scalar(select(func.count()).select_from(Item).where(Item.tenant_id==source.tenant_id,Item.source_id==source.id,Item.target_id=='',Item.removed.is_(False))) or 0
    if job and job.state in ACTIVE: status = 'running' if job.state == 'running' else 'queued'
    elif source.last_error_code: status = 'failed'
    elif not source.initial_accepted_at: status = 'needs_initial_review'
    elif not source.enabled: status = 'disabled'
    elif pending_initial or run and any(run.summary.get(key, 0) for key in ('changed', 'conflicts', 'invalid')): status = 'needs_review'
    else: status = 'ready'
    return {'id': source.id, 'name': source.name, 'url': source.url, 'version': source.version,
        'enabled': source.enabled, 'private': source.configuration.get('private', True),
        'selected_sheets': source.configuration.get('selected_sheets', DEFAULT_SHEETS),
        'profile': source.configuration.get('profile', 'team_finance_v1'),
        'account_mapping': source.configuration.get('account_mapping', {}),
        'legacy_import_id': source.configuration.get('legacy_import_id'),
        'schedule': source.configuration.get('schedule', {'hour': 9, 'minute': 0, 'timezone': 'Europe/Moscow'}),
        'last_checked_at': source.last_checked_at, 'last_success_at': source.last_success_at,
        'last_changed_at': source.last_changed_at, 'last_error_code': source.last_error_code,
        'next_run_at': source.next_run_at, 'latest_run_id': source.latest_run_id,
        'initial_accepted_at': source.initial_accepted_at, 'factual_data_date': run.summary.get('factual_data_date') if run else None,
        'status': status, 'job': job_view(job), 'pending_initial_rows':pending_initial}


def configure(db, user, body, identity=None):
    from .cash_ledger import payroll_required, seed
    from .calculation_center import whole_workspace
    whole_workspace(user); payroll_required(db, user)
    if user.get('demo') or user['id'].startswith(('demo:', 'system:')):
        raise HTTPException(403, 'Подключить источник может пользователь с личным входом')
    values = body.model_dump(exclude_unset=True, mode='json')
    version = values.pop('version', None)
    if identity:
        source = owned(db, user['tenant_id'], identity, lock=True)
        if source.configuration.get('profile') == 'unit_economics_v1':
            raise HTTPException(403, 'Служебный источник юнит-экономики настраивается только командой оператора')
        if version != source.version: raise HTTPException(409, 'Настройки источника изменились')
        if 'url' in values:
            try: document, url = google_document(values['url'])
            except SourceDownloadError: raise HTTPException(422, 'Нужна ссылка на таблицу Google') from None
            if document != source.document_id: raise HTTPException(422, 'Другой документ подключите отдельным источником')
        configuration = {**source.configuration}
        for key in ('selected_sheets', 'schedule', 'profile', 'account_mapping', 'legacy_import_id', 'private'):
            if key in values: configuration[key] = values[key]
        interpretation_changed = any(configuration.get(key) != source.configuration.get(key) for key in ('selected_sheets', 'profile', 'account_mapping', 'legacy_import_id'))
        if values.get('enabled') and (source.initial_accepted_at is None or interpretation_changed):
            raise HTTPException(409, 'Сначала проверьте и примите предпросмотр новых настроек')
        claim(db, source, version)
        source.configuration = configuration
        source.name = values.get('name', source.name)
        if interpretation_changed:
            source.enabled = False; source.initial_accepted_at = None
        elif 'enabled' in values: source.enabled = values['enabled']
        source.next_run_at = next_run(configuration) if source.enabled else None
        db.execute(update(Job).where(Job.source_id == source.id, Job.tenant_id == source.tenant_id, Job.state.in_(ACTIVE)).values(
            state='failed', error_code='source_configuration_changed', lease_token=None, lease_until=None), execution_options={'synchronize_session': False})
    else:
        try: document, url = google_document(values['url'])
        except SourceDownloadError: raise HTTPException(422, 'Нужна ссылка на таблицу Google') from None
        configuration = {'selected_sheets': values.get('selected_sheets', DEFAULT_SHEETS),
            'schedule': values.get('schedule', {'hour': 9, 'minute': 0, 'timezone': 'Europe/Moscow'}),
            'profile': values.get('profile', 'team_finance_v1'), 'account_mapping': values.get('account_mapping', {}),
            'private': True, 'legacy_import_id': values.get('legacy_import_id')}
        duplicate = db.scalar(select(Source).where(Source.tenant_id == user['tenant_id'], Source.document_id == document, Source.provider == 'google_sheets').with_for_update())
        if duplicate:
            if duplicate.configuration != configuration or duplicate.name != values['name'] or duplicate.owner_subject != user['id']:
                raise HTTPException(409, 'Эта таблица уже подключена; измените существующий источник')
            return present(db, duplicate)
        source = Source(tenant_id=user['tenant_id'], document_id=document, url=url, name=values['name'],
            owner_subject=user['id'], owner_roles=list(user['roles']), configuration=configuration, enabled=False)
        db.add(source); db.flush()
    legacy = source.configuration.get('legacy_import_id')
    if legacy:
        batch = db.scalar(select(CalculationImport).where(CalculationImport.id == legacy, CalculationImport.tenant_id == user['tenant_id']))
        if batch is None: raise HTTPException(422, 'Прежний документ не найден в организации')
        try: linked_document, _ = google_document(batch.source_ref)
        except SourceDownloadError: raise HTTPException(422, 'У прежнего документа нет подтверждённой Google-ссылки') from None
        if linked_document != source.document_id: raise HTTPException(422, 'Прежняя загрузка относится к другому документу')
    source_owner(db, source)
    seed(db, user['tenant_id'])
    if not identity: enqueue(db, source, 'initial:' + str(source.version))
    log(db, user, 'finance.source_configured', {'source_id': source.id, 'version': source.version, 'enabled': source.enabled})
    db.flush()
    return present(db, source)


def enqueue(db, source, slot=None):
    # Caller owns the source row lock. Unique active/slot constraints protect a
    # scheduler/manual overlap even on a first source with no prior job.
    existing = db.scalar(select(Job).where(Job.source_id == source.id, Job.tenant_id == source.tenant_id, Job.state.in_(ACTIVE)))
    if existing: return existing
    slot = slot or 'manual:' + str(uuid4())
    existing = db.scalar(select(Job).where(Job.source_id == source.id, Job.tenant_id == source.tenant_id, Job.slot_key == slot))
    if existing: return existing
    job = Job(tenant_id=source.tenant_id, source_id=source.id, source_version=source.version, slot_key=slot, next_attempt_at=now())
    db.add(job); db.flush()
    return job


def request_sync(db, user, identity, body):
    source = owned(db, user['tenant_id'], identity, lock=True)
    private_access(db, user, source); source_owner(db, source)
    if source.version != body.version: raise HTTPException(409, 'Настройки изменились; обновите источник')
    job = enqueue(db, source, 'manual:' + str(body.request_key))
    log(db, user, 'finance.source_sync_requested', {'source_id': source.id, 'job_id': job.id})
    return {**job_view(job), 'source_id': source.id, 'source_version': job.source_version}


def list_sources(db, user):
    from .calculation_center import whole_workspace
    whole_workspace(user)
    from .cash_ledger import can_payroll
    private = can_payroll(db, user)
    items = [present(db, source) for source in db.scalars(select(Source).where(Source.tenant_id == user['tenant_id']).order_by(Source.created_at, Source.id))]
    if not private:
        for item in items:
            item.update(url='', account_mapping={}, selected_sheets=[], legacy_import_id=None, can_review=False)
    else:
        for item in items: item['can_review'] = True
    return {'items': items}


def run_view(db, run):
    applications = list(db.scalars(select(Application).where(Application.tenant_id == run.tenant_id, Application.run_id == run.id)))
    return {'id': run.id, 'source_id': run.source_id, 'source_version': run.source_version, 'created_at': run.created_at,
        'preview_hash': run.preview_hash, 'summary': run.summary, 'factual_data_date': run.summary.get('factual_data_date'),
        'applied_rows': len({key for app in applications for key in app.selected_rows})}


def list_runs(db, user, identity):
    source = owned(db, user['tenant_id'], identity)
    # Summaries contain counts/cutoffs only, never bank/payroll row data.
    from . import attention_rules, dd2_attention
    settings = attention_rules.read(db, user)
    return {'items': [run_view(db, run) for run in db.scalars(select(Run).where(Run.tenant_id == user['tenant_id'], Run.source_id == source.id)
        .order_by(Run.created_at.desc(), Run.id).limit(30))], 'job': job_view(latest_job(db, source)),
        'jobs': [{'id': job.id, 'created_at': job.created_at, 'state': job.state, 'error_code': job.error_code, 'run_id': job.run_id,
                   'attention': dd2_attention.error(settings, job.state)}
                 for job in db.scalars(select(Job).where(Job.tenant_id == user['tenant_id'], Job.source_id == source.id)
                     .order_by(Job.created_at.desc(), Job.id).limit(30))]}


def owned_run(db, user, identity):
    run = db.scalar(select(Run).where(Run.tenant_id == user['tenant_id'], Run.id == identity))
    if run is None: raise HTTPException(404, 'Предпросмотр не найден')
    source = owned(db, user['tenant_id'], run.source_id)
    private_access(db, user, source)
    return source, run


def preview(db, user, identity):
    source, run = owned_run(db, user, identity)
    if source.configuration.get('profile') == 'unit_economics_v1':
        from . import unit_sync
        current = unit_sync.preview(db, source, run.snapshot['parsed'])
        return {**run_view(db, run), **current, 'can_apply': source.version == run.source_version and source.latest_run_id == run.id,
            'stale': source.version != run.source_version or source.latest_run_id != run.id,
            'reconciliation': unit_sync.reconcile(db, user, source, run.snapshot['parsed'])}
    return {**run_view(db, run), 'rows': run.snapshot['rows'], 'can_apply': source.version == run.source_version,
        'stale': source.version != run.source_version, 'factual_data_date': run.summary.get('factual_data_date'),
        'semantic_errors': run.snapshot['parsed'].get('semantic_errors', []),
        'source_warnings': run.snapshot['parsed'].get('issues', []),
        'balances': run.snapshot['parsed'].get('balances', []),
        'profile_metadata': run.snapshot['parsed'].get('profile_metadata', {}),
        'reports': run.snapshot['parsed'].get('reports', [])}


def latest_valid_plan(db, user):
    from .cash_ledger import can_payroll
    if not can_payroll(db, user): return None
    applications = db.scalars(select(Application).where(Application.tenant_id == user['tenant_id'])
        .order_by(Application.created_at.desc(), Application.id.desc()))
    for application in applications:
        if application.result.get('_automatic') or application.result.get('_plan_review'): continue
        source = db.get(Source, application.source_id)
        run = db.get(Run, application.run_id)
        if source is None or run is None or source.initial_accepted_at is None: continue
        if source.configuration.get('profile') == 'unit_economics_v1': continue
        interpretation = ('selected_sheets', 'profile', 'account_mapping', 'legacy_import_id', 'private')
        if any(run.snapshot.get('configuration', {}).get(key) != source.configuration.get(key) for key in interpretation): continue
        # Human-accepted evidence remains selected until a later human review.
        # Unknown cash rows do not invalidate unrelated plan cells; budget parser
        # validates its own date/amount/formula basis before any P&L draft change.
        return {'id': run.id, 'source_id': source.id, 'source_ref': source.url, 'book': run.snapshot['book'],
            'fingerprint': run.content_hash, 'created_at': run.created_at}
    return None
