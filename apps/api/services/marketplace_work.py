"""Durable capture, explicit SKU mapping and honest management reporting."""
import asyncio
import logging
import os
import traceback
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session
from ..models import now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..connectors.marketplace_work import CONTRACTS, fetch_page, request_interval, wb_peers
from ..connectors.marketplace_sales import configured
from ..connectors import ads_search
from ..connectors.http import ConnectorError, RateLimitError, ResponseError
from ..connectors.ozon_readonly import CapabilityError
from . import marketplace_reports as legacy
from . import promo_capture
from .audit import log
from .marketplace_capture import (
    upsert_offer, normalized_sales, save_fact, money_value, capture_prices, feedback_snapshot,
    capture_reviews, capture_funnel, capture_ads, capture_questions,
    finish_capture as apply_capture,
)
from .marketplace_work_reports import (
    EXPENSES, stock_indicators, stock_report, profit_report, read_reports, latest_period,
)
from .marketplace_work_common import account_key, digest, instant, coverage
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


ACTIVE = ('queued', 'running', 'retry')


LOGGER = logging.getLogger(__name__)


def log_worker_failure(error):
    # Exception messages and chained values can contain response bodies or credentials.
    frame = traceback.extract_tb(error.__traceback__)[-1]
    LOGGER.warning('Marketplace worker failed: %s at %s:%s', type(error).__name__,
                   os.path.basename(frame.filename), frame.lineno)


def configured_tenant():
    return os.getenv('MARKETPLACE_TENANT_ID', 'demo' if os.getenv('DEMO_MODE') == 'true' else '')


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


def finish_capture(db, job, account):
    return apply_capture(db, job, account, now)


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
            # A request limit is a wait, not an attempt: claim_job counted it,
            # so give it back. Otherwise two 429s and one 500 from Ozon
            # analytics/stocks read as three outages in a row.
            if isinstance(error, RateLimitError): job.attempts = max(0, job.attempts - 1)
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
