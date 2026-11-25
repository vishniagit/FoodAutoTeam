"""Deterministic drill-downs for ABC/XYZ, elasticity, buyouts and price effects."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from ...security import permissions
from .. import attention_rules as rules, calc_settings, insight_analyses as analyses, platform_core as core
from .. import platform_products, platform_sales_ui as sales, reports_v3
from .common import PROVIDERS, bad, decimal, gap, link, percent, response, term
from .contracts import ExplainBreakdown, ExplainContributor, ExplainRow, ExplainRows, LinkNote
from .operational import Filters, parse

LABELS = {
    'units': ('Продажи', 'шт.'), 'count': ('Количество товаров', 'шт.'),
    'revenue': ('Выручка', '₽'), 'profit': ('Прибыль', '₽'), 'share': ('Доля выручки', '%'),
    'variation': ('Коэффициент вариации', '%'), 'elasticity': ('Эластичность', ''),
    'buyout': ('Выкуп', '%'), 'returns_rate': ('Возвраты', '%'),
    'units_change': ('Изменение продаж после изменения цены', '%'),
    'revenue_change': ('Изменение выручки после изменения цены', '%'),
    'before': ('Цена до изменения', '₽'), 'after': ('Цена после изменения', '₽'),
}


class AnalysisFilters(Filters):
    view: Literal['abc', 'elasticity', 'buyouts', 'price_effect']
    provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all'
    sku: str | None = Field(None, max_length=100)
    day: date | None = None
    provider_total: bool = False
    abc_class: Literal['A', 'B', 'C'] | None = None
    xyz_class: Literal['X', 'Y', 'Z'] | None = None


def abc(db, user, window, provider, settings, compare='previous_period', *, matrices=True):
    result = sales.abc(db, user, window, provider, matrices=matrices)
    previous = reports_v3.previous_period(window, compare)
    old = {r['id']: r for r in platform_products.rankings(db, user, previous, provider)} if previous else {}
    for row in result['items']:
        before = old.get(row['id'], {}).get('revenue')
        signal = rules.for_cell(settings, 'profit', row['profit']) or rules.for_cell(settings, 'revenue', row['revenue'], before)
        if signal:
            row['attention'] = signal
    return result


def elasticity(db, user, window, provider, settings, *, sku_id=None):
    result = analyses.elasticity(db, user, window, provider, sku_id=sku_id)
    for row in result['items']:
        for before, after in zip(row['points'][::2], row['points'][1::2]):
            previous = decimal(before['units'])
            signal = rules.metric_attention(settings, 'units', decimal(after['units']), previous)
            if signal:
                after['attention'] = signal
                if 'attention' not in row or signal.level == 'critical':
                    row['attention'] = signal
    return result


def buyouts(db, user, window, provider, settings):
    result = analyses.buyouts(db, user, window, provider)
    for row in [*result['items'], *result['providers']]:
        if row['buyout'] is None and (row.get('returns_rate') is not None or row.get('orders')):
            if signal := rules.evaluate(settings, 'cohort_gap', 1):
                row['attention'] = signal
    return result


def price_effects(result, settings):
    for row in result['effects']:
        if signal := (rules.evaluate(settings, 'sales_drop', row['units_change']['value']) or
                      rules.evaluate(settings, 'sales_drop', row['revenue_change']['value'])):
            row['attention'] = signal
    return result


def value_for(row, metric):
    value = row.get(metric)
    return decimal(value['value'] if isinstance(value, dict) else value)


def explain(db, user, body, settings):
    from ..attention_freshness import sources
    from ...models import SKU
    from fastapi import HTTPException
    from sqlalchemy import select

    options = parse(body, AnalysisFilters)
    core.authorize(user, 'sales.read')
    if options.view in ('elasticity', 'price_effect') or body.metric in ('profit', 'revenue', 'share'):
        core.authorize(user, 'finance.read')
    valid = {'abc': ('revenue', 'profit', 'share', 'variation', 'units', 'count'),
             'elasticity': ('elasticity',), 'buyouts': ('buyout', 'returns_rate'),
             'price_effect': ('units_change', 'revenue_change', 'before', 'after')}
    if body.metric not in valid[options.view]:
        bad()
    if len(body.path) > 4:
        bad()
    provider, sku, day = options.provider, options.sku, options.day
    category = None
    labels = []
    leaf = 'cohort' if options.view == 'buyouts' else 'day'
    dimensions = ((leaf,) if sku or options.provider_total else ('provider', 'category', 'sku', leaf) if provider == 'all'
                  else ('category', 'sku', leaf))
    for index, step in enumerate(body.path):
        if index >= len(dimensions) or step.dimension != dimensions[index] or step.key is None:
            bad()
        if step.dimension == 'provider':
            if step.key not in PROVIDERS or provider not in ('all', step.key):
                bad()
            provider = step.key
            labels.append(PROVIDERS[provider])
        elif step.dimension == 'category':
            category = step.key
            labels.append(category)
        elif step.dimension == 'sku':
            if sku and sku != step.key:
                bad()
            sku = step.key
        else:
            try:
                day = date.fromisoformat(step.key)
            except ValueError:
                bad('Некорректная дата')
    catalog = select(SKU.id, SKU.name, SKU.category).where(SKU.tenant_id == user['tenant_id'])
    if sku:
        catalog = catalog.where(SKU.id == sku)
    items = {r.id: r for r in db.execute(catalog)}
    if sku and (sku not in items or category and (items[sku].category or 'Без категории') != category):
        raise HTTPException(404, 'Товар не найден')
    if sku and any(s.dimension == 'sku' for s in body.path):
        labels.append(items[sku].name)
    if day and options.view == 'buyouts' and day != body.period.since:
        bad('Когорта отсутствует в выбранном периоде')
    if day and body.path and body.path[-1].dimension == leaf:
        labels.append(day.strftime('%d.%m.%Y'))
    label, unit = LABELS[body.metric]
    view = options.view
    href = link('/sales', tab={'abc': 'abc', 'elasticity': 'elasticity', 'buyouts': 'buyouts', 'price_effect': 'prices'}[view],
                period=f'{body.period.since}:{body.period.until}', provider=provider)
    drivers = {
        'abc': lambda p: abc(db, user, body.period, p, settings, body.compare or 'previous_period', matrices=False),
        'elasticity': lambda p: elasticity(db, user, body.period, p, settings, sku_id=sku),
        'buyouts': lambda p: buyouts(db, user, body.period, p, settings),
        'price_effect': lambda p: price_effects(sales.price_effects(db, user, body.period, p, sku_id=sku, evidence=True), settings),
    }

    data = drivers[view](provider)
    source = 'Загруженные данные о ценах' if view == 'price_effect' else 'Витрина продаж площадок'
    freshness_kind = 'prices' if view == 'price_effect' else 'sales'
    stale = [r for r in sources(db, user) if r.source == freshness_kind and provider in ('all', r.provider)]
    freshness = [LinkNote(text=source, href=href)] + [
        LinkNote(text='Данные устарели · ' + PROVIDERS.get(r.provider, source), href=href) for r in stale]
    def relevant(result):
        rows = result['effects' if view == 'price_effect' else 'items']
        return [r for r in rows if (not options.abc_class or r.get('abc') == options.abc_class)
                and (not options.xyz_class or r.get('xyz') == options.xyz_class)]

    rows = relevant(data)
    if body.metric == 'count' and not rows and not body.path:
        return response(body, label, unit, 0, formula=[term('Товары выбранного класса', 0, unit=unit)],
                        gaps=[gap('Товаров выбранного класса нет', href)], freshness=freshness)
    if category:
        rows = [r for r in rows if r['id'] in items and (items[r['id']].category or 'Без категории') == category]
    if sku:
        rows = [r for r in rows if r['id'] == sku]
    if day and view == 'price_effect':
        rows = [r for r in rows if r['day'] == str(day)]
    if options.provider_total and view == 'buyouts' and provider != 'all':
        row = next((r for r in data['providers'] if r['provider'] == provider), {})
        return sku_explanation(db, user, body, settings, options, provider, None, day, row, data,
                               label, unit, labels, href, freshness)
    if sku and (len(rows) <= 1 or view == 'price_effect' and day):
        row = rows[0] if rows else {}
        return sku_explanation(db, user, body, settings, options, provider, sku, day, row, data,
                               label, unit, labels, href, freshness)
    if len(body.path) == 0 and provider == 'all':
        if view in ('elasticity', 'price_effect'):
            groups = [(p, PROVIDERS[p], [r for r in rows if r['provider'] == p]) for p in ('wb', 'ozon', 'ym')]
        else:
            groups = [(p, PROVIDERS[p], relevant(drivers[view](p))) for p in ('wb', 'ozon', 'ym')]
        dimension, title = 'provider', 'Площадки'
    elif not category and not sku:
        grouped = defaultdict(list)
        for row in rows:
            category_name = items[row['id']].category if row['id'] in items else None
            grouped[category_name or 'Без категории'].append(row)
        groups = [(key, key, group) for key, group in sorted(grouped.items())]
        dimension, title = 'category', 'Категории'
    else:
        grouped = defaultdict(list)
        for row in rows:
            key = row['day'] if view == 'price_effect' and sku else row['id']
            grouped[key].append(row)
        groups = [(key, group[0]['name'] if not sku else key, group) for key, group in grouped.items()]
        dimension, title = ('day', 'Недели') if sku else ('sku', 'Товары')
    contributors = [ExplainContributor(key=key, label=name, value=len(group),
                                       attention=next((r['attention'] for r in group if r.get('attention')), None))
                    for key, name, group in groups if group]
    value = sum(r.value for r in contributors) if contributors else None
    return response(body, label if body.metric == 'count' else 'Позиции · ' + label, 'шт.', value,
                    formula=[term('Количество позиций', value, unit='шт.')], breadcrumbs=labels, freshness=freshness,
                    breakdown=ExplainBreakdown(dimension=dimension, label=title, items=contributors,
                                               reconciled=True) if contributors else None,
                    gaps=[] if contributors else [gap(data.get('effect_reason') or data.get('reason') or 'Нет данных за выбранный период', href)])


def sku_explanation(db, user, body, settings, options, provider, sku, day, row, data, label, unit, labels, href, freshness):
    from datetime import timedelta
    from ...report_schemas import ReportPeriod

    metric = body.metric
    value = value_for(row, metric)
    formula = []
    evidence_terms = []
    records = []
    source = 'Витрина продаж площадок'
    reason = data.get('reason') or data.get('effect_reason') or 'Показатель недоступен в выбранном периоде'
    breakdown = None
    if options.view == 'abc' and row and metric == 'count':
        value = Decimal(1)
        formula = [term(f'Товар класса {row["abc"] or "—"}/{row["xyz"] or "—"}', value, unit='шт.')]
        records = [ExplainRow(key=sku, label=row['name'], value=value, source=source,
                              href=link('/products/' + sku, tab='sales'), unit='шт.')]
    elif options.view == 'abc' and row:
        weeks = calc_settings.get(db, user['tenant_id'], 'abc.xyz_weeks')
        if metric in ('share', 'variation'):
            total = sum((max(value_for(r, 'revenue') or 0, 0) for r in data['items']), Decimal(0))
            cumulative_before = sum((max(value_for(r, 'revenue') or 0, 0) for r in data['items']
                                     if (-(value_for(r, 'revenue') or 0), r['id']) < (-(value_for(row, 'revenue') or 0), sku)), Decimal(0))
            formula = ([term('Выручка SKU', value_for(row, 'revenue'), unit='₽'),
                        term('Общая положительная выручка', total or None, '÷', '₽'),
                        term('Процент', 100, '×', '')] if metric == 'share' else
                       [term(f'Стандартное отклонение к средним продажам ({weeks} нед.)', value, unit='%')])
            evidence_terms = [term('Доля выручки', value_for(row, 'share'), unit='%'),
                              term('Накопленная доля до SKU', percent(cumulative_before, total), unit='%'),
                              term('Накопленная доля с SKU', percent(cumulative_before + (value_for(row, 'revenue') or 0), total), unit='%'),
                              term(f'Коэффициент вариации ({weeks} нед.)', value_for(row, 'variation'), unit='%')]
            label = f'{label} · {row["abc"] or "—"}/{row["xyz"] or "—"}'
        else:
            formula = [term('Сумма по дням', value, unit=unit)]
        date_metric = 'units' if metric in ('variation', 'units') else 'profit_known' if metric == 'profit' else 'revenue'
        window = ReportPeriod(since=body.period.until-timedelta(days=7*weeks-1), until=body.period.until) if metric == 'variation' else body.period
        facts = core.aggregate(db, user, window, ['day'], provider, metrics=[date_metric], filters={'sku': [sku]})[0]
        records = [ExplainRow(key=r['dimensions']['day'], label=row['name'],
                              value=value_for(r['metrics'], date_metric), day=r['dimensions']['day'],
                              source=source, href=href, unit='шт.' if date_metric == 'units' else '₽') for r in facts if day is None or str(day) == r['dimensions']['day']]
        if day and metric in ('revenue', 'profit', 'units'):
            value = records[0].value if len(records) == 1 else None
            formula = [term('Итог дня', value, unit=unit)]
    elif options.view == 'elasticity' and row:
        reason = row['confidence']
        formula = [term('Медиана коэффициентов ступеней', value)]
        evidence_terms = [term('Ступени цены', row['steps'], unit='шт.')]
        for before, after in zip(row['points'][::2], row['points'][1::2]):
            if day and before['day'] != str(day):
                continue
            for phase, point in (('До изменения', before), ('После изменения', after)):
                records.append(ExplainRow(key=f'{point["day"]}:{phase}', label=phase, value=point['units'],
                                          day=point['day'], source='Две недели продаж', href=href, unit='шт.'))
                formatted_day = date.fromisoformat(point['day']).strftime('%d.%m.%Y')
                evidence_terms.extend([term(f'{formatted_day} · {phase.lower()} · цена покупателя', point['price'], unit='₽'),
                                       term(f'{formatted_day} · {phase.lower()} · продажи', point['units'], unit='шт.')])
    elif options.view == 'buyouts' and row:
        reason = data['reason']
        terms = ('sales', 'orders') if metric == 'buyout' else ('returns', 'units')
        names = ('Выкупы', 'Заказы') if metric == 'buyout' else ('Возвраты', 'Продажи')
        formula = [term(name, row.get(key), '+' if index == 0 else '÷', 'шт.')
                   for index, (name, key) in enumerate(zip(names, terms))] + [term('Процент', 100, '×', '')]
        records = [ExplainRow(key=key, label=name, value=row.get(key), day=body.period.since,
                              source='Счётчики воронки за период' if metric == 'buyout' else source, href=href, unit='шт.')
                   for name, key in zip(names, terms) if row.get(key) is not None]
    elif options.view == 'price_effect' and row:
        evidence = row.get('evidence', {})
        prefix = 'units' if metric == 'units_change' else 'revenue' if metric == 'revenue_change' else 'price'
        measure = 'шт.' if prefix == 'units' else '₽'
        for phase, name in (('before', 'До изменения'), ('after', 'После изменения')):
            amount = evidence.get(f'{prefix}_{phase}')
            evidence_terms.append(term(name, amount, unit=measure))
            records.append(ExplainRow(key=phase, label=name, value=amount, day=row['day'], source='Недельные снимки цен и продаж', href=href, unit=measure))
        if prefix != 'price':
            before, after = (decimal(evidence.get(f'{prefix}_{phase}')) for phase in ('before', 'after'))
            formula = [term('Разница после и до изменения', after - before if after is not None and before is not None else None, unit=measure),
                       term('Значение до изменения', before, '÷', measure), term('Процент', 100, '×', '')]
        else:
            formula = [term('Загруженная цена', value, unit='₽')]
    if records and day is None and options.view in ('abc', 'elasticity', 'buyouts'):
        dim = 'cohort' if options.view == 'buyouts' else 'day'
        shown = defaultdict(list)
        for record in records:
            shown[record.day].append(record)
        breakdown = ExplainBreakdown(dimension=dim, label='Когорты' if dim == 'cohort' else 'Даты',
            items=[ExplainContributor(key=str(at), label=at.strftime('%d.%m.%Y'),
                                      value=sum(r.value for r in group if r.value is not None) if metric in ('revenue', 'profit', 'units') else len(group))
                   for at, group in shown.items() if at])
    return response(body, label, unit, value, formula=formula, facts=evidence_terms, breadcrumbs=labels, freshness=freshness,
                    breakdown=breakdown, rows=ExplainRows(items=records[:50], total=len(records), href=href) if records else None,
                    gaps=[gap(reason, href)] if value is None else [], attention=[row['attention']] if row.get('attention') else [])
