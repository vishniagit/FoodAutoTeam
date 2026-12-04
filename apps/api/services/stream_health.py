"""Tenant-scoped state and freshness for the platform's load screens."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from ..connectors import ads_search
from ..connectors.marketplace_work import CONTRACTS, basic_wb_token, wb_peers
from ..connectors.ozon_readonly import ACCESS, FIRST_CAPTURE_REQUIRED
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceStream as Stream
from ..models import now
from . import marketplace_work as work, sync_messages
from . import calc_settings
from .settings_v2 import KINDS, PROVIDERS


MOSCOW = ZoneInfo('Europe/Moscow')
SCREENS = {
    'orders': '«Продажи», «Мой день» и «Пульт» товара',
    'sales': '«Продажи», «Тренды», «Мой день» и «Пульт» товара',
    'stocks': '«Закупки и склад» и «Товары»', 'catalog': '«Товары» и сопоставление SKU',
    'finance': '«Финансы», P&L и «Деньги»', 'payments': '«Финансы → Выплаты» и сверка в «Деньгах»',
    'reviews': '«Отзывы» и аудит карточки', 'questions': '«Отзывы → Вопросы»',
    'prices': '«Продажи → Цены и акции» и «Товары»', 'promos': '«Продажи → Цены и акции»',
    'promo_items': '«Продажи → Цены и акции», состав акций',
    'ads': '«Продажи → Реклама» и «Пульт» товара',
    'funnel': '«Продажи → Воронка» и «Пульт» товара',
    'funnel_days': '«Продажи → Воронка → По дням» и «Пульт» товара',
    'search_queries': '«Подсказки → Поиск и SEO»',
}
WB_LIMITS = {'finance': 'WB даёт базовому токену 2 запроса в сутки, по одному каждые 12 часов.',
             'orders': 'WB даёт базовому токену 1 запрос заказов в 3 часа.',
             'sales': 'WB даёт базовому токену 1 запрос продаж в 2 часа.',
             'funnel_days': 'WB даёт базовому токену 2 запроса в час, с интервалом 30 минут.',
             'funnel': 'WB даёт базовому токену 2 запроса в час, с интервалом 30 минут.',
             'stocks': 'WB даёт базовому токену 2 запроса в час, с интервалом 30 минут.',
             'reviews': 'WB даёт базовому токену 5 запросов отзывов и вопросов в час на оба потока.',
             'questions': 'WB даёт базовому токену 5 запросов отзывов и вопросов в час на оба потока.',
             'ads': 'WB даёт базовому токену 1 запрос статистики рекламы в час.',
             'promos': 'WB даёт базовому токену 1 запрос календаря акций в час.',
             'promo_items': 'WB даёт базовому токену 1 запрос календаря акций в час.'}


def local_retry(value, at):
    local = value.astimezone(MOSCOW)
    return local.strftime('%H:%M' if local.date() == at.astimezone(MOSCOW).date() else '%d.%m.%Y в %H:%M')


def limit_text(provider, kind):
    if provider == 'wb' and basic_wb_token() and kind in WB_LIMITS:
        return WB_LIMITS[kind]
    seconds = work.request_interval(provider, kind)
    return f'Пауза между запросами — не менее {seconds} с.'


def reason(provider, kind):
    name = KINDS.get(kind, kind)
    screens = SCREENS.get(kind, '«Продажи → Реклама»' if kind in ads_search.OZON_KINDS else '«Подсказки → Поиск и SEO»')
    affected = f'Не обновляется: «{name}». Где видно: {screens}.'
    if kind == 'payments' and provider != 'ym':
        return (f'Отдельный реестр выплат {PROVIDERS[provider]} через API пока не загружается. '
                'В «Финансы → Выплаты» и «Деньги» используются суммы из финансового отчёта. Проверьте его загрузку.')
    if provider == 'ozon' and (kind in ads_search.OZON_KINDS or kind == 'ads'):
        return f'{affected} Расходы доступны из финансового отчёта.'
    if provider == 'ozon' and kind in FIRST_CAPTURE_REQUIRED:
        return f'{affected} {ACCESS[kind]} Проверьте подписку и права ключа в кабинете Ozon, затем проверьте загрузку.'
    if provider == 'wb' and kind == 'search_queries':
        return f'{affected} Подключите подписку WB «Джем» и проверьте категорию «Аналитика» у ключа.'
    if kind == 'funnel_days':
        return f'{affected} Попросите администратора проверить загрузку и включить расписание дневной воронки WB.'
    return f'{affected} Проверьте ключ и доступ к этим данным в кабинете площадки, затем проверьте загрузку и включите расписание.'


def connection_need(provider, kind, configured, supported, error, failure):
    if not supported:
        return None
    if not configured or (error or '').startswith(('Ключ API не заполнен', 'Ozon Performance не подключён')):
        return 'key'
    if failure == 'auth' or (error or '').startswith(('Ключ отклонён', 'Токен Яндекс Маркета не имеет права')):
        return 'access'
    if (error or '').startswith('Нужна подписка WB') or (
            provider == 'wb' and kind == 'search_queries' and (error or '').startswith('WB ограничил доступ')):
        return 'subscription'
    if provider == 'ozon' and kind in FIRST_CAPTURE_REQUIRED and failure == 'capability':
        return 'subscription'
    return None


def project(db, tenant, accounts, streams, *, at=None):
    at = at or now()
    ids = [s.id for s in streams]
    active = (*work.ACTIVE, 'scheduled')
    ranked = select(Job.id, func.row_number().over(partition_by=Job.stream_id, order_by=(
        Job.status.in_(work.ACTIVE).desc(), Job.created_at.desc(), Job.id.desc())).label('position')).where(
        Job.tenant_id == tenant, Job.stream_id.in_(ids)).subquery()
    latest = {job.stream_id: job for job in db.scalars(select(Job).join(ranked, ranked.c.id == Job.id).where(ranked.c.position == 1))} if ids else {}
    finance = dict(db.execute(select(Fact.account_id, func.max(Fact.day)).where(Fact.tenant_id == tenant,
        Fact.kind == 'finance').group_by(Fact.account_id)).all()) if ids else {}
    pauses = {(s.account_id, s.kind): work.instant(s.next_request_at) for s in streams}
    settings = {provider: calc_settings.get(db, tenant, 'sync.stale_hours', provider) for provider in PROVIDERS}
    results = {}
    for stream in streams:
        account = accounts[stream.account_id]
        provider, kind = account.provider, stream.kind
        supported = (provider, kind) in CONTRACTS
        configured = supported and work.stream_configured(provider, kind) and account.account_key == work.account_key(provider)
        last = work.instant(stream.last_success_at)
        job = latest.get(stream.id)
        error = ads_search.search_stream_error(kind, job.error if job and job.error else stream.error)
        safe_error = sync_messages.public(error, 'Ошибка синхронизации; проверьте доступ источника')
        retry = work.instant(job.next_attempt_at) if job and job.status in active else None
        pacing = [work.instant(stream.next_request_at), work.instant(account.next_request_at)]
        if provider == 'wb':
            pacing.extend(pauses.get((account.id, peer)) for peer in wb_peers(kind))
        pause = max((value for value in pacing if value), default=None)
        run = work.instant(stream.next_run_at) if stream.enabled else None
        next_at = max((value for value in (retry or run, pause) if value), default=None) if stream.enabled and (retry or run) else None
        quota = bool(supported and job and job.status in work.ACTIVE and next_at and (
            (job.result or {}).get('failure_kind') == 'rate_limit' or (error or '').startswith(sync_messages.QUOTA)
            or (job.status == 'queued' and pause and pause > at and next_at == pause)))
        basis = last or (work.instant(job.created_at) if job else run)
        hours = settings.get(provider, 0)
        freshness_limit = timedelta(hours=hours) if hours else timedelta(minutes=2*stream.interval_minutes)
        stale = bool(stream.enabled and basis and at-basis > freshness_limit)
        detail = None
        if not supported and not (provider == 'ozon' and kind == 'ads'):
            state, detail = 'unsupported', reason(provider, kind)
        elif quota and last and at-last <= freshness_limit:
            # A regular wait between loads within the source's limit: the
            # stream works; the limit is only an explanation of the timing.
            state, detail = 'ok', limit_text(provider, kind)
            safe_error = None
        elif quota:
            state, detail = 'rate_limit', (
                f'{PROVIDERS[provider]} временно ограничивает запросы. Автоматический повтор — '
                f'{local_retry(next_at, at)} МСК. Если после повтора данные не обновятся, обратитесь к ответственному за подключение.'
            )
            safe_error = None
        elif not configured or not stream.enabled and (last or safe_error or kind in ('funnel_days', 'search_queries')):
            state, detail = 'off', reason(provider, kind)
        elif safe_error:
            state, detail = 'error', 'Проверьте доступ к источнику и запустите проверочную загрузку. ' + reason(provider, kind)
        elif not last:
            state, detail = 'unchecked', reason(provider, kind)
        else:
            state = 'ok'
        if stale and state in ('ok', 'rate_limit', 'unchecked'):
            limit = f'{hours:g} ч' if hours else f'{2 * stream.interval_minutes} мин'
            detail = f'Новых данных нет дольше {limit}. ' + (detail or reason(provider, kind))
        need = connection_need(provider, kind, configured, supported, error,
                               (job.result or {}).get('failure_kind') if job else None)
        results[stream.id] = dict(state=state, stale=stale and state in ('error', 'ok', 'rate_limit', 'unchecked'),
            last_success_at=last, next_attempt_at=next_at, error=safe_error, reason=detail,
            data_through=finance.get(account.id) if kind == 'finance' else None,
            configured=configured, supported=supported, connection_need=need)
    return results


def integration_rows(db, tenant):
    accounts = {row.id: row for row in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    streams = list(db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id.in_(accounts))))
    statuses = project(db, tenant, accounts, streams)
    streams.sort(key=lambda s: (accounts[s.account_id].provider, s.kind))
    return [{'id': s.id, 'provider': accounts[s.account_id].provider, 'kind': s.kind,
             'connection_task_id': s.connection_task_id, 'connection_requested_at': s.connection_requested_at,
             'name': KINDS.get(s.kind, s.kind), 'interval_minutes': s.interval_minutes, **statuses[s.id]}
            for s in streams]
