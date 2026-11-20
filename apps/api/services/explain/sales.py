"""Drill into the stored marketplace report and local price snapshots."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import select

from ...models import SKU
from ...security import permissions
from .. import attention_rules, platform_core, platform_sales_reports, platform_sales_ui, platform_snapshots, reports_v3
from .common import PROVIDERS, bad, decimal, gap, keys, link, response, take_path, term
from .contracts import ExplainRow, ExplainRows
from .finance import items, notes

LABELS = {'sales_quantity': 'Продано', 'returns_quantity': 'Возвращено', 'sales_amount': 'Продажи',
          'returns_amount': 'Сумма возвратов', 'net_amount': 'Нетто', 'returns_share': 'Доля возвратов'}


def stored_report(db, user, body, settings):
    keys(body, {'view', 'provider', 'category', 'sku', 'day', 'rounded'})
    provider = body.filters.get('provider', 'all')
    if not isinstance(provider, str) or provider not in PROVIDERS or body.metric not in LABELS:
        bad()
    unit = '%' if body.metric == 'returns_share' else 'шт' if body.metric.endswith('_quantity') else '₽'
    platform_core.authorize(user, 'marketplace_reports.read')
    from ...domains.marketplace_reports import account_tenant
    try:
        account_tenant(user)
    except HTTPException as error:
        if error.status_code == 403:
            raise HTTPException(404, 'Отчёт площадки не найден') from None
        raise
    if unit == '₽' and 'finance.read' not in permissions(user):
        return response(body, LABELS[body.metric], unit, None, hidden=True, gaps=[gap(platform_core.REDACTED)])
    levels = ([] if provider != 'all' else ['provider']) + ([] if 'category' in body.filters else ['category']) + ['sku']
    selected = dict(zip(levels, take_path(body.path, levels)))
    provider = selected.get('provider', provider)
    if provider not in PROVIDERS or (selected and provider == 'all'):
        bad()
    category = selected.get('category', body.filters.get('category'))
    sku = selected.get('sku', body.filters.get('sku'))
    day = body.filters.get('day')
    if any(value is not None and not isinstance(value, str) for value in (category, sku, day)) or (sku and provider == 'all'):
        bad()
    report = platform_sales_reports.marketplaces(db, user, body.period, provider,
                                                  breakdown='day' if day else 'sku', compare=body.compare)
    categories = dict(db.execute(select(SKU.id, SKU.category).where(SKU.tenant_id == user['tenant_id'])).all())
    def category_of(row):
        return categories.get(row.get('product_id')) or 'Без категории'
    def totals(records):
        if not records:
            return None
        return {k: sum((decimal(row[k]) for row in records), Decimal(0))
                for k in LABELS if k != 'returns_share'}
    def number(data):
        if not data:
            return None
        if unit != '%':
            return decimal(data[body.metric])
        sold = decimal(data['sales_quantity'])
        if not sold:
            return None
        ratio = decimal(data['returns_quantity'])*100/sold
        return ratio.quantize(Decimal(1), rounding=ROUND_HALF_UP) if body.filters.get('rounded') else ratio
    sources = report['sources']
    records = [(src['provider'], row) for src in sources for row in src['rows']
               if (not day or str(row['key']) == day) and (not category or category_of(row) == category)
               and (not sku or row['key'] == sku)]
    if (category or sku) and not records:
        bad()
    current = (totals([r for _, r in records]) if day or category or sku else
               totals([src['totals'] for src in sources if src['totals']]))
    old = (report.get('previous') or {}).get('sources', [])
    previous_total = totals([src['totals'] for src in old if src['totals']]) if not (day or category or sku) else None
    value, previous = number(current), number(previous_total)
    grouped = defaultdict(list)
    dimension = None
    if not day and not sku:
        if provider == 'all':
            dimension = 'provider'
            for src in sources:
                if src['totals']:
                    grouped[src['provider']].append(src['totals'])
        else:
            dimension = 'category' if not category else 'sku'
            for _, row in records:
                grouped[category_of(row) if not category else row['key']].append(row)
    breakdown = items(dimension, {'provider': 'Площадки', 'category': 'Категории', 'sku': 'SKU'}[dimension], [
        (key, PROVIDERS.get(key, key) if dimension == 'provider' else entries[0]['name'] if dimension == 'sku' else key,
         number(totals(entries)), number(next((src['totals'] for src in old if src['provider'] == key), None)),
         dimension != 'sku' or key is not None)
        for key, entries in grouped.items()], value, reconcile=unit != '%') if grouped else None
    route = link('/sales', tab='marketplaces', provider=provider, period=f'{body.period.since}:{body.period.until}')
    evidence = [ExplainRow(key=str(r['key']), label=r['name'], day=day, source=PROVIDERS[p], value=number(r),
                    href='/products/' + quote(r['product_id'], safe='') if r.get('product_id') else route) for p, r in records[:50]]
    formula = [term(LABELS[body.metric], value)]
    if current and unit == '%':
        formula = [term('Возвращено', current['returns_quantity'], unit='шт'),
                   term('Продано', current['sales_quantity'], '÷', 'шт'), term('Перевод в проценты', 100, '×', '')]
    elif current and body.metric == 'net_amount':
        sale, returned = decimal(current['sales_amount']), decimal(current['returns_amount'])
        if sale - returned == value:
            formula = [term('Продажи', sale), term('Возвраты', returned, '−')]
    warning = attention_rules.metric_attention(settings, body.metric, value, previous)
    if sku and unit == '%' and records:
        from ..attention_rules import AttentionSignal
        flagged = records[0][1].get('attention')
        warning = AttentionSignal.model_validate(flagged) if flagged else None
    return response(body, LABELS[body.metric], unit, value, previous=previous,
                    previous_period=(report.get('previous') or {}).get('period'),
                    filters=[PROVIDERS[provider]], breadcrumbs=[PROVIDERS.get(s.key, s.key) or 'Без значения' for s in body.path],
                    formula=formula, breakdown=breakdown,
                    rows=ExplainRows(items=evidence, total=len(records), href=route) if not breakdown else None,
                    freshness=[point for src in sources for point in notes(PROVIDERS[src['provider']] + ' · сохранённый отчёт', route, src['updated_at'])],
                    gaps=[gap(src['reason'], route) for src in sources if src['reason']],
                    attention=[warning] if warning else [])


PRICE_FIELDS = {'price': 'Текущая цена', 'buyer_price': 'Цена покупателя', 'index': 'Ценовой индекс',
                'discount': 'Скидка', 'units': 'Продажи', 'units_before': 'Продажи до изменения цены'}


def prices(db, user, body, settings):
    platform_core.authorize(user, 'sales.read')
    keys(body, {'view', 'provider', 'offer'})
    take_path(body.path, [])
    provider, offer = body.filters.get('provider', 'all'), body.filters.get('offer')
    if not isinstance(provider, str) or provider not in PROVIDERS or not isinstance(offer, str) or body.metric not in PRICE_FIELDS:
        bad()
    window = body.period
    snapshot = platform_snapshots.read(db, user, 'sales_prices',
        dict(since=str(window.since), until=str(window.until), provider=provider),
        lambda: platform_sales_ui.prices(db, user, window, provider))
    row = next((r for r in snapshot['items'] if r['offer_id'] == offer), None)
    if not row:
        raise HTTPException(404, 'Позиция не найдена')
    unit = '₽' if body.metric in ('price', 'buyer_price') else '%' if body.metric == 'discount' else 'шт' if body.metric.startswith('units') else ''
    label = PRICE_FIELDS[body.metric]
    if unit == '₽' and 'finance.read' not in permissions(user):
        return response(body, label, unit, None, hidden=True, gaps=[gap(platform_core.REDACTED)])
    field = row[body.metric]
    value = decimal(field.get('value') if isinstance(field, dict) else field)
    href = '/products/' + quote(row['id'], safe='') + '?tab=prices'
    policy = attention_rules.policy_targets(db, user, {row['id']}).get(row['id']) if body.metric == 'price' else None
    target = policy.price_floor * row['unit_factor'] if policy and row.get('unit_factor') else None
    warning = attention_rules.evaluate(settings, 'price', value, target=target)
    return response(body, label, unit, value, filters=[row['name'], PROVIDERS[row['provider']]],
                    formula=[term(label, value)], freshness=notes('Снимок цен площадки', href, snapshot.get('computed_at')),
                    rows=ExplainRows(items=[ExplainRow(key=offer, label=row['name'], value=value, source='Снимок цен площадки', href=href)],
                              total=1, href=href) if value is not None else None,
                    gaps=[gap(field.get('reason') or 'Нет значения в снимке', href)] if value is None and isinstance(field, dict) else [],
                    attention=[warning] if warning else [])


GEO_LABELS = {'units': 'Продано', 'returns': 'Возвраты', 'share': 'Доля продаж'}
FUNNEL_STAGES = {'viewCount': 'Показы', 'openCount': 'Переходы', 'cartCount': 'В корзину',
                 'orderCount': 'Заказы', 'buyoutCount': 'Выкупы'}


def geography(db, user, body, settings):
    platform_core.authorize(user, 'sales.read')
    keys(body, {'view', 'provider', 'group', 'name'})
    take_path(body.path, [])
    provider = body.filters.get('provider', 'all')
    group, name = body.filters.get('group'), body.filters.get('name')
    if provider not in ('all', 'wb', 'ozon', 'ym') or group not in ('regions', 'countries', 'warehouses') or body.metric not in GEO_LABELS:
        bad()
    data = platform_sales_ui.geo(db, user, body.period, provider)
    collection = data.get(group, [])
    row = next((r for r in collection if r['name'] == name), None)
    if not row:
        bad()
    metric = body.metric
    value = decimal(row[metric]['value'])
    href = link('/sales', tab='geo', provider=provider, period=f'{body.period.since}:{body.period.until}')
    formula = [term(GEO_LABELS[metric], value)]
    denominator = sum((decimal(r['units']['value']) or 0 for r in collection), Decimal(0))
    if metric == 'share' and value is not None and denominator:
        numerator = decimal(row['units']['value'])
        if numerator is not None and abs(numerator * 100 / denominator - value) < Decimal('.01'):
            formula = [term('Продажи в этом разрезе', numerator, unit='шт'),
                       term('Продажи по всем позициям разреза', denominator, '÷', 'шт'), term('Перевод в проценты', 100, '×', '')]
    return response(body, GEO_LABELS[metric], '%' if metric == 'share' else 'шт', value,
                    filters=[name], formula=formula, gaps=[gap(row[metric]['reason'], href)] if row[metric]['reason'] else [],
                    freshness=notes('Сохранённые продажи Wildberries', href))


def funnel(db, user, body, settings):
    platform_core.authorize(user, 'sales.read')
    keys(body, {'view', 'provider', 'conversion', 'window'})
    path = take_path(body.path, ['sku'])
    provider = body.filters.get('provider')
    conversion = body.filters.get('conversion')
    use_window = body.filters.get('window', True)
    if provider not in ('wb', 'ozon', 'ym') or body.metric not in FUNNEL_STAGES or type(use_window) is not bool:
        bad()
    if conversion is not None and conversion not in FUNNEL_STAGES:
        bad()
    data = platform_sales_ui.funnel(db, user, body.period if use_window else None, provider, body.compare)
    stage = body.metric
    if path:
        found = next((i for i in data['items'] if i.get('id') == path[0] or i.get('sku_id') == path[0]), None)
        if found is None:
            bad()
        current, before = found['current'], found['previous']
    else:
        current, before = data['current'], data['previous']
    def point(cells):
        return decimal(cells.get(stage, {}).get('value'))
    def denominator(cells):
        return decimal(cells.get(conversion, {}).get('value'))
    value, previous = point(current), point(before)
    unit = 'шт'
    formula = [term(FUNNEL_STAGES[stage], value)]
    if conversion is not None:
        base = denominator(current)
        formula = [term(FUNNEL_STAGES[stage], value, unit='шт'), term(FUNNEL_STAGES[conversion], base, '÷', 'шт'),
                   term('Перевод в проценты', 100, '×', '')]
        value = value * 100 / base if base and value is not None else None
        old_base = denominator(before)
        previous = previous * 100 / old_base if old_base and previous is not None else None
        unit = '%'
    href = link('/sales', tab='funnel', provider=provider, period=f'{body.period.since}:{body.period.until}')
    breakdown = None
    if not path and conversion is None and data['items']:
        breakdown = items('sku', 'Карточки в воронке', [
            (str(row.get('id') or row.get('sku_id')), row.get('name') or str(row.get('id') or row.get('sku_id')),
             point(row['current']), point(row['previous']), bool(row.get('id') or row.get('sku_id')))
            for row in data['items']], value)
    return response(body, FUNNEL_STAGES[stage], unit, value, previous=previous,
                    previous_period=data['previous_period'], filters=[PROVIDERS[provider]], formula=formula,
                    breakdown=breakdown, gaps=[gap(data['reason'] or 'Нет данных об этапе', href)] if value is None else [],
                    freshness=notes(PROVIDERS[provider] + ' · сохранённая воронка', href))
