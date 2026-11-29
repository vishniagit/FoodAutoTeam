"""Durable capture, explicit SKU mapping and honest management reporting."""
import asyncio
import hashlib
import json
import logging
import os
import traceback
from collections import defaultdict
from datetime import date, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session
from ..models import SKU, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceExpenseImport as ExpenseImport
from ..connectors.marketplace_work import CONTRACTS, content_row, fetch_page, request_interval, wb_peers
from ..connectors.marketplace_sales import configured
from ..connectors import ads_search
from ..connectors.http import ConnectorError, RateLimitError, ResponseError
from ..connectors.ozon_readonly import CapabilityError
from . import marketplace_reports as legacy
from . import promo_capture
from .audit import log
from .operations import exception_task, resolve_task, emit

KINDS = {'orders': 120, 'sales': 60, 'stocks': 60, 'catalog': 1440, 'finance': 1440, 'reviews': 60, 'prices': 180, 'questions': 60, 'ads': 1440, 'funnel': 720, 'promos': 1440, 'payments': 1440}
KINDS.update(ads_search.INTERVALS)
KINDS['promo_items'] = min(promo_capture.INTERVALS.values())
KINDS['funnel_days'] = 1440


def stream_configured(provider, kind):
    if provider == 'ozon' and kind in ads_search.OZON_KINDS:
        return all(ads_search.performance_credentials())
    return configured(provider)


def minimum_interval(provider, kind):
    return promo_capture.INTERVALS[provider] if kind == 'promo_items' else KINDS[kind]


def request_pause(provider, kind):
    # Two methods in one lease can start a read timeout apart.
    return request_interval(provider, kind) + (50 if kind in ('search_queries', 'ads_cluster_list') else 0)


EXPENSES = {'cost': 'Себестоимость периода', 'commission': 'Комиссии', 'logistics': 'Логистика',
    'storage': 'Хранение', 'ads': 'Реклама', 'other': 'Прочие расходы товара',
    'overhead': 'Общие расходы', 'tax': 'Налоги'}
ACTIVE = ('queued', 'running', 'retry')
LOGGER = logging.getLogger(__name__)


def log_worker_failure(error):
    # Exception messages and chained values can contain response bodies or credentials.
    frame = traceback.extract_tb(error.__traceback__)[-1]
    LOGGER.warning('Marketplace worker failed: %s at %s:%s', type(error).__name__,
                   os.path.basename(frame.filename), frame.lineno)


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def instant(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def configured_tenant():
    return os.getenv('MARKETPLACE_TENANT_ID', 'demo' if os.getenv('DEMO_MODE') == 'true' else '')


def account_key(provider):
    if provider == 'ym': return os.getenv('YANDEX_BUSINESS_ID', '').strip() or 'unconfigured'
    return os.getenv(provider.upper()+'_ACCOUNT_ID', '').strip() or (os.getenv('OZON_CLIENT_ID', '').strip() if provider == 'ozon' else 'primary') or 'primary'


def ensure_accounts(db, tenant):
    accounts = []
    for provider in legacy.OPERATING_PROVIDERS:
        if provider == 'ym' and not configured('ym'): continue
        key = account_key(provider)
        account = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.provider == provider, Account.account_key == key))
        if not account:
            account = Account(tenant_id=tenant, provider=provider, account_key=key, label=('Яндекс Маркет · FBS и FBY' if provider == 'ym' else provider.upper()+' · основной кабинет'), secret_ref='env:'+provider)
            db.add(account); db.flush()
        accounts.append(account)
        for kind, minutes in KINDS.items():
            if kind == 'funnel_days' and provider != 'wb':
                continue
            if kind in ads_search.INTERVALS and (provider, kind) not in ads_search.CONTRACTS:
                continue
            campaign_items = kind == 'promo_items'
            if campaign_items:
                if provider not in promo_capture.INTERVALS or tenant != configured_tenant() or not configured(provider):
                    continue
                minutes = minimum_interval(provider, kind)
            if not db.scalar(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id, Stream.kind == kind)):
                stream = Stream(tenant_id=tenant, account_id=account.id, kind=kind,
                    interval_minutes=1440 if provider == 'ym' and kind in ('funnel','payments','ads','promos','reviews','questions') else minutes,
                    enabled=campaign_items)
                db.add(stream)
                if campaign_items:
                    db.flush()
                    log(db, {'tenant_id': tenant, 'id': promo_capture.SYSTEM}, 'marketplace.promo_items_enabled',
                        {'account_id': account.id, 'stream_id': stream.id, 'interval_minutes': minutes})
    db.flush()
    return accounts


ANSWERED_EVERY = timedelta(hours=6)


def answered_recently(db, stream, at):
    """WB reviews/questions: answered pages were read completely within ANSWERED_EVERY."""
    for job in db.scalars(select(Job).where(Job.tenant_id == stream.tenant_id, Job.stream_id == stream.id, Job.status == 'done')
                          .order_by(Job.updated_at.desc()).limit(12)):
        if (job.checkpoint or {}).get('answered'):
            return instant(job.updated_at) > at - ANSWERED_EVERY
    return False


def enqueue(db, stream, since, until, checkpoint=None):
    existing = db.scalar(select(Job).where(Job.tenant_id == stream.tenant_id, Job.stream_id == stream.id, Job.status.in_(ACTIVE)))
    if existing: return existing, False
    job = Job(tenant_id=stream.tenant_id, account_id=stream.account_id, stream_id=stream.id,
              kind=stream.kind, since=since, until=until, **({'checkpoint': checkpoint} if checkpoint else {}),
              next_attempt_at=max(now(), instant(stream.next_request_at)) if stream.next_request_at else now())
    db.add(job); db.flush()
    return job, True


def public_job(job, provider=None):
    status = 'queued' if job.status in ('retry', 'scheduled') else job.status
    error = ads_search.search_stream_error(job.kind, job.error)
    results = {provider: {'ok': job.status == 'done', **({'error': error} if error else {})}} if provider and job.status not in ACTIVE else {}
    return {'id': job.id, 'kind': job.kind, 'since': str(job.since), 'until': str(job.until), 'status': status,
            'progress': error or ('История поставлена в очередь после текущей загрузки.' if job.status == 'scheduled' else 'Загрузка завершена' if job.status == 'done' else f'Сохранено страниц: {job.pages}. Продолжит фоновый обработчик.'),
            'results': results, 'next_attempt_at': instant(job.next_attempt_at),
            'waiting': job.status == 'scheduled' or job.status in ACTIVE and instant(job.next_attempt_at) > now(), 'pages': job.pages, 'attempts': job.attempts}


YM_HISTORY_DAYS = 120


def ym_history_gap(db, tenant, stream, recent_start):
    """(since, until) of the oldest uncovered Yandex Market window before the rolling one, or None.

    History starts at the account's first activity (orders, settlements or sales):
    before it no realization report exists, so a window there would stay partial
    forever. A window retried within a day is skipped, not allowed to block later gaps.
    """
    first = db.scalar(select(func.min(Fact.day)).where(Fact.tenant_id == tenant, Fact.account_id == stream.account_id,
                                                      Fact.kind.in_(('orders', 'finance', 'sales'))))
    if first is None: return None
    history_start = max(first, recent_start-timedelta(days=YM_HISTORY_DAYS))
    jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.stream_id == stream.id, Job.until >= history_start)).all()
    done = [job for job in jobs if job.status == 'done']
    if not done: return None  # The first load is the rolling window; history follows it.
    yesterday = now()-timedelta(days=1)
    retried = {(job.since, job.until) for job in jobs if job.created_at and instant(job.created_at) > yesterday}
    day = history_start
    while day < recent_start:
        if coverage(done, day, day):
            day += timedelta(days=1); continue
        window = (day, min(day+timedelta(days=29), recent_start-timedelta(days=1)))
        if window not in retried: return window
        day = window[1]+timedelta(days=1)
    return None


def schedule(db):
    tenant = configured_tenant()
    if not tenant: return
    accounts = {account.id: account for account in ensure_accounts(db, tenant)}
    for stream in db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.enabled.is_(True),
            or_(Stream.next_run_at.is_(None), Stream.next_run_at <= now()))
            .order_by(Stream.kind == 'promo_items', Stream.id).with_for_update()):
        account = accounts.get(stream.account_id)
        if not account or not stream_configured(account.provider, stream.kind): continue
        if (account.provider, stream.kind) not in CONTRACTS: continue
        if stream.kind == 'promo_items':
            at = now()
            calendar_active = db.scalar(select(Job.id).where(Job.tenant_id == tenant, Job.account_id == account.id,
                Job.kind == 'promos', Job.status.in_(ACTIVE)).limit(1))
            if calendar_active:
                continue
            checkpoint, next_run = promo_capture.prepare(db, stream, account, at)
            if checkpoint is None:
                stream.next_run_at = next_run
                continue
        end = legacy.today()
        # Initial history is split into <=31-day jobs by moving backwards after
        # each successful window. Subsequent runs recheck the recent 31 days.
        start = end
        first_checkpoint = None
        if account.provider == 'ym' and stream.kind in ('sales', 'finance', 'orders'):
            start = end-timedelta(days=29)
            gap = ym_history_gap(db, tenant, stream, start)
            # Monthly realization reports appear late: a window loaded before its
            # report existed stays partial and the rolling window moves past it.
            # Reload the oldest uncovered days, at most once a day per window.
            if gap: start, end = gap
        elif stream.kind in ('sales', 'finance', 'orders'):
            history_start = end-timedelta(days=89)
            done = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.stream_id == stream.id, Job.status == 'done')).all()
            missing = [history_start+timedelta(days=i) for i in range(90) if not coverage(done, history_start+timedelta(days=i), history_start+timedelta(days=i))]
            if account.provider == 'wb' and stream.kind in ('sales', 'orders'):
                # One request returns everything changed since dateFrom: load
                # from the oldest missing day to today, otherwise recheck the
                # last 31 days (returns and corrections arrive late).
                start = missing[0] if missing else end-timedelta(days=30)
            else:
                if missing: end = missing[-1]
                start = max(history_start, end-timedelta(days=30))
        if stream.kind == 'ads':
            # Statistics allow at most 31 days per request; corrections arrive late.
            start = end-timedelta(days=30)
        if stream.kind == 'funnel_days':
            end -= timedelta(days=1)
            start = end-timedelta(days=6)
        if account.provider == 'ym' and stream.kind in ('funnel','payments','ads','reviews','questions'):
            start = end-timedelta(days=29)
        elif stream.kind in ('reviews', 'questions'):
            # Answered reviews (questions): 90 days on the first load, then the last 30.
            loaded = db.scalar(select(Job.id).where(Job.tenant_id == tenant, Job.stream_id == stream.id, Job.status == 'done').limit(1))
            start = end-timedelta(days=30 if loaded else 89)
            if account.provider == 'wb' and loaded and answered_recently(db, stream, now()):
                first_checkpoint = {'unanswered_only': True}
        if stream.kind in ads_search.INTERVALS:
            start, end = ads_search.window(stream.kind, end)
        _, queued = enqueue(db, stream, start, end, first_checkpoint)
        if queued or stream.kind != 'funnel_days':
            stream.next_run_at = now()+timedelta(minutes=stream.interval_minutes)


def queue_finance_history(db, user, account_id, since, until):
    """One-off owner-requested history; never replace an active page/cooldown."""
    account = db.scalar(select(Account).where(Account.id == account_id, Account.tenant_id == user['tenant_id'], Account.provider == 'wb'))
    if not account: raise ValueError('Кабинет WB не найден')
    stream = db.scalar(select(Stream).where(Stream.tenant_id == user['tenant_id'], Stream.account_id == account.id,
                                            Stream.kind == 'finance').with_for_update())
    if not stream or since > until or (until-since).days > 365: raise ValueError('Проверьте поток и период истории')
    created = []
    cursor = since
    while cursor <= until:
        end = min(until, cursor+timedelta(days=30))
        existing = db.scalar(select(Job.id).where(Job.tenant_id == user['tenant_id'], Job.stream_id == stream.id,
            Job.since == cursor, Job.until == end, Job.status.in_((*ACTIVE, 'scheduled', 'done'))))
        if not existing:
            job = Job(tenant_id=user['tenant_id'], account_id=account.id, stream_id=stream.id, kind='finance',
                      since=cursor, until=end, status='scheduled', next_attempt_at=max(now(), instant(stream.next_request_at)) if stream.next_request_at else now())
            db.add(job);db.flush();created.append(job.id)
        cursor = end+timedelta(days=1)
    if created: log(db, user, 'marketplace.finance_history_queued', {'account_id':account.id, 'since':str(since), 'until':str(until), 'jobs':created})
    return created


def promote_scheduled_history(db):
    tenant = configured_tenant()
    if not tenant: return
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'finance', Job.status == 'scheduled').order_by(Job.since, Job.created_at)))
    for job in jobs:
        stream = db.scalar(select(Stream).where(Stream.tenant_id == tenant, Stream.id == job.stream_id).with_for_update(skip_locked=True))
        if not stream: continue
        busy = db.scalar(select(Job.id).where(Job.tenant_id == tenant, Job.stream_id == stream.id, Job.status.in_(ACTIVE)).limit(1))
        if busy: continue
        db.execute(update(Job).where(Job.id == job.id, Job.tenant_id == tenant, Job.status == 'scheduled').values(
            status='queued', next_attempt_at=max(instant(job.next_attempt_at), instant(stream.next_request_at)) if stream.next_request_at else job.next_attempt_at))
        db.flush()


def claim_job(engine, *, account_id=None):
    with Session(engine) as db:
        promote_scheduled_history(db); schedule(db); db.commit()
        current = now()
        query = select(Job).where(Job.status.in_(ACTIVE), Job.next_attempt_at <= current,
            or_(Job.lease_until.is_(None), Job.lease_until <= current))
        if account_id is not None: query = query.where(Job.account_id == account_id)
        query = query.order_by(Job.next_attempt_at, Job.created_at).limit(20)
        for job in db.scalars(query):
            account = db.scalar(select(Account).where(Account.id == job.account_id, Account.tenant_id == job.tenant_id))
            if not account or job.tenant_id != configured_tenant() or account.account_key != account_key(account.provider): continue
            if not stream_configured(account.provider, job.kind) or (account.provider, job.kind) not in CONTRACTS: continue
            if account.provider == 'ym' and job.kind in ('sales', 'finance', 'funnel', 'payments', 'ads'):
                # A basic Market account permits one report generation at a
                # time. Keep an existing report ahead of a new report job.
                peers = db.scalars(select(Job).where(Job.tenant_id == job.tenant_id, Job.account_id == account.id,
                    Job.id != job.id, Job.status.in_(ACTIVE), Job.kind.in_(('sales', 'finance', 'funnel', 'payments', 'ads')))).all()
                if any(peer.checkpoint.get('report_id') for peer in peers) and not job.checkpoint.get('report_id'): continue
            if account.provider == 'ozon' and job.kind == 'stocks' and not job.checkpoint.get('skus'):
                catalog = db.scalar(select(Job).where(Job.tenant_id == job.tenant_id, Job.account_id == account.id, Job.kind == 'catalog', Job.status == 'done').limit(1))
                skus = db.scalars(select(Offer.external_sku).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id).order_by(Offer.external_sku)).all()
                if not catalog or not skus:
                    job.next_attempt_at = current+timedelta(seconds=60)
                    job.error = 'Для полного запаса Ozon сначала загрузите весь каталог.'
                    db.commit(); continue
                job.checkpoint = {'skus': list(skus), 'offset': 0}
            token = str(uuid4())
            # CAS reservations fence concurrent processes on both SQLite and PG.
            # A job whose response is already stored makes no source request.
            fetched = bool(job.checkpoint.get('fetched'))
            if not fetched:
                reserved = db.execute(update(Account).where(Account.id == account.id, Account.tenant_id == job.tenant_id,
                    or_(Account.next_request_at.is_(None), Account.next_request_at <= current)).values(
                    next_request_at=current+timedelta(seconds=61 if account.provider == 'wb' else 1)).execution_options(synchronize_session=False))
                if not reserved.rowcount: db.rollback(); continue
            # The account reservation serializes the check and lease below.
            # A cron and the normal worker must not overlap source requests.
            busy = db.scalar(select(Job.id).where(Job.tenant_id == job.tenant_id,
                Job.account_id == account.id, Job.status == 'running', Job.lease_until > current).limit(1))
            stream = db.scalar(select(Stream).where(Stream.id == job.stream_id, Stream.tenant_id == job.tenant_id))
            if stream and job.kind == 'search_queries' and not stream.enabled:
                job.status, job.error = 'failed', 'Включите поток поисковых запросов в Синхронизациях.'
                job.lease_token = job.lease_until = None
                db.commit(); continue
            if busy or not stream or (not fetched and stream.next_request_at and instant(stream.next_request_at) > current):
                db.rollback(); continue
            if not fetched and account.provider == 'wb' and wb_peers(job.kind):
                # Streams of one WB category (sales and orders, reviews and
                # questions) share its cooldown.
                peer = db.scalar(select(func.max(Stream.next_request_at)).where(Stream.tenant_id == job.tenant_id,
                    Stream.account_id == account.id, Stream.kind.in_(wb_peers(job.kind))))
                if peer and instant(peer) > current:
                    db.rollback(); continue
            if job.kind == 'promo_items' and not job.checkpoint:
                checkpoint, next_run = promo_capture.prepare(db, stream, account, current)
                if checkpoint is None:
                    # No request was made. Release the account reservation.
                    db.execute(update(Account).where(Account.id == account.id).values(
                        next_request_at=account.next_request_at).execution_options(synchronize_session=False))
                    job.status, job.error, job.result = 'done', None, {'items': 0, 'skipped': True}
                    if stream.enabled:
                        stream.next_run_at = next_run
                    db.commit()
                    continue
                job.checkpoint = checkpoint
            changed = db.execute(update(Job).where(Job.id == job.id, Job.status.in_(ACTIVE), Job.next_attempt_at <= current,
                or_(Job.lease_until.is_(None), Job.lease_until <= current)).values(status='running', lease_token=token,
                lease_until=current+timedelta(seconds=180), attempts=Job.attempts+1).execution_options(synchronize_session=False))
            if not changed.rowcount: db.rollback(); continue
            if not fetched:
                stream.next_request_at = current + timedelta(seconds=request_pause(account.provider, job.kind))
            if job.kind in ads_search.INTERVALS and not job.checkpoint:
                from .ads_search_capture import prepare
                job.checkpoint = prepare(db, job)
            if job.kind == 'funnel_days' and not job.checkpoint:
                from .wb_funnel_days import prepare
                job.checkpoint = prepare(db, job, legacy.today())
                if not job.checkpoint['ids']:
                    db.execute(update(Account).where(Account.id == account.id).values(
                        next_request_at=account.next_request_at).execution_options(synchronize_session=False))
                    stream.next_request_at = None
            db.commit(); db.refresh(job)
            return {'id': job.id, 'tenant': job.tenant_id, 'provider': account.provider, 'kind': job.kind,
                    'since': job.since, 'until': job.until, 'checkpoint': job.checkpoint, 'token': token}
    return None


def upsert_offer(db, account, sku, article='', name='', barcodes=None, authoritative=False, product_id=None):
    if not sku or len(str(sku)) > 120: raise ResponseError('missing_sales_sku')
    product_id = str(product_id) if product_id else None
    offer = db.scalar(select(Offer).where(Offer.tenant_id == account.tenant_id, Offer.account_id == account.id, Offer.external_sku == str(sku)).with_for_update())
    if not offer:
        offer = Offer(tenant_id=account.tenant_id, account_id=account.id, external_sku=str(sku), article=article[:200],
                      name=name[:500], barcodes=barcodes or [], product_id=product_id)
        db.add(offer); db.flush()
    else:
        changes = {}
        if article and article[:200] != offer.article: changes['article'] = article[:200]
        if name and (authoritative or not offer.name) and name[:500] != offer.name: changes['name'] = name[:500]
        if barcodes is not None and barcodes != offer.barcodes: changes['barcodes'] = barcodes
        if product_id is not None and product_id != offer.product_id: changes['product_id'] = product_id
        if changes:
            changed = db.execute(update(Offer).where(Offer.id == offer.id, Offer.tenant_id == offer.tenant_id, Offer.version == offer.version).values(**changes, version=Offer.version+1).execution_options(synchronize_session=False))
            if not changed.rowcount: raise ResponseError('offer_version_conflict')
            db.refresh(offer)
    return offer


def normalized_sales(provider, rows, since, until):
    if provider == 'wb':
        unique = {}
        for raw in rows:
            key = (str(raw.get('saleID')), str(raw.get('nmId')), str(raw.get('barcode', '')))
            old = unique.get(key)
            if old is None or str(raw.get('lastChangeDate', '')) >= str(old.get('lastChangeDate', '')): unique[key] = raw
        for key, raw in unique.items():
            records = legacy.wb_rows([raw], since, until)
            for record in records: yield digest(key), record, raw
    else:
        unique = {str(raw.get('accrual_id')): raw for raw in rows}
        for identity, raw in unique.items():
            if identity in ('None', ''): raise ResponseError('missing_ozon_operation_id')
            for i, product in enumerate((raw.get('posting') or {}).get('products', [])):
                records = legacy.ozon_rows([{**raw, 'posting': {'products': [product]}}], since, until)
                for record in records: yield identity+':'+str(i), record, raw


def save_fact(db, job, source_id, sku, day, category, amount, quantity, raw, warehouse=None, *, kind=None, normalizer_version=''):
    fact_kind = kind or job.kind
    fingerprint = digest(raw)
    fact = db.scalar(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
        Fact.kind == fact_kind, Fact.source_id == source_id).with_for_update())
    values = dict(external_sku=sku, day=day, category=category, amount=amount, quantity=quantity,
                  raw=raw, warehouse=warehouse, payload_hash=fingerprint, job_id=job.id, normalizer_version=normalizer_version)
    if fact:
        # A parser correction changes a fact even when the vendor JSON is identical.
        if any(getattr(fact, key) != value for key, value in values.items() if key not in ('job_id','normalizer_version')): fact.revision += 1
        for key, value in values.items(): setattr(fact, key, value)
    else: db.add(Fact(tenant_id=job.tenant_id, account_id=job.account_id, kind=fact_kind, source_id=source_id, **values))


def finish_capture(db, job, account):
    stream = db.scalar(select(Stream).where(Stream.id == job.stream_id, Stream.tenant_id == job.tenant_id))
    rows = []
    if job.kind != 'promo_items':
        for payload in db.scalars(select(Page.payload).where(Page.tenant_id == job.tenant_id, Page.job_id == job.id).order_by(Page.number)):
            rows.extend(payload)
            if len(rows) > 1_000_000: raise ResponseError('report_size_limit')
    if job.kind == 'promo_items':
        promo_capture.publish(db, account, stream, job)
    elif account.provider == 'ym':
        from .yandex_market import capture
        capture(db, job, account, rows)
    elif job.kind in ads_search.INTERVALS:
        from .ads_search_capture import capture
        capture(db, job, rows)
    elif job.kind == 'orders':
        from .marketplace_orders import capture
        capture(db, job, account, rows)
    elif job.kind == 'sales':
        # No page becomes visible until the complete window passes validation.
        report = legacy.build_report(account.provider, rows, job.since, job.until)
        records = list(normalized_sales(account.provider, rows, job.since, job.until))
        if account.provider == 'ozon':
            identities = {identity for identity, _, _ in records}
            for previous in db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'sales', Fact.day >= job.since, Fact.day <= job.until)):
                if previous.source_id not in identities: db.delete(previous)
        for identity, record, raw in records:
            upsert_offer(db, account, record['sku'], record['article'], record['name'])
            sign = -1 if record['kind'] == 'return' else 1
            save_fact(db, job, identity, record['sku'], date.fromisoformat(record['day']), record['kind'],
                record['amount']*sign, record['quantity']*sign, raw)
        job.result = {'report': report, 'operations': report['operation_count']}
        if records:
            exception_task(db, job.tenant_id, 'marketplace_costs', account.id,
                f'Подтвердить себестоимость, расходы и сверку выручки {account.label}', 'finance')
    elif job.kind == 'catalog':
        for raw in rows:
            if account.provider == 'wb':
                upsert_offer(db, account, raw.get('nmID'), str(raw.get('vendorCode') or ''), str(raw.get('title') or ''),
                    sorted({str(code) for size in raw.get('sizes', []) for code in size.get('skus', [])}), authoritative=True)
            elif content_row(raw): continue  # Ozon card content, read by the content audit
            else:
                identities = {str(raw['sku'])} if raw.get('sku') else set()
                identities.update(str(source['sku']) for source in raw.get('sources', []) if source.get('sku'))
                if not identities: raise ResponseError('missing_sales_sku')
                for sku in identities:
                    upsert_offer(db, account, sku, str(raw.get('offer_id') or ''), str(raw.get('name') or ''),
                                 raw.get('barcodes', []), authoritative=True, product_id=raw.get('id') or raw.get('product_id'))
        from .assortment import import_assortment
        mapping = import_assortment(db, job.tenant_id)
        job.result = {'cards': len(rows), 'assortment': mapping}
    elif job.kind == 'stocks':
        # A successful full snapshot supersedes the active stock, never failed pages.
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'stocks'))
        seen = set()
        for raw in rows:
            if account.provider == 'wb':
                sku, size, warehouse = str(raw.get('nmId') or ''), str(raw.get('chrtId') or ''), str(raw.get('warehouseId') or '')
                categories = ('quantity', 'inWayToClient', 'inWayFromClient')
            else:
                sku, size, warehouse = str(raw.get('sku') or ''), 'fbo', str(raw.get('warehouse_id') or '')
                categories = tuple(key for key in raw if key.endswith('_stock_count') or key.startswith(('inbound_', 'outbound_')) or key == 'stock_not_being_sold')
                if 'available_stock_count' not in raw: raise ResponseError('missing_stock_quantity')
            if not sku or not size or not warehouse: raise ResponseError('invalid_stock_identity')
            key = (sku, size, warehouse)
            if key in seen: raise ResponseError('duplicate_stock_row')
            seen.add(key); upsert_offer(db, account, sku)
            for category in categories:
                quantity = raw.get(category)
                if quantity is None: continue
                if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0: raise ResponseError('invalid_stock_quantity')
                save_fact(db, job, digest([*key, category]), sku, legacy.today(), category, None, quantity, raw, str(raw.get('warehouseName') or raw.get('warehouse_name') or warehouse))
        job.result = {'rows': len(rows), 'batch_attribution': 'unknown'}
    elif job.kind == 'finance':
        for raw in rows:
            identity = raw.get('rrdId') if account.provider == 'wb' else raw.get('accrual_id')
            if identity in (None, ''): raise ResponseError('missing_finance_identity')
            # Preserve every operation and its source dates. Classification and
            # financial reconciliation are an explicit financier action.
            day = str(raw.get('rrDate') or raw.get('date') or raw.get('saleDt') or '')[:10]
            try: parsed = date.fromisoformat(day)
            except ValueError: raise ResponseError('invalid_finance_date') from None
            sku = str(raw.get('nmId') or '')
            save_fact(db, job, str(identity), sku, parsed, 'unclassified', None, None, raw)
        job.result = {'operations': len(rows), 'classification': 'required'}
        if rows: exception_task(db, job.tenant_id, 'marketplace_finance', account.id,
            f'Проверить финансовые операции {account.label} и подтвердить затраты периода', 'finance')
    elif job.kind == 'reviews':
        capture_reviews(db, job, account, rows)
    elif job.kind == 'questions':
        capture_questions(db, job, account, rows)
    elif job.kind == 'ads':
        capture_ads(db, job, account, rows)
    elif job.kind == 'funnel':
        capture_funnel(db, job, account, rows)
    elif job.kind == 'funnel_days':
        from .wb_funnel_days import capture
        capture(db, job, rows)
    elif job.kind == 'promos':
        # A snapshot of the promo calendar: one fact per promo.
        if account.provider == 'ozon':
            from .marketplace_ozon_promos import normalize
            rows = list(normalize(rows))
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'promos'))
        db.flush()
        for raw in rows:
            if not isinstance(raw.get('id'), int): raise ResponseError('invalid_promo')
            try: day = date.fromisoformat(str(raw.get('startDateTime'))[:10])
            except ValueError: raise ResponseError('invalid_promo_date') from None
            save_fact(db, job, str(raw['id']), '', day, str(raw.get('type') or ''), None, raw.get('inPromoActionTotal'), raw)
        job.result = {'promos': len(rows)}
        if rows:
            items_stream = db.scalar(select(Stream).where(Stream.tenant_id == job.tenant_id, Stream.account_id == account.id,
                                                         Stream.kind == 'promo_items', Stream.enabled.is_(True)))
            if items_stream and (account.provider != 'wb' or not items_stream.next_request_at):
                items_stream.next_run_at = now()
    elif job.kind == 'prices':
        capture_prices(db, job, account, rows)
    if job.kind in ('payments', 'funnel_days'):
        log(db, {'tenant_id': job.tenant_id, 'id': 'system:marketplace-sync'}, 'marketplace.capture_applied',
            {'job_id': job.id, 'account_id': account.id, 'kind': job.kind, 'since': str(job.since), 'until': str(job.until),
             'facts': job.result.get('operations', job.result.get('days', 0))})
    if job.kind in ('stocks', 'prices'):
        from .marketplace_analytics import save_snapshot
        save_snapshot(db, job)
    # Order history counts marketplace units without changing catalog workflows.
    if job.kind not in ('orders', 'promo_items', 'funnel_days'):
        for offer in db.scalars(select(Offer).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id, Offer.sku_id.is_(None))):
            exception_task(db, job.tenant_id, 'marketplace_mapping', offer.id,
                f'Связать товар {account.provider.upper()}: {offer.name or offer.article or offer.external_sku}', 'product_manager')
    job.status, job.error, job.lease_token, job.lease_until = 'done', None, None, None
    db.flush()
    if job.kind in ('stocks', 'sales'):
        indicators = stock_indicators(db, job.tenant_id, [account.id])
        for (_, sku), indicator in indicators.items():
            ref = account.id+':'+sku
            # Stock-out tasks come from automation rule S2 (one per product and
            # marketplace); this only closes tasks raised by earlier versions.
            if indicator['risk'] != 'depleted':
                resolve_task(db, job.tenant_id, 'marketplace_stockout', ref)
    if job.kind == 'promo_items':
        stream.error, stream.error_since = None, None
    elif job.result.get('coverage_scope') == 'partial':
        if job.result.get('available_reports'): stream.last_success_at = now()
        stream.error = 'Часть отчётов Яндекс Маркета недоступна (NO_DATA). Показана только полученная часть; период не подтверждён полностью.'
        stream.error_since = stream.error_since or now()
        if stream.enabled:
            stream.next_run_at = now()+timedelta(days=1)
    else: stream.last_success_at, stream.error, stream.error_since = now(), None, None
    if stream.enabled and account.provider != 'ym' and job.kind in ('sales', 'finance', 'orders'):
        done = db.scalars(select(Job).where(Job.tenant_id == job.tenant_id, Job.stream_id == job.stream_id, Job.status == 'done')).all()
        end = legacy.today()
        if not coverage(done, end-timedelta(days=89), end): stream.next_run_at = now()
    resolve_task(db, job.tenant_id, 'marketplace_sync', stream.id)
    emit(db, job.tenant_id, 'marketplace.captured', {'job_id': job.id, 'kind': job.kind, 'account_id': account.id})


def money_value(value):
    try: return Decimal(str(value))
    except Exception: raise ResponseError('invalid_price') from None


def capture_prices(db, job, account, rows):
    """Current prices as a snapshot: one fact per offer, replaced on each load.

    WB: price before the seller's discount and after it. Ozon rows carry the
    seller article only, so they attach to every Ozon offer with that article."""
    db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'prices'))
    articles = defaultdict(list)
    if account.provider == 'ozon':
        for offer in db.scalars(select(Offer).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id)):
            if offer.article: articles[offer.article].append(offer.external_sku)
    saved = set()
    for raw in rows:
        if account.provider == 'wb':
            sku, sizes = str(raw.get('nmID') or ''), raw.get('sizes') or []
            if not sku or not sizes: raise ResponseError('invalid_price_row')
            externals, amount = [sku], money_value(sizes[0].get('discountedPrice'))
        else:
            price = raw.get('price') or {}
            article = str(raw.get('offer_id') or '')
            if not article or 'price' not in price: raise ResponseError('invalid_price_row')
            externals = articles.get(article) or ['product:'+str(raw.get('product_id') or article)]
            amount = money_value(price.get('marketing_seller_price') or price.get('price'))
        for external in externals:
            if external in saved: continue
            saved.add(external)
            save_fact(db, job, external, external, legacy.today(), 'price', amount, None, raw)
    job.result = {'prices': len(saved)}


def feedback_snapshot(raw):
    from .marketplace_reply_rules import first_name
    value = {key: value for key, value in raw.items() if key != 'userName'}
    if name := first_name(raw.get('userName')):
        value['buyer_first_name'] = name
    return value


def capture_reviews(db, job, account, rows):
    """Store feedbacks as facts (rating history) and as reviews to answer.

    Only the buyer's first name may be retained for local replies. Food-safety words escalate a review.
    WB marks feedbacks that wait for the seller with state 'none'; others
    are published as is and need no answer.
    """
    if account.provider == 'ozon':
        from .marketplace_ozon_reviews import normalize
        rows = list(normalize(rows))
    from ..workspace_models import Review
    from .buyer_conversations import SAFETY
    from datetime import datetime as moment
    channel = {'wb': 'WB', 'ozon': 'Ozon'}[account.provider]
    linked = {o.external_sku: o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == job.tenant_id, Offer.account_id == account.id))}
    seen = set()
    for raw in rows:
        identity, rating = raw.get('id'), raw.get('productValuation')
        if not identity or isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5: raise ResponseError('invalid_review')
        if identity in seen: continue
        seen.add(identity)
        try: created = moment.fromisoformat(str(raw.get('createdDate')).replace('Z', '+00:00'))
        except ValueError: raise ResponseError('invalid_review_date') from None
        raw = feedback_snapshot(raw)
        sku = str((raw.get('productDetails') or {}).get('nmId') or '')
        save_fact(db, job, str(identity), sku, created.date(), 'review', None, rating, raw)
        text = '\n'.join(part for part in (raw.get('text') or '', 'Достоинства: '+raw['pros'] if raw.get('pros') else '', 'Недостатки: '+raw['cons'] if raw.get('cons') else '') if part)[:4000] or 'Без текста'
        answered = bool((raw.get('answer') or {}).get('text'))
        waiting = raw.get('state') in (None, 'none')
        unsafe = any(word in text.casefold() for word in SAFETY)
        review = db.scalar(select(Review).where(Review.tenant_id == job.tenant_id, Review.channel == channel, Review.source_id == str(identity)))
        if review is None:
            review = Review(tenant_id=job.tenant_id, channel=channel, source_id=str(identity), sku_id=linked.get(sku) or '', text=text, rating=rating,
                            safety_flag=unsafe, status='answered' if answered else 'escalated' if unsafe else 'new' if waiting else 'published')
            db.add(review); db.flush()
            if rating < 4 and not answered and waiting: emit(db, job.tenant_id, 'review.negative_received', {'review_id': review.id, 'safety_flag': unsafe})
        else:
            review.text, review.rating, review.safety_flag = text, rating, review.safety_flag or unsafe
            review.sku_id = linked.get(sku) or review.sku_id
            if answered and review.status not in ('answered', 'published', 'closed'): review.status = 'answered'
            elif not waiting and review.status == 'new': review.status = 'published'
    job.result = {'reviews': len(seen)}


def capture_funnel(db, job, account, rows):
    """A snapshot of the WB funnel: one fact per card for the last full week."""
    if account.provider == 'ozon':
        from .marketplace_ozon_funnel import normalize
        rows = list(normalize(rows, job.until))
    week_end = job.until-timedelta(days=1)
    scope = (Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'funnel')
    bucket = week_end + timedelta(days=6-week_end.weekday())
    if account.provider == 'wb':
        # The upstream request is rolling. Keep its actual end date, but retain
        # only the newest successful observation for each calendar week.
        scope += (Fact.day.between(bucket-timedelta(days=6), bucket),)
        newer_empty = select(Job.id).where(Job.tenant_id == job.tenant_id, Job.account_id == account.id,
            Job.kind == 'funnel', Job.status == 'done', Job.until > job.until,
            Job.until <= bucket+timedelta(days=1), Job.result['products'].as_integer() == 0,
            Job.result['superseded'].as_boolean().is_not(True))
        if db.scalar(select(Fact.id).where(*scope, Fact.day > week_end).limit(1)) or db.scalar(newer_empty.limit(1)):
            job.result = {'products': 0, 'superseded': True}
            return
    db.execute(delete(Fact).where(*scope))
    db.flush()
    seen = set()
    for raw in rows:
        product, statistic = raw.get('product') or {}, raw.get('statistic') or {}
        nm = product.get('nmId')
        if not nm or not isinstance(statistic, dict): raise ResponseError('invalid_funnel_row')
        if nm in seen: continue
        seen.add(nm)
        selected, past = statistic.get('selected') or {}, statistic.get('past') or {}
        keep = lambda p: {k: v for k, v in p.items() if k != 'wbClub'}
        upsert_offer(db, account, nm, str(product.get('vendorCode') or ''), str(product.get('title') or ''))
        key = f'{nm}:{bucket}' if account.provider == 'wb' else str(nm)
        save_fact(db, job, key, str(nm), week_end, 'week', Decimal(str(selected.get('orderSum') or 0)), selected.get('orderCount') or 0,
                  {'product': {k: product.get(k) for k in ('nmId', 'title', 'vendorCode', 'productRating', 'feedbackRating', 'stocks')},
                   'selected': keep(selected), 'past': keep(past)})
    job.result = {'products': len(seen)}


def capture_ads(db, job, account, rows):
    """Ad spend by campaign, day and product (all placements summed).

    amount is the spend, quantity the orders from ads; the window is replaced
    as a whole, so a corrected day does not keep stale numbers."""
    totals = {}
    for campaign in rows:
        advert = campaign.get('advertId')
        if not isinstance(advert, int): raise ResponseError('invalid_ad_campaign')
        for day in campaign.get('days') or []:
            try: when = date.fromisoformat(str(day.get('date'))[:10])
            except ValueError: raise ResponseError('invalid_ad_date') from None
            if not job.since <= when <= job.until: continue
            for app in day.get('apps') or []:
                for nm in app.get('nms') or []:
                    if not nm.get('nmId'): continue
                    t = totals.setdefault((advert, when, str(nm['nmId'])), {'advertId': advert, 'name': nm.get('name') or '', 'sum': Decimal(0),
                                          'views': 0, 'clicks': 0, 'atbs': 0, 'orders': 0, 'shks': 0, 'sum_price': Decimal(0)})
                    for key in ('views', 'clicks', 'atbs', 'orders', 'shks'): t[key] += int(nm.get(key) or 0)
                    for key in ('sum', 'sum_price'): t[key] += Decimal(str(nm.get(key) or 0))
    db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'ads',
                                  Fact.day >= job.since, Fact.day <= job.until))
    db.flush()
    for (advert, when, nm), t in totals.items():
        upsert_offer(db, account, nm)
        raw = {**t, 'sum': str(t['sum']), 'sum_price': str(t['sum_price'])}
        save_fact(db, job, f'{advert}:{when}:{nm}', nm, when, str(advert), t['sum'], t['orders'], raw)
    job.result = {'campaigns': len(rows), 'rows': len(totals), 'spend': str(sum((t['sum'] for t in totals.values()), Decimal(0)))}


def capture_questions(db, job, account, rows):
    """Store buyer questions as facts: category 'waiting' until answered.

    Every load reads all unanswered questions first, so a stored waiting
    question that is no longer among them was answered (or removed) on WB.
    """
    if account.provider == 'ozon':
        from .marketplace_ozon_questions import normalize
        rows = list(normalize(rows))
    from datetime import datetime as moment
    seen, waiting = set(), set()
    for raw in rows:
        identity = raw.get('id')
        if not identity or not isinstance(raw.get('text'), str): raise ResponseError('invalid_question')
        if identity in seen: continue
        seen.add(identity)
        try: created = moment.fromisoformat(str(raw.get('createdDate')).replace('Z', '+00:00'))
        except ValueError: raise ResponseError('invalid_question_date') from None
        raw = feedback_snapshot(raw)
        answered = bool((raw.get('answer') or {}).get('text'))
        closed = raw.get('state') == 'processed'
        if not answered and not closed: waiting.add(str(identity))
        sku = str((raw.get('productDetails') or {}).get('nmId') or '')
        save_fact(db, job, str(identity), sku, created.date(), 'answered' if answered else 'closed' if closed else 'waiting', None, None, raw)
    # WB returns the complete unanswered queue. Ozon returns a dated window:
    # an older question absent from that window has no confirmed new status.
    if account.provider == 'wb':
        for fact in db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'questions', Fact.category == 'waiting')):
            if fact.source_id not in waiting: fact.category = 'closed'
    job.result = {'questions': len(seen), 'waiting': len(waiting)}


async def process_one(engine, lease):
    from ..connectors.http import capture_pacing
    pacing = {}
    try:
        if lease['provider'] == 'wb' and lease['kind'] == 'sales' and (legacy.today()-lease['since']).days >= 90:
            raise ResponseError('wb_history_limit')
        if lease['kind'] == 'ozon_ads_products' and not lease['checkpoint'].get('fetched') and lease['since'] < legacy.today()-timedelta(days=1):
            raise ResponseError('ozon_ads_products_recent_only')
        if lease['checkpoint'].get('fetched'): rows, checkpoint, done = None, lease['checkpoint'], True
        else:
            with capture_pacing() as pacing:
                rows, checkpoint, done = await fetch_page(lease['provider'], lease['kind'], lease['since'], lease['until'], lease['checkpoint'])
        with Session(engine) as db:
            job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']).with_for_update())
            if not job: return False
            # Force a write fence on SQLite as well as a PG row lock before using
            # any response from a potentially expired worker.
            if not db.execute(update(Job).where(Job.id == job.id, Job.lease_token == lease['token']).values(updated_at=now())).rowcount: return False
            calendar_read = rows is not None and lease['provider'] == 'wb' and job.kind in ('promos', 'promo_items')
            if calendar_read or pacing.get('wait_seconds'):
                quota_stream = db.scalar(select(Stream).where(Stream.id == job.stream_id, Stream.tenant_id == job.tenant_id))
                cooldown = max(pacing.get('wait_seconds', 0), request_interval('wb', job.kind) if calendar_read else 0)
                quota_stream.next_request_at = max(instant(quota_stream.next_request_at) if quota_stream.next_request_at else now(),
                    now()+timedelta(seconds=cooldown))
            if rows is not None:
                if job.pages >= (10000 if job.kind == 'promo_items' else 2000): raise ResponseError('pagination_limit_exceeded')
                if not done and checkpoint == job.checkpoint: raise ResponseError('pagination_cursor_did_not_advance')
                if not done:
                    previous = select(Page.next_cursor).where(Page.job_id == job.id, Page.tenant_id == job.tenant_id)
                    if job.kind == 'promo_items':
                        if checkpoint.get('last_id') and db.scalar(previous.where(
                                Page.next_cursor['last_id'].as_string() == checkpoint['last_id']).limit(1)):
                            raise ResponseError('pagination_cursor_did_not_advance')
                    elif any(value == checkpoint for value in db.scalars(previous)):
                        raise ResponseError('pagination_cursor_did_not_advance')
                db.add(Page(tenant_id=job.tenant_id, job_id=job.id, number=job.pages+1, request_cursor=job.checkpoint,
                    next_cursor=checkpoint, payload=rows, payload_hash=digest(rows)))
                # A saved page is progress: backoff and the attempt cap count
                # consecutive failures only, so a long load is not penalised.
                job.pages += 1; job.checkpoint = checkpoint; job.error = None; job.attempts = 0; db.flush()
            if done:
                if rows is not None:
                    # Store the complete response first: if processing fails it
                    # is retried from the saved pages without a new request.
                    job.checkpoint = {**checkpoint, 'fetched': True}
                    if job.kind == 'promo_items':
                        job.checkpoint = {**job.checkpoint, 'captured_at': now().isoformat()}
                    db.commit()
                    job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']).with_for_update())
                    if not job: return False
                account = db.scalar(select(Account).where(Account.id == job.account_id, Account.tenant_id == job.tenant_id).with_for_update())
                finish_capture(db, job, account)
            else:
                job.status, job.lease_token, job.lease_until = 'queued', None, None
                stream = db.scalar(select(Stream).where(Stream.id == job.stream_id, Stream.tenant_id == job.tenant_id))
                stream.error = None
                stream.error_since = None
                job.next_attempt_at = max(now(), instant(stream.next_request_at))
            db.commit()
        return True
    except Exception as error:
        if not isinstance(error, (RateLimitError, CapabilityError)):
            log_worker_failure(error)
        with Session(engine) as db:
            job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant'], Job.lease_token == lease['token']).with_for_update())
            if not job: return False
            # A stored response stays with the job, so a manual retry after a
            # fix reprocesses it without spending another source request.
            terminal = isinstance(error, ResponseError) or (isinstance(error, ConnectorError) and error.status in (401,403,404))
            job.status = 'failed' if terminal or job.attempts >= 100 else 'retry'
            delay = 86400 if isinstance(error, ConnectorError) and error.status in (401,403,404) else getattr(error, 'retry_after', min(3600, 30*2**min(job.attempts, 7)))
            job.error = legacy.error_message(error) if not isinstance(error, ResponseError) else f'Ответ источника не прошёл проверку ({error.code}). Прежние данные сохранены.'
            if isinstance(error, CapabilityError): job.error = error.message
            new_source_errors = {
                'wb_jam_required': ads_search.SEARCH_UNAVAILABLE,
                'wb_ads_seed_required': 'Сначала загрузите статистику кампаний WB в потоке «Реклама».',
                'ozon_ads_campaigns_required': 'Сначала загрузите «Кампании Ozon Performance».',
                'ozon_ads_products_recent_only': 'Ozon отдаёт статистику по SKU за вчера и сегодня. Запросите актуальные даты.',
            }
            if isinstance(error, ConnectorError) and error.code in new_source_errors:
                job.error = new_source_errors[error.code]
            yandex_errors = {
                'yandex_report_no_data': 'Яндекс Маркет не предоставил данные отчёта за этот период (NO_DATA). Проверьте месяц реализации и готовность отчёта в кабинете. Прежние данные сохранены.',
                'yandex_business_id_missing': 'Укажите YANDEX_BUSINESS_ID из списка магазинов Яндекс Маркета.',
                'yandex_campaign_api_unavailable': 'Яндекс Маркет отключил доступ API к одному из выбранных магазинов.',
                'yandex_report_generation_failed': 'Яндекс Маркет не сформировал отчёт. Проверьте период и доступность отчёта в кабинете.',
                'yandex_report_sheets_missing': 'Структура отчёта Яндекс Маркета изменилась: ожидаемые листы отсутствуют. Прежние данные сохранены.',
                'invalid_yandex_indicator_period': 'Формат недели или месяца в отчёте Яндекс Маркета не распознан. Дневные значения не восстановлены; прежние данные сохранены.',
                'yandex_scope_missing': 'Токен Яндекс Маркета не имеет права чтения этого источника. Проверьте доступы к продвижению, финансовой отчётности или общению с покупателями.',
            }
            if isinstance(error, ConnectorError) and error.code in yandex_errors: job.error = yandex_errors[error.code]
            job.result = {**(job.result or {}), 'failure_kind': (
                'rate_limit' if isinstance(error, RateLimitError) else
                'capability' if isinstance(error, CapabilityError) else
                'auth' if isinstance(error, ConnectorError) and error.status in (401, 403) else
                'terminal' if terminal else 'transient')}
            job.next_attempt_at = now()+timedelta(seconds=delay)
            job.lease_token = job.lease_until = None
            stream = db.scalar(select(Stream).where(Stream.id == job.stream_id, Stream.tenant_id == job.tenant_id))
            if lease['provider'] == 'wb' and job.kind in ('promos', 'promo_items') and not lease['checkpoint'].get('fetched'):
                deadline = now() + timedelta(seconds=request_interval('wb', job.kind))
                stream.next_request_at = max(deadline, instant(stream.next_request_at) or deadline)
            # A request limit only paces a stream that already has data: the job
            # keeps the message, the stream is not reported as broken. Before a
            # first success the screens still explain why nothing is shown.
            if not isinstance(error, RateLimitError) or not stream.last_success_at: stream.error = job.error
            if not isinstance(error, RateLimitError) and stream.error_since is None: stream.error_since = now()
            job.next_attempt_at = max(instant(job.next_attempt_at), instant(stream.next_request_at)) if stream.next_request_at else job.next_attempt_at
            if terminal: stream.next_run_at = job.next_attempt_at
            if isinstance(error, ConnectorError) and error.code == 'wb_jam_required':
                stream.next_request_at = job.next_attempt_at
            if isinstance(error, CapabilityError):
                if stream.enabled: stream.version += 1
                stream.enabled, stream.next_run_at = False, None
            if isinstance(error, RateLimitError):
                stream.next_request_at = job.next_attempt_at
                # WB counts limits per API category (ads, feedbacks, statistics…):
                # a 429 holds this stream and the others of its category. Ozon
                # holds the whole account.
                if lease['provider'] == 'wb' and wb_peers(job.kind):
                    db.execute(update(Stream).where(Stream.tenant_id == job.tenant_id, Stream.account_id == job.account_id,
                        Stream.kind.in_(wb_peers(job.kind)), or_(Stream.next_request_at.is_(None), Stream.next_request_at < job.next_attempt_at))
                        .values(next_request_at=job.next_attempt_at).execution_options(synchronize_session=False))
                if lease['provider'] != 'wb':
                    db.execute(update(Account).where(Account.id == job.account_id, Account.tenant_id == job.tenant_id).values(next_request_at=job.next_attempt_at))
            # Final refusals need a person at once. Other failures wait six
            # hours, request limits create no task, capability issues group.
            from .sync_noise import record_failure
            record_failure(db, stream, job, lease['provider'], now())
            db.commit()
        # None: deferred by the source's request limit, not a failure.
        return None if isinstance(error, (RateLimitError, CapabilityError)) else False


def tick(engine):
    try:
        return _tick(engine)
    except Exception as error:
        log_worker_failure(error)
        raise


def _tick(engine):
    lease = claim_job(engine)
    if not lease: return {'processed': 0}
    succeeded = asyncio.run(process_one(engine, lease))
    if succeeded is False:
        # A source outage the job retries by itself (Ozon answers 500 now and
        # then) is not a worker failure: same threshold as the admin task.
        with Session(engine) as db:
            job = db.scalar(select(Job).where(Job.id == lease['id'], Job.tenant_id == lease['tenant']))
            if job and job.status == 'retry' and job.attempts < 3:
                return {'processed': 1, 'failed': 0, 'deferred': 0, 'retried': 1}
    return {'processed': 1, 'failed': int(succeeded is False), 'deferred': int(succeeded is None)}


def coverage(jobs, since, until, *, allow_report_only=False):
    def complete(row):
        scope = (getattr(row, 'result', None) or {}).get('coverage_scope')
        if scope == 'partial': return False
        scoped = scope == 'report_only'
        if row.status == 'imported':
            return allow_report_only and scoped
        return row.status == 'done' and (allow_report_only or not scoped)
    intervals = sorted((max(row.since, since), min(row.until, until)) for row in jobs
                       if complete(row) and row.since <= until and row.until >= since)
    cursor = since
    for left, right in intervals:
        if left > cursor: return False
        cursor = max(cursor, right+timedelta(days=1))
    return cursor > until


def stock_indicators(db, tenant, account_ids):
    """Observed-sales coverage estimate, never a forecast of unconstrained demand.

    Source stock statuses overlap: only the provider's available field counts.
    Lack of source/period coverage and stale snapshots explicitly block a risk.
    """
    end = legacy.today()-timedelta(days=1); start = end-timedelta(days=27)
    stock = db.execute(select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity), func.min(Fact.updated_at)).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(account_ids), Fact.kind == 'stocks',
        Fact.category.in_(('quantity', 'available_stock_count'))).group_by(Fact.account_id, Fact.external_sku)).all()
    jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(account_ids), Job.kind == 'sales',
        Job.status == 'done', Job.since <= end, Job.until >= start)).all()
    complete = {account: coverage([job for job in jobs if job.account_id == account], start, end) for account in account_ids}
    sales = {(account, sku): units for account, sku, units in db.execute(select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity)).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(account_ids), Fact.kind == 'sales', Fact.category == 'sale',
        Fact.day >= start, Fact.day <= end).group_by(Fact.account_id, Fact.external_sku))}
    output = {}
    for account, sku, available, observed_at in stock:
        fresh = (now()-instant(observed_at)).total_seconds() <= 7200
        units = sales.get((account, sku), 0)
        daily = Decimal(units)/28 if complete.get(account) else None
        days = Decimal(available)/daily if daily and daily > 0 and fresh else None
        limitation = 'Недостаточно полных исходных продаж за последние 28 закрытых дней.' if daily is None else 'Снимок запасов старше двух часов.' if not fresh else 'Продаж за период нет; покрытие не определяется.' if not units else 'Оценка по фактическим продажам; дни дефицита и срок поставки не подтверждены.'
        output[(account, sku)] = {'available': available, 'daily_sales': format(daily, '.2f') if daily is not None else None,
            'coverage_days': format(days, '.1f') if days is not None else None, 'since': str(start), 'until': str(end),
            'risk': 'depleted' if fresh and daily and daily > 0 and available == 0 else 'unknown',
            'status': 'estimate' if days is not None else 'unavailable', 'limitation': limitation}
    return output


def stock_report(db, tenant, account_id=None, q='', offset=0, limit=25, status='available'):
    query = select(Fact, Offer, Account).join(Account, (Account.id == Fact.account_id)&(Account.tenant_id == Fact.tenant_id)).outerjoin(
        Offer, (Offer.account_id == Fact.account_id)&(Offer.tenant_id == Fact.tenant_id)&(Offer.external_sku == Fact.external_sku)).where(Fact.tenant_id == tenant, Fact.kind == 'stocks')
    if account_id: query = query.where(Fact.account_id == account_id)
    if status == 'available': query = query.where(Fact.category.in_(('quantity', 'available_stock_count')))
    elif status != 'all': query = query.where(Fact.category == status)
    if q: query = query.where(or_(Offer.name.ilike('%'+q+'%'), Offer.article.ilike('%'+q+'%'), Fact.external_sku.ilike('%'+q+'%')))
    rows = db.execute(query.order_by(Account.provider, Fact.external_sku, Fact.warehouse, Fact.category).offset(offset).limit(limit+1)).all()
    indicators = stock_indicators(db, tenant, {account.id for _, _, account in rows})
    return {'items': [{'id': fact.id, 'provider': account.provider, 'account': account.label, 'external_sku': fact.external_sku,
        'name': offer.name if offer else '', 'sku_id': offer.sku_id if offer else None, 'warehouse': fact.warehouse, 'status': fact.category,
        'quantity': fact.quantity, 'observed_at': fact.updated_at, 'source_id': fact.source_id, 'job_id': fact.job_id,
        'lot_id': None, 'expiry': None, 'coverage': indicators.get((account.id, fact.external_sku))} for fact, offer, account in rows[:limit]], 'has_more': len(rows)>limit,
        'batch_attribution': 'Связь с партиями и сроки годности источник не подтверждает.'}


def profit_report(db, tenant, since, until, account_id=None):
    accounts = db.scalars(select(Account).where(Account.tenant_id == tenant, *([Account.id == account_id] if account_id else []))).all()
    account_ids = {account.id for account in accounts}
    facts = db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.day >= since, Fact.day <= until, Fact.account_id.in_(account_ids))).all()
    jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'sales', Job.status == 'done', Job.account_id.in_(account_ids), Job.since <= until, Job.until >= since)).all()
    offers = { (row.account_id, row.external_sku): row for row in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id.in_(account_ids))) }
    products = {row.id: row for row in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    from .offer_units import confirmed_factor, add_known
    items = {}; revenue = Decimal(0); gaps = []
    for fact in facts:
        offer = offers.get((fact.account_id, fact.external_sku))
        sku_id = offer.sku_id if offer else None
        key = sku_id or fact.account_id+':'+fact.external_sku
        item = items.setdefault(key, {'key': key, 'sku_id': sku_id, 'name': products[sku_id].name if sku_id in products else offer.name if offer else fact.external_sku,
            'revenue': Decimal(0), 'expenses': Decimal(0), 'units': 0, 'offer_units': 0,
            'units_basis': 'internal_product_units' if sku_id else 'marketplace_offer_units', 'mapping_confirmed': bool(sku_id)})
        item['revenue'] += fact.amount; revenue += fact.amount
        factor = confirmed_factor(offer)
        item['offer_units'] = add_known(item['offer_units'], fact.quantity)
        item['units'] = add_known(item['units'], fact.quantity*factor if sku_id and factor is not None and fact.quantity is not None else None if sku_id else fact.quantity)
        item['unit_basis_known'] = item.get('unit_basis_known', True) and (not sku_id or factor is not None)
    for account in accounts:
        if not coverage([job for job in jobs if job.account_id == account.id], since, until):
            gaps.append({'kind': 'sales', 'account': account.label, 'message': 'Продажи не покрывают весь выбранный период.'})
    if not accounts: gaps.append({'kind': 'accounts', 'message': 'Кабинеты ещё не подключены.'})
    if any(not item['mapping_confirmed'] for item in items.values()): gaps.append({'kind': 'mapping', 'message': 'Часть предложений не связана с внутренними товарами.'})
    imports = db.scalars(select(ExpenseImport).where(ExpenseImport.tenant_id == tenant, ExpenseImport.status == 'confirmed', ExpenseImport.since <= until, ExpenseImport.until >= since)).all()
    amounts = defaultdict(lambda: Decimal(0)); evidence = []; unallocated = Decimal(0)
    components = {account.id: set() for account in accounts}; organizational = set()
    for batch in imports:
        payload = batch.payload
        evidence.append({'id': batch.id, 'source': batch.source_note, 'confirmed_by': batch.confirmed_by, 'confirmed_at': batch.confirmed_at, 'version': batch.version})
        if batch.since <= since and batch.until >= until:
            target = components.get(payload.get('account_id')) if payload.get('account_id') else organizational
            if target is not None: target.update(payload.get('complete_components', []))
        for row in payload['rows']:
            if not str(since) <= row['day'] <= str(until): continue
            if account_id and payload.get('account_id') != account_id: continue
            if payload.get('account_id') and payload['account_id'] not in account_ids: continue
            amount = Decimal(row['amount']); amounts[row['category']] += amount
            sku_id = row.get('sku_id')
            if sku_id:
                item = items.setdefault(sku_id, {'key': sku_id, 'sku_id': sku_id, 'name': products[sku_id].name,
                    'revenue': Decimal(0), 'expenses': Decimal(0), 'units': 0, 'mapping_confirmed': True})
                item['expenses'] += amount
            elif row['category'] not in ('overhead', 'tax'): unallocated += amount
    for account in accounts:
        reconciled = False
        relevant = sorted((fact for fact in facts if fact.account_id == account.id), key=lambda fact: fact.id)
        fingerprint = digest([[fact.id, fact.payload_hash] for fact in relevant])
        for batch in imports:
            if batch.payload.get('account_id') == account.id and batch.since == since and batch.until == until and batch.payload.get('sales_fingerprint') == fingerprint:
                reconciled = True
        if not reconciled: gaps.append({'kind': 'reconciliation', 'account': account.label, 'message': 'Выручка периода не сверена финансистом с исходными документами.'})
    required = set(EXPENSES)-{'overhead','tax'}
    for account in accounts:
        missing = required-components[account.id]
        if missing: gaps.append({'kind': 'costs', 'account': account.label, 'message': 'Не подтверждена полнота: '+', '.join(EXPENSES[k] for k in sorted(missing))})
    if not account_id:
        for component in {'overhead', 'tax'}-organizational: gaps.append({'kind': component, 'message': 'Не подтверждены '+EXPENSES[component].lower()+'.'})
    if unallocated: gaps.append({'kind': 'allocation', 'message': 'Есть нераспределённые расходы; прибыль отдельных SKU неполна.'})
    if until == legacy.today(): gaps.append({'kind': 'open_period', 'message': 'Сегодняшний день ещё не закрыт.'})
    blocking_gaps = [gap for gap in gaps if gap['kind'] != 'allocation']
    expenses = sum(amounts.values(), Decimal(0))
    for item in items.values():
        item['known_result'] = format(item['revenue']-item['expenses'], '.2f')
        item['profit'] = item['known_result'] if not gaps else None
        item['revenue'], item['expenses'] = format(item['revenue'], '.2f'), format(item['expenses'], '.2f')
    return {'since': str(since), 'until': str(until), 'methodology': 'management-v1', 'revenue': format(revenue, '.2f'),
        'expenses': format(expenses, '.2f'), 'known_result': format(revenue-expenses, '.2f'),
        'profit': format(revenue-expenses, '.2f') if not blocking_gaps else None, 'status': 'confirmed' if not blocking_gaps else 'incomplete',
        'components': [{'category': key, 'label': value, 'amount': format(amounts[key], '.2f')} for key, value in EXPENSES.items()],
        'unallocated': format(unallocated, '.2f'), 'gaps': gaps, 'products': list(items.values()), 'sources': evidence,
        'sales_sources': [{'job_id': job.id, 'since': str(job.since), 'until': str(job.until), 'loaded_at': job.updated_at} for job in jobs],
        'revenue_basis': 'WB: цена продавца из статистики; Ozon: дата товарного начисления. Сверка с финансовыми документами обязательна.'}


def read_reports(db, tenant, since, until):
    result = legacy.read_reports(tenant, since, until)
    if configured('ym') or db.scalar(select(Account.id).where(Account.tenant_id == tenant, Account.provider == 'ym').limit(1)):
        result['sources'].append({'provider': 'ym', 'configured': configured('ym'), 'report': None, 'next_retry_at': None})
    from ..workspace_models import ImportBatch
    for source in result['sources']:
        account = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.provider == source['provider'], Account.account_key == account_key(source['provider'])))
        if not account: continue
        stream = db.scalar(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id, Stream.kind == 'sales'))
        if source['provider'] == 'ym': source['error'] = stream.error if stream else None
        deadlines = [instant(value) for value in (account.next_request_at, stream.next_request_at if stream else None) if value]
        source['next_retry_at'] = max(deadlines).isoformat() if deadlines and max(deadlines)>now() else None
        jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == 'sales', Job.status == 'done', Job.since <= until, Job.until >= since)).all()
        complete = coverage(jobs, since, until)
        partial = source['provider'] == 'ym' and any(job.result.get('available_reports', 0) > 0 for job in jobs)
        if not complete and not partial:
            saved = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream == 'marketplace-history:'+account.id, ImportBatch.source_key == str(since)+':'+str(until)))
            if saved: source['report'] = saved.payload
            continue
        facts = db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'sales', Fact.day >= since, Fact.day <= until)).all()
        offers = {offer.external_sku: offer for offer in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id == account.id))}
        totals, daily, products = legacy.empty_totals(), {}, {}
        for fact in facts:
            offer = offers.get(fact.external_sku)
            record = {'day': str(fact.day), 'kind': fact.category, 'quantity': abs(fact.quantity), 'amount': abs(fact.amount)}
            legacy.add(totals, record); legacy.add(daily.setdefault(record['day'], legacy.empty_totals()), record)
            bucket = products.setdefault(fact.external_sku, {**legacy.empty_totals(), 'sku': fact.external_sku,
                'name': offer.name if offer else '', 'article': offer.article if offer else ''})
            legacy.add(bucket, record)
        source['report'] = {'provider': source['provider'], 'since': str(since), 'until': str(until),
            'complete': complete,
            'updated_at': max(instant(job.updated_at) for job in jobs).isoformat(), 'notes': legacy.NOTES[source['provider']],
            'totals': legacy.serialize(totals), 'operation_count': len(facts),
            'daily': [{'day': day, **legacy.serialize(values)} for day, values in sorted(daily.items())],
            'products': [legacy.serialize(values) for values in sorted(products.values(), key=lambda row: row['sales_amount']-row['returns_amount'], reverse=True)]}
    return result


def latest_period(db, tenant):
    row = db.scalar(select(Job).where(Job.tenant_id == tenant, Job.kind == 'sales', Job.status == 'done').order_by(Job.until.desc(), Job.created_at.desc()).limit(1))
    return {'since': str(row.since), 'until': str(row.until)} if row else legacy.latest_report_period(tenant)


def grouped_job(db, tenant, identity):
    ids = identity.split('~')
    if not 1 <= len(ids) <= len(legacy.OPERATING_PROVIDERS) or len(set(ids)) != len(ids): return None
    jobs = db.scalars(select(Job).where(Job.id.in_(ids), Job.tenant_id == tenant, Job.kind == 'sales')).all()
    if len(jobs)!=len(ids): return None
    accounts = {row.id: row.provider for row in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    result = public_job(jobs[0]); result['id'] = identity
    active = [job for job in jobs if job.status in ACTIVE]
    if active:
        result['status'] = 'running'
        result['next_attempt_at'] = min(instant(job.next_attempt_at) for job in active)
        result['waiting'] = all(public_job(job)['waiting'] for job in active)
        result['pages'] = sum(job.pages for job in jobs)
        result['progress'] = ' · '.join(accounts[job.account_id].upper()+': '+public_job(job)['progress'] for job in active)
    else:
        success = sum(job.status == 'done' for job in jobs)
        partial = any((job.result or {}).get('coverage_scope') == 'partial' for job in jobs)
        result['status'] = 'done' if success==len(jobs) and not partial else 'partial' if success else 'failed'
    result['results'] = {accounts[job.account_id]: {'ok': job.status=='done', **({'error': job.error} if job.error else {})} for job in jobs if job.status not in ACTIVE}
    return result
