"""Workspace health at a glance: data loads, automation, background work and
what still waits for the owner. Read-only; parts follow the viewer's rights."""
from datetime import timedelta, timezone
from sqlalchemy import select, func
from ..models import SKU, Task, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceOffer as Offer
from ..connectors.marketplace_work import CONTRACTS
from ..connectors.ads_search import LABELS, OZON_KINDS, PERFORMANCE_MISSING, search_stream_error
from .marketplace_work import stream_configured
from ..security import permissions

KINDS = {'sales': 'Продажи', 'stocks': 'Остатки', 'catalog': 'Каталог', 'finance': 'Финансовый отчёт', 'reviews': 'Отзывы', 'prices': 'Цены', 'questions': 'Вопросы', 'ads': 'Реклама', 'funnel': 'Воронка продаж', 'promos': 'Акции', 'orders': 'Заказы', 'payments': 'Выплаты'}
KINDS.update(LABELS)
KINDS['promo_items'] = 'Состав акций по SKU'
KINDS['funnel_days'] = 'Дневная воронка WB'
PROVIDERS = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def stream_state(stream, supported, instant):
    if not supported: return 'unsupported'
    if not stream.enabled: return 'off'
    if stream.error and not stream.last_success_at: return 'error'
    # A load is stale after three missed intervals, but never sooner than 3 hours.
    limit = timedelta(minutes=max(stream.interval_minutes*3, 180))
    if not stream.last_success_at or instant-utc(stream.last_success_at) > limit: return 'stale'
    return 'warning' if stream.error else 'ok'


def overview(db, user):
    tenant, allowed, instant = user['tenant_id'], permissions(user), now()
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    from .workspace_v2 import source_status
    statuses = {row['id']: row for row in source_status(db, tenant)}
    streams = []
    for s in db.scalars(select(Stream).where(Stream.tenant_id == tenant)):
        account = accounts.get(s.account_id)
        if not account or (s.kind == 'search_queries' and not s.enabled): continue
        supported = (account.provider, s.kind) in CONTRACTS
        disconnected = s.kind in OZON_KINDS and not stream_configured(account.provider, s.kind)
        status = statuses.get(s.id, {}) if not disconnected else {}
        waiting = status.get('status') == 'waiting'
        # A retry after a quota or failure is a warning with its reason; an ordinary scheduled run is not.
        from .sync_messages import waiting as waiting_message
        held = waiting_message(search_stream_error(s.kind, status.get('error'))) if waiting else None
        streams.append({'provider': account.provider, 'provider_name': PROVIDERS.get(account.provider, account.provider),
                        'kind': s.kind, 'name': KINDS.get(s.kind, s.kind), 'state': 'off' if disconnected else 'warning' if held else stream_state(s, supported, instant), 'waiting': waiting,
                        'last_success_at': utc(s.last_success_at), 'error': PERFORMANCE_MISSING if disconnected else held if held else None if waiting else search_stream_error(s.kind, s.error),
                        'next_attempt_at': status.get('next_attempt_at') if waiting else None, 'interval_minutes': s.interval_minutes})
    order = {'error': 0, 'stale': 1, 'warning': 2, 'ok': 3, 'off': 4, 'unsupported': 5}
    streams.sort(key=lambda s: (order[s['state']], s['provider'], s['kind']))
    result = {'streams': streams, 'rules': None, 'worker': None, 'owner': []}
    if 'automation.write' in allowed:
        from ..workspace_v2_models import WorkspaceSignalRule as Rule
        from .workspace_signals import CATALOG
        saved = {r.code: r for r in db.scalars(select(Rule).where(Rule.tenant_id == tenant))}
        result['rules'] = [{'code': code, 'name': d['name'], 'mode': saved[code].mode if code in saved else 'disabled',
                            'last_run_at': utc(saved[code].last_run_at) if code in saved else None,
                            'signals': ((saved[code].last_result or {}).get('signals') if code in saved else None)} for code, d in CATALOG.items()]
    if 'audit.read' in allowed:
        from .queue_health import health
        h = health(db, tenant)
        result['worker'] = {'status': h['worker']['status'], 'age_seconds': h['worker']['age_seconds'],
                            'pending': h['outbox']['pending'], 'dead': h['outbox']['dead']}
    owner = result['owner']
    denied = sorted({KINDS[s['kind']] for s in streams if s['provider'] == 'wb' and s['state'] == 'error' and any(term in (s['error'] or '').casefold() for term in ('ключ', '401', '403'))})
    # Ask for credentials only on explicit access errors, never on quota waits.
    if denied: owner.append({'key': 'wb_token', 'title': 'Проверьте доступ ключа WB',
                             'note': 'Не загружается: '+', '.join(denied).lower()+'. Проверьте категории доступа для этих источников; прежние данные сохраняются.', 'href': '/settings/integrations'})
    if 'finance.read' in allowed:
        linked = select(Offer.sku_id).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None))
        missing = db.scalar(select(func.count(SKU.id)).where(SKU.tenant_id == tenant, SKU.status == 'active', SKU.id.in_(linked), (SKU.cost.is_(None)) | (SKU.cost <= 0)))
        if missing: owner.append({'key': 'cost', 'title': f'Себестоимость не указана у {missing} товаров', 'note': 'Без неё нет прибыли с единицы и итоговой прибыли.', 'href': '/finance/unit'})
    if 'tasks.read' in allowed:
        unassigned = db.scalar(select(func.count(Task.id)).where(Task.tenant_id == tenant, Task.assignee_id.is_(None), Task.status.not_in(('done', 'cancelled')), Task.source != 'manual'))
        if unassigned: owner.append({'key': 'people', 'title': f'Автоматические задачи без исполнителя: {unassigned}', 'note': 'Задачи лежат в очередях ролей — заведите сотрудников и назначьте роли.', 'href': '/team'})
    return result
