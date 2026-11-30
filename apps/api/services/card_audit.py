"""One read-only audit for each mapped SKU, plus auditable task creation."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select

from ..models import SKU, Task
from ..report_schemas import ReportPeriod
from ..security import effective_roles, permissions
from . import calc_settings, lost_revenue, platform_core as core, platform_products
from .access_scope_guard import context_for_actor, sku_predicates
from .card_audit_checks import Checks, GROUPS
from .card_audit_sources import AuditSources
from .marketplace_reports import today

PENALTIES = {'error': 12, 'warning': 5, 'ok': 0, 'no_data': 0, 'not_configured': 0}
TASK_SOURCE = 'card_audit'
SCORE_FORMULA = '100 минус 12 баллов за группу с ошибкой или 5 баллов за группу с предупреждением. Для каждой группы учитывается самое серьёзное замечание. Группы без данных баллы не меняют.'
MONEY_FORMULA = 'Сумма оценённой упущенной выручки по офферам и подтверждённого расхода без заказов по уникальным рекламным кластерам. Воронка, цены и позиции в сумму не входят.'
CHECK_METHODS = ('content', 'search', 'feedback', 'economics', 'stock', 'funnel', 'advertising')


def period_for(db, user, days=None, provider='all'):
    days = days if days is not None else calc_settings.get(db, user['tenant_id'], 'card_audit.days', provider)
    end = today() - timedelta(days=1)
    return ReportPeriod(since=end - timedelta(days=days - 1), until=end)


def visible_catalog(db, user, identity=None):
    context = context_for_actor(user)
    allowed = select(SKU.id).where(*sku_predicates(db, context))
    if identity is not None:
        allowed = allowed.where(SKU.id == identity)
        if db.scalar(allowed) is None:
            raise HTTPException(404, 'Товар не найден')
        return platform_products.get(db, user, identity)
    if not context.blocked and context.brands.mode == context.categories.mode == 'all':
        return platform_products.catalog(db, user, '')
    ids = set(db.scalars(allowed))
    return [sku for sku in platform_products.catalog(db, user, '') if sku.id in ids]


def linked(db, user, catalog):
    result = defaultdict(list)
    for offer, provider in lost_revenue.linked_offers(db, user['tenant_id'], [sku.id for sku in catalog]):
        if provider in ('wb', 'ozon', 'ym'):
            result[offer.sku_id, provider].append(offer)
    return result


def item_order(item):
    return (item['impact_rub'] is None, -(item['impact_rub'] or 0),
            -PENALTIES[item['status']], item['provider'], item['code'])


def summarize(items, money):
    penalties = {group: max((PENALTIES[item['status']] for item in items if item['group'] == group), default=0)
                 for group in GROUPS}
    impacts = [item['impact_rub'] for item in items if item['impact_rub'] is not None] if money else []
    no_data = sum(item['status'] == 'no_data' for item in items)
    not_configured = sum(item['status'] == 'not_configured' for item in items)
    measured = len(items) - no_data - not_configured
    eligible = measured + no_data
    return {
        'score': 100 - sum(penalties.values()) if measured else None,
        'errors': sum(item['status'] == 'error' for item in items),
        'warnings': sum(item['status'] == 'warning' for item in items),
        'checked': measured, 'no_data': no_data, 'not_configured': not_configured,
        'low_coverage': bool(eligible and 2 * measured < eligible),
        'impact_rub': sum(impacts, Decimal(0)) if impacts else None,
        'penalties': penalties,
    }


def run_checks(source, key, can_task, *, summary_only=False):
    checks = Checks(source, key, summary_only=summary_only)
    for method in CHECK_METHODS:
        getattr(checks, method)()
    if can_task:
        for item in checks.rows:
            item['fix']['can_create_task'] = item['status'] in ('warning', 'error')
    return sorted(checks.rows, key=item_order)


def audit_sku(db, user, sku_id, window):
    core.authorize(user, 'catalog.read')
    sku = visible_catalog(db, user, sku_id)
    catalog = visible_catalog(db, user)
    if sku.id not in {item.id for item in catalog}:
        catalog.append(sku)
    offers = linked(db, user, catalog)
    keys = sorted(key for key in offers if key[0] == sku_id)
    rights = permissions(user)
    money = 'finance.read' in rights
    checks = []
    if keys:
        source = AuditSources(db, user, catalog, offers, keys, window, money)
        checks = sorted([item for key in keys for item in run_checks(source, key, 'tasks.write' in rights)], key=item_order)
    return {'sku_id': sku.id, 'period': window, 'finance_visible': money, 'items': checks,
            'providers': [key[1] for key in keys], 'summary': summarize(checks, money),
            'score_formula': SCORE_FORMULA, 'money_formula': MONEY_FORMULA,
            'reason': None if keys else 'У товара нет связанных предложений на площадках.'}


def audit_registry(db, user, filters):
    core.authorize(user, 'catalog.read')
    window = period_for(db, user, filters.get('days'), filters.get('provider', 'all'))
    catalog = visible_catalog(db, user)
    offers = linked(db, user, catalog)
    provider = filters.get('provider', 'all')
    keys = sorted(key for key in offers if provider in ('all', key[1]))
    rights = permissions(user)
    money = 'finance.read' in rights
    rows, categories = [], set()
    category_filter = filters.get('category')
    group = filters.get('group')
    if keys:
        source = AuditSources(db, user, catalog, offers, keys, window, money)
        for key in keys:
            sku = source.skus[key[0]]
            category = source.subject(key)
            categories.update(filter(None, (category, sku.category)))
            if category_filter and category_filter not in (category, sku.category):
                continue
            checks = run_checks(source, key, False, summary_only=True)
            if group:
                checks = [item for item in checks if item['group'] == group]
            if not checks:
                continue
            stats = summarize(checks, money)
            main = next((item for item in checks if item['status'] in ('warning', 'error')), None)
            rows.append({'sku_id': sku.id, 'name': sku.name, 'sku_code': sku.code, 'provider': key[1],
                         'category': category, 'summary': stats, 'main_issue': main['title'] if main else None})
    attention = sum(bool(row['summary']['errors'] or row['summary']['warnings']) for row in rows)
    if filters.get('errors_only', False):
        rows = [row for row in rows if row['summary']['errors']]
    sort = 'impact_rub' if money and filters.get('sort', 'impact') == 'impact' else 'score'
    descending = filters.get('direction', 'desc' if sort == 'impact_rub' else 'asc') == 'desc'

    def order(row):
        summary = row['summary']
        value = summary[sort]
        low_coverage = sort == 'score' and summary['low_coverage']
        return (value is None, low_coverage if descending else False,
                (-value if descending else value) if value is not None else 0, low_coverage,
                row['name'].casefold(), row['sku_id'], row['provider'])
    rows.sort(key=order)
    offset, limit = filters.get('offset', 0), filters.get('limit', 50)
    return {'period': window, 'finance_visible': money, 'items': rows[offset:offset+limit],
            'categories': sorted(categories, key=str.casefold), 'total': len(rows), 'attention_total': attention,
            'next_offset': offset+limit if offset+limit < len(rows) else None}


def create_task(db, user, sku_id, provider, code, days=None):
    core.authorize(user, 'catalog.read')
    core.authorize(user, 'tasks.write')
    from .audit import log
    from .catalog_code_reservation import writer_lease
    from .operations import exception_task

    writer_lease(db)
    sku = visible_catalog(db, user, sku_id)
    db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku.id).with_for_update())
    # Use a capability-checked, freshly evaluated finding. Never accept a title
    # or privileged evidence from the caller or copy money into a shared task.
    source = audit_sku(db, user, sku_id, period_for(db, user, days))
    item = next((item for item in source['items'] if item['provider'] == provider and item['code'] == code), None)
    if item is None:
        raise HTTPException(404, 'Проверка не найдена для этой площадки')
    if not item['fix']['can_create_task']:
        raise HTTPException(409, 'По текущим данным задача для этой проверки не требуется')
    ref = sku_id + ':' + provider + ':' + sha256(code.encode()).hexdigest()[:24]
    existing = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.source == TASK_SOURCE,
        Task.object_ref == ref, Task.status.not_in(('done', 'cancelled'))).with_for_update())
    roles = effective_roles(user)
    if existing is not None:
        return {'id': existing.id, 'created': False, 'can_open': bool(roles & {'head', 'admin', existing.role})}
    title = f'{sku.code} · {sku.name[:100]} · {provider.upper()} · {item["title"]}'
    role = {'content': 'designer', 'stock': 'buyer'}.get(item['group'], 'marketplace_manager')
    task = exception_task(db, user['tenant_id'], TASK_SOURCE, ref, title, role,
                          priority='high' if item['status'] == 'error' else 'normal')
    db.flush()
    log(db, user, 'card_audit.task_created', {'sku_id': sku.id, 'provider': provider, 'check': code, 'task_id': task.id})
    return {'id': task.id, 'created': True, 'can_open': bool(roles & {'head', 'admin', task.role})}
