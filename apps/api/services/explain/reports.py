"""Trace report and sales measures to the existing aggregates and fact grain."""
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from sqlalchemy import and_, func, or_, select

from ...models import SKU
from ...report_models import FactSKUDay as Fact
from ...report_schemas import Query
from ...security import permissions
from .. import attention_rules, platform_core, reports_v3
from .common import DIMENSIONS, PROVIDERS, bad, decimal, gap, keys, link, percent, response, term
from .contracts import ExplainBreakdown, ExplainContributor, ExplainRow, ExplainRows
from .finance import notes

SYSTEM_LEVELS = ['provider', 'category', 'sku', 'day']
SPECS = {key: (label, unit) for key, label, unit, *_ in reports_v3.SPECS}
MONEY = reports_v3.FINANCIAL | {'revenue_operational', 'returns_amount'}
ZERO = Decimal(0)


def names(db, user, dimension, values):
    if dimension == 'sku':
        selected = [value for value in values if value]
        return dict(db.execute(select(SKU.id, SKU.name).where(SKU.tenant_id == user['tenant_id'],
                                                            SKU.id.in_(selected))).all())
    if dimension == 'provider':
        return PROVIDERS
    return {}


def label_for(dimension, key, labels):
    if key is None:
        return {'sku': 'Без привязки к SKU', 'category': 'Без категории'}.get(dimension, 'Без значения')
    if isinstance(key, list):
        return ', '.join(str(value) for value in key)
    if isinstance(key, dict):
        return str(key.get('label') or key.get('name') or key.get('id') or json.dumps(key, ensure_ascii=False))
    return labels.get(key, str(key))


def available_metric(cells, metric, known=False):
    return decimal(cells.get(metric, {}).get('known_value' if known else 'value'))


def fact_rows(db, user, window, filters, metric, label):
    join = Fact.__table__.outerjoin(SKU.__table__, and_(SKU.id == Fact.sku_id, SKU.tenant_id == Fact.tenant_id))
    conditions = [Fact.tenant_id == user['tenant_id'], Fact.day.between(window.since, window.until)]
    for dimension, values in filters.items():
        expr = reports_v3.expression(db, dimension)
        if dimension in ('day', 'week', 'month'):
            values = [date.fromisoformat(v) if v is not None else None for v in values]
        conditions.append(or_(expr.in_([v for v in values if v is not None]), expr.is_(None) if None in values else False))
    deps = reports_v3.DERIVED.get(metric, (metric,))
    columns = [getattr(Fact, name) for name in deps]
    query = select(Fact.id, Fact.day, Fact.provider, Fact.sku_id, Fact.offer, SKU.name, *columns).select_from(join).where(
        *conditions, or_(*(column.is_not(None) for column in columns)))
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    records = []
    for key, day, provider, sku, offer, name, *values in db.execute(query.order_by(Fact.day.desc(), Fact.id).limit(50)):
        raw = dict(zip(deps, values))
        value = reports_v3.measure(raw, {k: True for k in deps}, [metric])[metric]['value']
        records.append(ExplainRow(key=key, label=name or offer or label, day=day, value=decimal(value),
                           source=PROVIDERS.get(provider, provider) + ' · факт SKU/день',
                           href='/products/' + quote(sku, safe='') if sku else link('/sales', provider=provider,
                           period=f'{day}:{day}')))
    href = link('/sales', period=f'{window.since}:{window.until}',
                provider=(filters.get('provider') or [None])[0], sku=(filters.get('sku') or [None])[0])
    return ExplainRows(items=records, total=count, href=href)


def ai_rows(db, user, query, filters, metric):
    args = query.model_copy(update={'dimensions': [], 'filters': filters})
    table, kinds, rows = reports_v3.ai_report_rows(db, user, args, query.period)
    href = '/tables/' + quote(table.id, safe='')
    result = []
    for row in rows[:50]:
        cells = row['cells']
        try:
            value = decimal(cells.get(metric))
        except (ValueError, InvalidOperation):
            value = None
        if value is not None and not value.is_finite():
            value = None
        if value is not None and kinds[metric] == 'money':
            value /= 100
        day = cells.get(query.date_column) if query.date_column else None
        result.append(ExplainRow(key=row['id'], label=row.get('title') or 'Строка таблицы', value=value,
                                 day=day, source=table.name, href=link(href, row=row['id'])))
    return ExplainRows(items=result, total=len(rows), href=href)


def path_key(source, value):
    return value if source == 'system' else json.dumps(value, ensure_ascii=False, sort_keys=True)


def ratio_parts(metric, cells, *, known=False):
    dependencies = reports_v3.DERIVED.get(metric)
    if not dependencies or metric == 'buyout_rate':
        return None
    values = [available_metric(cells, dep, known) for dep in dependencies]
    if metric == 'average_price':
        a, b, count = values
        return (a+b if a is not None and b is not None else None, count)
    return tuple(values)


def report_adapter(db, user, body, settings, *, sales=False, operational=False):
    keys(body, {'report_source', 'dimensions', 'filters', 'date_column', 'known', 'selection'})
    source = body.filters.get('report_source', 'system')
    if not isinstance(source, str) or (sales and source != 'system'):
        bad()
    query_filters = body.filters.get('filters', {})
    dimensions = body.filters.get('dimensions', [])
    selection = body.filters.get('selection', {})
    known = body.filters.get('known', False)
    if not isinstance(query_filters, dict) or not isinstance(dimensions, list) or not isinstance(selection, dict) or type(known) is not bool:
        bad()
    metric = 'revenue_operational' if operational and body.metric == 'revenue' else body.metric
    compare = body.compare
    adjustments = reports_v3.DERIVED.get(metric, ()) if source == 'system' and metric != 'buyout_rate' else ()
    try:
        query = Query(source=source, metrics=list(dict.fromkeys([metric, *adjustments])),
                      dimensions=dimensions, filters=query_filters, period=body.period,
                      compare=compare, date_column=body.filters.get('date_column'))
    except ValueError as error:
        bad(str(error))
    if sales:
        platform_core.authorize(user, 'tasks.read' if operational else 'sales.read')
        if metric not in SPECS or (set(query.dimensions) | set(query.filters)) - reports_v3.DIMENSIONS.keys():
            bad()
        if any(value is not None and not isinstance(value, str) for values in query.filters.values() for value in values):
            bad('Значения системного фильтра: строка или null')
        label, unit = SPECS[metric]
        available = {key: DIMENSIONS.get(key, name) for key, name in reports_v3.DIMENSIONS.items() if key != 'warehouse'}
    else:
        catalog = reports_v3.catalog(db, user, source)
        specs = {spec['key']: spec for spec in catalog['metrics']}
        if metric not in specs:
            if source != 'system' or metric not in SPECS or 'finance.read' in permissions(user) or metric not in MONEY:
                bad()
            label, unit = SPECS[metric]
        else:
            label, unit = specs[metric]['name'], specs[metric]['unit']
        available = {r['key']: r['name'] for r in catalog['dimensions'] if r.get('available', True)}
    if (set(query.filters) | set(query.dimensions) | set(selection)) - set(available):
        bad('Неизвестное измерение или фильтр')
    if source == 'system' and 'finance.read' not in permissions(user) and metric in MONEY:
        return response(body, label, unit, None, hidden=True, gaps=[gap(platform_core.REDACTED)])
    if not sales:
        reports_v3.validate(db, user, query)

    filters = {**query.filters}
    for name, value in selection.items():
        if source == 'system' and value is not None and not isinstance(value, str):
            bad('Некорректное значение измерения')
        if name in filters and value not in filters[name]:
            bad('Ячейка вне исходного фильтра')
        filters[name] = [value]
    dimensions = SYSTEM_LEVELS if source == 'system' else list(available)
    levels = [key for key in dimensions if key not in filters]
    breadcrumbs = []
    for index, step in enumerate(body.path):
        if index >= len(levels) or step.dimension != levels[index]:
            bad()
        try:
            value = step.key if source == 'system' else json.loads(step.key)
        except (ValueError, TypeError):
            bad()
        breadcrumbs.append(label_for(step.dimension, value, names(db, user, step.dimension, [value]) if source == 'system' else {}))
        filters[step.dimension] = [value]
    next_dimension = levels[len(body.path)] if len(body.path) < len(levels) else None
    from .. import sales_settlement
    limit = None
    if sales and metric in {'revenue', 'revenue_operational', 'units', 'orders', 'orders_units', 'returns'}:
        limits = sales_settlement.cutoffs(db, user['tenant_id'])
        selected = filters.get('provider') or limits.keys()
        limit = min(sales_settlement.cutoff(limits, p) for p in selected)
    selected_days = [d for d in filters.get('day', []) if d]
    end = min(str(body.period.until), max(selected_days)) if selected_days else str(body.period.until)
    provisional = limit is not None and end > str(limit)
    if provisional:
        compare = None
    previous_period = reports_v3.previous_period(body.period, compare)

    def run(group, criteria, period):
        if source == 'system':
            args = query.model_copy(update={'dimensions': group, 'filters': criteria})
            return reports_v3.system_aggregate(db, user, args, period)
        if source.startswith('ai_table:'):
            return reports_v3.ai_aggregate(db, user, query.model_copy(update={'dimensions': group, 'filters': criteria}), period)
        result = reports_v3.query(db, user, query.metrics, group, criteria, period, source=source,
                                  date_column=query.date_column, limit=1000, _marginals=False)
        return result['rows'], result['totals']

    if body.path:
        # A valid dimension with a key that has no rows is a bad path. This
        # query uses all selected filters so paths cannot cross organizations.
        hit, _ = run([body.path[-1].dimension], filters, body.period)
        if not hit:
            bad()
    current, total = run([next_dimension] if next_dimension else [], filters, body.period)
    old_filters = filters
    if previous_period:
        def align(key, value):
            if value is None:
                return None
            try:
                selected = date.fromisoformat(value)
            except (ValueError, TypeError):
                bad('Некорректная дата в пути')
            if key == 'day':
                aligned = reports_v3.comparison_date(selected, body.period, previous_period, compare)
            elif key == 'month' or reports_v3.whole_months(body.period) or compare == 'previous_year':
                months = (previous_period.since.year-body.period.since.year)*12+previous_period.since.month-body.period.since.month
                aligned = reports_v3.shift_month(selected, months)
            else:
                aligned = selected + previous_period.since - body.period.since
            if key == 'week' and aligned:
                aligned -= timedelta(days=aligned.weekday())
            return str(aligned) if aligned else None
        align_dimensions = set(selection) | {step.dimension for step in body.path}
        old_filters = {key: [align(key, v) for v in values] if key in align_dimensions & {'day', 'week', 'month'} else values for key, values in filters.items()}
    old, before = run([next_dimension] if next_dimension else [], old_filters, previous_period) if previous_period else ([], {'metrics': {}})
    value, previous = (available_metric(row['metrics'], metric, known) for row in (total, before))
    cell = total['metrics'][metric]
    href = link('/sales' if sales else '/reports', period=f'{body.period.since}:{body.period.until}',
                provider=(filters.get('provider') or [None])[0])
    problems = [gap(cell['reason'], href)] if cell.get('reason') else []
    if provisional:
        problems.append(gap('Данные дополняются. Сравнение будет доступно после загрузки последних дней.', href))
    formula = [term('Итог по выбранным данным', value)]
    parts = ratio_parts(metric, total['metrics'], known=known) if source == 'system' else None
    old_parts = ratio_parts(metric, before['metrics'], known=known) if parts else None
    if parts:
        numerator, denominator = parts
        labels = {'margin': ('Валовая прибыль', 'Выручка'), 'drr': ('Расходы на рекламу', 'Выручка'),
                  'average_price': ('Оперативная выручка до возвратов', 'Проданные единицы')}
        a, b = labels[metric]
        formula = [term(a, numerator, unit='₽'), term(b, denominator, '÷', 'шт' if metric == 'average_price' else '₽')]
        if unit == '%':
            formula.append(term('Перевод в проценты', 100, '×', ''))
    breakdown, records = None, None
    sku_id = attention_rules.scope(filters, 'sku') if source == 'system' else None
    dimension_skus = {row['dimensions'][next_dimension] for row in current} if source == 'system' and next_dimension == 'sku' else set()
    sku_ids = (dimension_skus | {sku_id}) - {None} if metric in {'margin', 'drr'} else set()
    categories = attention_rules.sku_categories(db, user, sku_ids)
    policies = attention_rules.policy_targets(db, user, sku_ids) if metric == 'margin' else {}

    def signal(amount, old_amount, dimensions):
        if known:
            return None
        if source != 'system':
            return attention_rules.metric_attention(settings, metric, amount, old_amount)
        sku = dimensions.get('sku', sku_id)
        return attention_rules.metric_attention(settings, metric, amount, old_amount,
            provider=dimensions.get('provider', attention_rules.scope(filters, 'provider')),
            category=dimensions.get('category', attention_rules.scope(filters, 'category') or categories.get(sku)),
            policy=policies.get(sku))

    if current and next_dimension:
        old_map = {path_key(source, r['dimensions'][next_dimension]): r['metrics'] for r in old}
        titles = names(db, user, next_dimension, [r['dimensions'][next_dimension] for r in current]) if source == 'system' else {}
        contributors = []
        for row in current:
            key = row['dimensions'][next_dimension]
            item_value = available_metric(row['metrics'], metric, known)
            old_value = align(next_dimension, key) if source == 'system' and previous_period and next_dimension in ('day', 'week', 'month') else key
            old_key = path_key(source, old_value)
            item_previous = available_metric(old_map.get(old_key, {}), metric, known)
            inputs = ratio_parts(metric, row['metrics'], known=known) if parts else None
            previous_inputs = ratio_parts(metric, old_map.get(old_key, {}), known=known) if parts else None
            contribution = None
            if inputs and previous_inputs and inputs[0] is not None and previous_inputs[0] is not None and parts[1] and old_parts[1]:
                contribution = (inputs[0]/parts[1] - previous_inputs[0]/old_parts[1]) * (100 if unit == '%' else 1)
            encoded = path_key(source, key)
            contributors.append(ExplainContributor(key=encoded, label=label_for(next_dimension, key, titles),
                next=encoded is None or len(encoded) <= 256,
                value=item_value, share=None if parts else percent(item_value, value),
                delta=item_value - item_previous if item_value is not None and item_previous is not None else None,
                numerator=inputs[0] if inputs else None, denominator=inputs[1] if inputs else None,
                contribution=contribution, attention=signal(item_value, item_previous, row['dimensions'])))
        known_sum = sum((r.value for r in contributors if r.value is not None), ZERO)
        reconciled = known_sum == value and all(r.value is not None for r in contributors) if not parts and value is not None else None
        breakdown = ExplainBreakdown(dimension=next_dimension, label=available[next_dimension], items=contributors, reconciled=reconciled)
        if not parts and reconciled and value is not None and next_dimension in ('day', 'week', 'month'):
            # Days without data are not rows, so the formula names the grain, not a count of calendar days.
            formula = [term({'day': 'Сумма по дням', 'week': 'Сумма по неделям', 'month': 'Сумма по месяцам'}[next_dimension], value)]
        elif not parts and reconciled and value is not None:
            ranked = sorted(contributors, key=lambda r: abs(r.value), reverse=True)
            formula = [term(r.label, abs(r.value), '−' if r.value < 0 else '+') for r in ranked[:10]]
            if len(ranked) > 10:
                remaining = sum((r.value for r in ranked[10:]), ZERO)
                formula.append(term('Прочие', abs(remaining), '−' if remaining < 0 else '+'))
        if reconciled is False:
            problems.append(gap('Разрез содержит неполные значения. Проверьте покрытие и суммы, не распределённые по SKU.', href))
    elif source.startswith('ai_table:'):
        records = ai_rows(db, user, query, filters, metric)
    elif source == 'system' and metric != 'buyout_rate':
        records = fact_rows(db, user, body.period, filters, metric, label)
    else:
        problems.append(gap('Источник отчёта не предоставляет построчную расшифровку в этом разрезе', href))
    date_range = [Fact.tenant_id == user['tenant_id'], Fact.day.between(body.period.since, body.period.until)]
    if filters.get('provider'):
        date_range.append(Fact.provider.in_(filters['provider']))
    latest = db.scalar(select(func.max(Fact.updated_at)).where(*date_range)) if source == 'system' else None
    warning = signal(value, previous, {})
    display_filters = [available[key] + ' · ' + ', '.join(label_for(key, v, names(db, user, key, values) if source == 'system' else {}) for v in values)
                       for key, values in {**query.filters, **{k: [v] for k, v in selection.items()}}.items() if values]
    return response(body, label, unit, value, previous=previous, previous_period=previous_period, filters=display_filters,
                    breadcrumbs=breadcrumbs, formula=formula, breakdown=breakdown, rows=records,
                    freshness=notes('Витрина продаж и начислений площадок' if source == 'system' else 'Источник отчёта', href, latest),
                    gaps=problems, attention=[warning] if warning else [])
