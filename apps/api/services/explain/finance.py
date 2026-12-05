"""Finance explanations use the existing month, ledger and economics projections."""
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import quote
from decimal import Decimal

from fastapi import HTTPException

from ...security import permissions
from .. import (attention_rules, cash_ledger, expense_structure, expense_suggestions, platform_core,
                platform_finance, platform_snapshots, pnl, pnl_breakdown,
                product_economics, reports_v3)
from .common import bad, decimal, delta, gap, keys, link, month, percent, response, take_path, term
from .contracts import ExplainBreakdown, ExplainContributor, LinkNote, ExplainRow, ExplainRows

ZERO = Decimal(0)


def plural(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 14: return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def items(dimension, label, records, total, *, reconcile=True):
    result = [ExplainContributor(key=key, label=name, value=value, share=percent(value, total) if reconcile else None,
                   delta=delta(value, previous), next=forward) for key, name, value, previous, forward in records]
    known = [r.value for r in result if r.value is not None]
    complete = (sum(known, ZERO) == total) if reconcile and total is not None and known else None
    return ExplainBreakdown(dimension=dimension, label=label, items=result, reconciled=complete)


def notes(source, href=None, updated=None):
    return [LinkNote(text=source, href=href, updated_at=updated)]


def ledger_row(row, value):
    return ExplainRow(key=row.id, label=row.counterparty or row.category or 'Операция', value=value, day=row.day,
               source='Журнал операций', href=link('/finance/expenses', tab='journal', operation=row.id,
               **{'from': row.day, 'to': row.day}))


def pnl_entry(report, metric):
    total = next((r for r in report['totals'] if r['key'] == metric), None)
    row = next((r for r in report['rows'] if r['code'] == metric), None)
    return row, total


def pnl_value(row, total):
    if row is not None:
        return decimal(row['amount'])
    return decimal(total['amount'] or (total['draft_amount'] if total['known_count'] else None)) if total else None


def pnl_adapter(db, user, body, settings):
    platform_core.authorize(user, 'finance.read')
    keys(body, {'fresh', 'measure', 'stage'})
    fresh = body.filters.get('fresh', False)
    field = body.filters.get('measure', 'actual')
    if type(fresh) is not bool or field not in ('actual', 'plan', 'difference'):
        bad()
    period = month(body)
    loader = pnl.report if fresh else platform_finance.source_month
    report = loader(db, user, period)
    stage = body.filters.get('stage')
    allowed = None
    if stage and stage != 'result':
        allowed = next((kinds for code, _, kinds in platform_finance.WATERFALL_GROUPS if code == stage), None)
        if allowed is None or body.metric != 'before_tax' or field != 'actual':
            bad()
    row, total = pnl_entry(report, body.metric)
    if row is None and total is None:
        bad()
    entry = row or total
    path = list(body.path)
    if field != 'actual' and path:
        bad()
    actual = pnl_value(row, total)
    planned = decimal(entry.get('plan'))
    value = actual if field == 'actual' else planned if field == 'plan' else delta(actual, planned)
    if allowed:
        value = decimal(next(r for r in platform_finance.waterfall_groups(report) if r['code'] == stage)['amount'])
    old_window = reports_v3.previous_period(body.period, body.compare)
    old_report = loader(db, user, old_window.since.strftime('%Y-%m')) if old_window else None
    before_row, before_total = pnl_entry(old_report, body.metric) if old_report else (None, None)
    before_entry = before_row or before_total or {}
    old_actual, old_plan = pnl_value(before_row, before_total), decimal(before_entry.get('plan'))
    previous = old_actual if field == 'actual' else old_plan if field == 'plan' else delta(old_actual, old_plan)
    if old_report and allowed:
        previous = decimal(next(r for r in platform_finance.waterfall_groups(old_report) if r['code'] == stage)['amount'])
    breadcrumbs = []
    breakdown, rows = None, None
    gaps = [gap(i['title'], i.get('href')) for i in entry.get('issues', [])]
    source = notes('Месячный P&L', link('/finance/pnl', month=period), report.get('computed_at'))
    formula = []
    if field == 'difference':
        formula = [term('Факт', actual), term('План', planned, '−')]
    elif field == 'plan':
        formula = [term('Утверждённый план', planned)]
    elif total and not path:
        codes = set(total['row_codes'])
        old_lookup = {r['code']: r for r in old_report['rows']} if old_report else {}
        parts = [(r, decimal(r['amount']), decimal(old_lookup.get(r['code'], {}).get('amount')))
                 for r in report['rows'] if r['code'] in codes and (not allowed or r['group'] in allowed) and r.get('contributing', True)]
        formula = [term(r['label'], amount, '+' if r['sign'] == 1 else '−') for r, amount, _ in parts]
        breakdown = items('article', 'Статьи P&L', [
            (r['code'], r['label'], amount*r['sign'] if amount is not None else None,
             old*r['sign'] if old is not None else None, True) for r, amount, old in parts], value)
        gaps += [gap(r['label'] + ' · ' + (r['issues'][0]['title'] if r['issues'] else 'требует подтверждения'),
                       (r['issues'][0].get('href') if r['issues'] else None)) for r, _, _ in parts if not r['complete']]
    else:
        if total:
            step = path.pop(0)
            if step.dimension != 'article' or step.key not in total['row_codes']:
                bad()
            row, _ = pnl_entry(report, step.key)
            before_row, _ = pnl_entry(old_report, step.key) if old_report else (None, None)
            if row is None or (allowed and row['group'] not in allowed):
                bad()
            breadcrumbs.append(row['label'])
        entry = row
        value = decimal(row['amount'])
        previous = decimal(before_row['amount']) if before_row else None
        mode = row['manual']['mode']
        order = take_path(path, ['basis', 'category'] if mode == 'add' else ['category'] if mode == 'auto' else [])
        auto = decimal(row['auto']['amount'])
        manual = decimal(row['manual']['amount'])
        if not order:
            if mode != 'replace':
                formula.append(term('Автоматическое основание', auto))
            if mode in ('replace', 'add'):
                formula.append(term('Ручная строка', manual))
            if mode == 'add':
                breakdown = items('basis', 'Основания', [
                    ('automatic', 'Автоматическое основание', auto, None, True),
                    ('manual', 'Ручная строка', manual, None, True)], value)
        if order and mode == 'add':
            if order[0] not in ('automatic', 'manual') or (order[0] == 'automatic' and mode == 'replace') or (order[0] == 'manual' and mode == 'auto'):
                bad()
            value, previous = (manual, None) if order[0] == 'manual' else (auto, None)
            breadcrumbs.append('Ручная строка' if order[0] == 'manual' else 'Автоматическое основание')
            formula = [term(breadcrumbs[-1], value)]
        if (order and mode == 'add' and order[0] == 'manual') or (mode == 'replace' and not order):
            if len(order) > 1:
                bad()
            detail = link('/finance/pnl/manual', month=period) + '#pnl-field-' + row['code']
            rows = ExplainRows(items=[ExplainRow(key=row['code'], label=row['manual'].get('source_note') or 'Ручная строка',
                                   value=manual, source='Ручной ввод', href=detail)] if manual is not None else [],
                        total=int(manual is not None), href=detail)
        elif breakdown is None:
            selected = order[-1] if order and path[-1].dimension == 'category' else None
            # Keep live operation details aligned with the screen snapshot.
            try:
                detail = pnl_breakdown._breakdown(db, user, period, row['code'], selected, 0, 50, data=report)
            except HTTPException as error:
                if error.status_code == 404:
                    bad()
                raise
            if detail['frozen']:
                if selected is not None:
                    bad()
                gaps.append(gap(detail['notice']))
            groups = detail['categories']
            if selected is not None:
                group = next((r for r in groups if r['code'] == selected), None)
                if group is None:
                    bad()
                breadcrumbs.append(group['label'])
                value, previous = decimal(group['amount']), None
                formula = [term(group['label'], value)]
                if group.get('protected'):
                    gaps.append(gap('Операции доступны сотрудникам с правом на зарплатные данные'))
                else:
                    rows = ExplainRows(items=[ExplainRow(key=r['id'], label=r['label'], value=decimal(r['amount']),
                        day=r.get('paid_on'), source={'cash': 'Журнал операций', 'expense_request': 'Заявка'}.get(r['type'], 'Сводка источника'),
                        href=r.get('href')) for r in group['items']], total=group['count'],
                        href=group.get('href') or link('/finance/expenses', tab='journal', pnl_code=row['code'],
                                                     **{'from': report['since'], 'to': report['until']}))
            elif groups:
                breakdown = items('category', 'Категории источника', [
                    (r['code'], r['label'], decimal(r['amount']), None, True) for r in groups], value)
                if breakdown.reconciled is False:
                    gaps.append(gap('Детализация источников не сходится с сохранённой суммой строки'))
                unknown = sum(1 for r in breakdown.items if r.value is None)
                if unknown:
                    gaps.append(gap(f'У {unknown} {plural(unknown, "позиции", "позиций", "позиций")} сумма не определена — в итог строки они не вошли'))
    if total and body.path and row and row['sign'] == -1:
        value = -value if value is not None else None
        previous = -previous if previous is not None else None
        for part in formula:
            part.operator = '−' if part.operator == '+' else '+'
        if breakdown:
            for part in breakdown.items:
                part.value = -part.value if part.value is not None else None
                part.share = percent(part.value, value)
        if rows:
            for item in rows.items:
                item.value = -item.value if item.value is not None else None
    if value is None and not gaps:
        gaps.append(gap('Нет данных за выбранный период'))
    if body.path and breadcrumbs:
        label = breadcrumbs[-1]
    else:
        label = next((label for code, label, _ in platform_finance.WATERFALL_GROUPS if code == stage), entry['label'])
    rule = attention_rules.metric_attention(settings, body.metric, value, previous) if not body.path and not allowed else None
    if body.source == 'budget' and field == 'actual' and row and row['sign'] == -1 and planned and value is not None:
        rule = attention_rules.evaluate(settings, 'budget', value * 100 / planned)
    return response(body, label, '₽', value, previous=previous, previous_period=old_window, breadcrumbs=breadcrumbs,
                    formula=formula, breakdown=breakdown, rows=rows, gaps=gaps, freshness=source,
                    attention=[rule] if rule else [])


def expense_summary(db, user, body, settings):
    period = month(body)
    selected = take_path(body.path, ['category', 'counterparty'])
    summary = expense_suggestions.summary(db, user, period)
    metric = body.metric
    count = metric == 'unresolved'
    if metric not in ('expense_total', 'unresolved', 'expense_category'):
        bad()
    query = expense_suggestions.period_query(db, user, period)
    records = list(db.scalars(query.where(expense_suggestions.needs_review()) if count else query))
    category = body.filters.get('category')
    if category is not None and not isinstance(category, str):
        bad()
    if category == '':
        top = {r['category_code'] for r in summary['items'] if r['category_code']}
        records = [r for r in records if (r.category_code or 'unclassified') not in top]
    elif category is not None:
        records = [r for r in records if (r.category_code or 'unclassified') == category]
    labels = {r['category_code']: r['label'] for r in summary['items']}
    groups = defaultdict(list)
    for row in records:
        groups[row.category_code or 'unclassified'].append(row)
    breadcrumbs = []
    if selected:
        if selected[0] not in groups:
            bad()
        records = groups[selected[0]]
        breadcrumbs.append(labels.get(selected[0], records[0].category or 'Без статьи'))
        groups = defaultdict(list)
        for row in records:
            groups[row.counterparty or ''].append(row)
        if len(selected) == 2:
            if selected[1] not in groups:
                bad()
            records = groups[selected[1]]
            breadcrumbs.append(selected[1] or 'Без контрагента')
    def amount(entries):
        return Decimal(len(entries)) if count else sum((e.amount for e in entries), ZERO)
    value = amount(records) if records or count else None
    old_window = reports_v3.previous_period(body.period, body.compare)
    previous = None
    if old_window and metric == 'expense_total' and not selected and category is None:
        old = expense_suggestions.summary(db, user, old_window.since.strftime('%Y-%m'))
        previous = old['amount'] if old['has_data'] else None
    href = link('/finance/expenses', tab='review' if count else 'journal',
                category=selected[0] if selected else category, q=selected[1] if len(selected) > 1 else None,
                **{'from': body.period.since, 'to': body.period.until})
    breakdown = items('category' if not selected else 'counterparty',
        'Статьи' if not selected else 'Контрагенты', [
        (key, labels.get(key, entries[0].category or 'Без статьи') if not selected else key or 'Без контрагента',
         amount(entries), None, True) for key, entries in groups.items()], value) if len(selected) < 2 and groups else None
    rules = [attention_rules.evaluate(settings, 'expense_review', (date.today() - r.day).days)
             for r in records if r.review or r.kind == 'unclassified']
    rules = [rule for rule in rules if rule]
    label = (breadcrumbs[-1] if breadcrumbs else labels.get(category)) or ('Расходы на проверку' if count else 'Расходы по журналу')
    return response(body, label, 'шт' if count else '₽', value, breadcrumbs=breadcrumbs,
                    previous=previous, previous_period=old_window, breakdown=breakdown,
                    rows=ExplainRows(items=[ledger_row(r, 1 if count else r.amount) for r in records[:50]],
                              total=len(records), href=href) if breakdown is None else None,
                    formula=[term('Расходы в выбранном наборе', value)], freshness=notes('Журнал операций', href),
                    gaps=[] if records else [gap('Нет операций за выбранный период', href)],
                    attention=[max(rules, key=lambda r: r.actual)] if rules else [])


def cash_adapter(db, user, body, settings):
    platform_core.authorize(user, 'finance.read')
    keys(body, {'account', 'view', 'key'})
    view = body.filters.get('view', 'expenses')
    if view == 'expenses':
        return expense_summary(db, user, body, settings) if 'account' not in body.filters else expense_summary(
            db, user, body.model_copy(update={'filters': {**body.filters, 'category': body.filters['account']}}), settings)
    if view == 'structure':
        take_path(body.path, [])
        data = expense_structure.report(db, user, body.period.since, body.period.until)
        row = next((r for r in data['rows'] + data['group_totals'] if r['key'] == body.filters.get('key')), None)
        field = body.metric
        if row:
            if field not in ('amount', 'share', 'per_unit'):
                bad()
            value, label = row.get(field), row['label']
        elif field in data['total'] and field in ('revenue', 'units', 'profit_net', 'profit_net_known', 'profit_net_share'):
            value, label = data['total'][field], {'revenue': 'Выручка', 'units': 'Продажи', 'profit_net': 'Прибыль',
                'profit_net_known': 'Известная прибыль', 'profit_net_share': 'Маржа'}[field]
        else:
            bad()
        unit = '%' if field in ('share', 'profit_net_share') else 'шт' if field == 'units' else '₽'
        return response(body, label, unit, value, formula=[term(label, value)],
                        freshness=notes(row.get('source') or 'Структура расходов' if row else 'Структура расходов'),
                        gaps=[gap(r.get('title', 'Неполный источник'), r.get('href')) for r in data['quality']])
    if view != 'dds':
        bad()
    account = body.filters.get('account')
    if account is not None and not isinstance(account, str):
        bad()
    period = body.period
    data = cash_ledger.cashflow(db, user, period.since, period.until)
    metric = body.metric
    fields = {'opening': 'Остаток на начало', 'closing': 'Остаток на конец', 'calculated_closing': 'Расчётный остаток',
              'income': 'Поступления', 'payments': 'Платежи', 'transfers': 'Переводы',
              'planned_30': 'План на 30 дней', 'planned_60': 'План на 60 дней'}
    if metric not in fields:
        bad()
    selected = take_path(body.path, ([] if account else ['account']) + ['month'])
    if not account and selected:
        account, selected = selected[0], selected[1:]
    accounts = [r for r in data if not account or account == r['code']]
    if account and not accounts:
        bad()
    def value_for(row):
        if metric in row:
            return decimal(row[metric])
        values = [decimal(r[metric]) for r in row['months']]
        return sum(values, ZERO) if values else None
    value, breakdown, rows = None, None, None
    values = [value_for(r) for r in accounts]
    if values and all(v is not None for v in values):
        value = sum(values, ZERO)
    if not account and accounts:
        breakdown = items('account', 'Счета', [(r['code'], r['name'], value_for(r), None, True) for r in accounts], value)
    if account and accounts and metric in ('income', 'payments', 'transfers'):
        months = accounts[0]['months']
        if selected:
            picked = next((m for m in months if m['period'] == selected[0]), None)
            if picked is None:
                bad()
            value = decimal(picked[metric])
            from sqlalchemy import func
            row = cash_ledger.Entry
            query = cash_ledger.visible_query(db, user).where(row.account == account, row.planned.is_(False),
                row.day >= max(period.since, date.fromisoformat(accounts[0]['opening_on'])), row.day <= period.until,
                row.day >= date.fromisoformat(selected[0]), row.day < (date.fromisoformat(selected[0]) + timedelta(days=32)).replace(day=1))
            if metric == 'transfers':
                query = query.where(row.kind == 'transfer')
            else:
                query = query.where(row.kind != 'transfer', row.direction == ('in' if metric == 'income' else 'out'))
            count = db.scalar(query.with_only_columns(func.count(row.id)).order_by(None))
            movements = db.scalars(query.order_by(row.day, row.id).limit(50))
            rows = ExplainRows(items=[ledger_row(r, -r.amount if metric == 'transfers' and r.direction == 'out' else r.amount)
                for r in movements], total=count, href=link('/finance/expenses', tab='journal', account=account))
        else:
            breakdown = items('month', 'Месяцы', [(r['period'], r['period'][:7], decimal(r[metric]), None, True) for r in months], value)
    elif selected:
        bad()
    return response(body, fields[metric], '₽', value, breakdown=breakdown, rows=rows,
                    formula=[term(fields[metric], value)], freshness=notes('Движение денег по журналу'),
                    gaps=[] if value is not None else [gap('Нет подтверждённого остатка или движения по счёту')])


def unit_adapter(db, user, body, settings):
    platform_core.authorize(user, 'finance.read')
    keys(body, {'offer'})
    take_path(body.path, [])
    period = month(body)
    offer_id = body.filters.get('offer')
    if not isinstance(offer_id, str):
        bad()
    labels = {'price': 'Цена', 'unit_cost': 'Себестоимость', 'expenses': 'Расходы на единицу',
              'profit': 'Прибыль на единицу', 'margin': 'Маржа', 'actual.units': 'Продажи за месяц',
              'actual.revenue': 'Выручка за месяц', 'actual.profit': 'Прибыль за месяц'}
    if body.metric not in labels:
        bad()
    snapshot = platform_snapshots.read(db, user, 'product_economics', {'month': period},
                                       lambda: product_economics.sources(db, user, period))
    row = next((i for i in snapshot['items'] if i['offer_id'] == offer_id), None)
    if row is None:
        raise HTTPException(404, 'Позиция не найдена')
    metric = body.metric
    value = row['actual'].get(metric[7:]) if metric.startswith('actual.') else row.get(metric)
    formula = [term(labels[metric], value)]
    if metric == 'profit' and value is not None:
        formula = [term('Цена', row['price']), term('Себестоимость', row['unit_cost'], '−'),
                   term('Расходы', row['expenses'], '−')]
        known = decimal(row['price']) - decimal(row['unit_cost']) - decimal(row['expenses'])
        if known != decimal(value):
            # Core prices each component for display after computing the result.
            formula.append(term('Округление до копеек', decimal(value) - known))
    elif metric == 'margin' and value is not None:
        formula = [term('Прибыль на единицу', row['profit'], unit='₽'), term('Цена', row['price'], '÷', '₽'),
                   term('Перевод в проценты', 100, '×', '')]
    href = '/products/' + quote(row['sku_id'], safe='') + '?tab=economics'
    rule = None
    if metric in ('margin', 'profit'):
        sku_ids = {row['sku_id']}
        rule = attention_rules.unit_signal(settings, row, attention_rules.sku_categories(db, user, sku_ids),
                                           attention_rules.policy_targets(db, user, sku_ids))
    return response(body, labels[metric], '%' if metric == 'margin' else 'шт' if metric == 'actual.units' else '₽',
                    value, filters=[row['name'], row['account']], formula=formula,
                    rows=ExplainRows(items=[ExplainRow(key='price', label='Снимок цены · ' + row['name'], value=decimal(row['price']),
                    day=row.get('price_day'), source='Снимок цены площадки', href=href)], total=1, href=href) if row.get('price_day') else None,
                    freshness=notes('Данные цены и финансовых начислений площадки', href, snapshot.get('computed_at')),
                    gaps=[gap(r['label'], r['href']) for r in row['actions']], attention=[rule] if rule else [])


def marketplace_finance(db, user, body, settings):
    platform_core.authorize(user, 'finance.read')
    if body.filters.get('view') == 'fees':
        return fees_adapter(db, user, body)
    if body.filters.get('view') == 'payouts':
        return payouts_adapter(db, user, body)
    keys(body, {'provider'})
    provider = body.filters.get('provider', 'all')
    if provider not in ('all', 'wb', 'ozon', 'ym'):
        bad()
    from .. import insight_analyses
    selected = take_path(body.path, [] if provider != 'all' else ['provider'])
    if selected:
        provider = selected[0]
        if provider not in ('wb', 'ozon', 'ym'):
            bad()
    data = insight_analyses.margins(db, user, body.period, provider)
    return channel_margins(body, data, provider, settings)


def channel_margins(body, data, provider, settings):
    from .common import PROVIDERS
    labels = {'revenue': 'Выручка площадок', 'profit': 'Прибыль площадок', 'margin': 'Маржа площадок',
              'cost': 'Расходы площадок', 'payout': 'Выплаты площадок', 'fees': 'Удержания площадок'}
    metric = body.metric
    if metric not in labels or (data and metric not in data[0]):
        bad()
    def get(row):
        cell = row.get(metric)
        return decimal(cell.get('value')) if isinstance(cell, dict) else decimal(cell)
    values = [get(r) for r in data]
    value = values[0] if len(values) == 1 else sum(values, ZERO) if values and metric != 'margin' and all(v is not None for v in values) else None
    rule = attention_rules.metric_attention(settings, metric, value)
    return response(body, labels[metric], '%' if metric == 'margin' else '₽', value,
                    formula=[term(labels[metric], value)],
                    breakdown=items('provider', 'Площадки', [
                        (r['id'], PROVIDERS.get(r['id'], r['id']), get(r), None, True) for r in data],
                        value, reconcile=metric != 'margin') if provider == 'all' and data else None,
                    gaps=[] if value is not None else [gap('Нет полного финансового отчёта для выбранной метрики')],
                    attention=[rule] if rule else [], freshness=notes('Финансовые отчёты площадок', '/finance'))


def budget_adapter(db, user, body, settings):
    if body.period.since.month == body.period.until.month and body.period.since.year == body.period.until.year:
        return pnl_adapter(db, user, body, settings)
    platform_core.authorize(user, 'finance.read')
    keys(body, {'measure'})
    field = body.filters.get('measure', 'actual')
    if field not in ('actual', 'plan', 'difference') or not reports_v3.whole_months(body.period):
        bad()
    since, until = body.period.since.strftime('%Y-%m'), body.period.until.strftime('%Y-%m')
    data = pnl.period(db, user, since, until)
    label = next((row['label'] for row in data['stages'] + data['rows']
                  if row.get('key', row.get('code')) == body.metric), None)
    if label is None:
        bad()
    table = 'totals' if body.metric in data['total']['totals'] else 'rows'

    def amount(entry):
        if not entry:
            return None
        fact = decimal(entry.get('amount') or entry.get('draft_amount'))
        plan = decimal(entry.get('plan'))
        return fact if field == 'actual' else plan if field == 'plan' else delta(fact, plan)

    if body.path:
        selected = body.path[0]
        if selected.dimension != 'month' or selected.key not in {row['month'] for row in data['months']}:
            bad()
        first, last = pnl.month_dates(selected.key)
        result = pnl_adapter(db, user, body.model_copy(update={
            'path': body.path[1:], 'period': type(body.period)(since=first, until=last), 'filters': {'measure': field, 'fresh': True},
        }), settings)
        result.breadcrumbs.insert(0, selected.key)
        return result
    value = amount(data['total'][table].get(body.metric))
    values = [(row['month'], amount(row[table].get(body.metric))) for row in data['months']]
    return response(body, label, '₽', value, formula=[term(key, val) for key, val in values],
                    breakdown=items('month', 'Месяцы', [(key, key, val, None, True) for key, val in values if val is not None], value),
                    freshness=notes('Бюджет и месячный P&L', '/finance/budget'),
                    gaps=[gap('Не все месяцы содержат подтверждённый факт и план')] if any(v is None for _, v in values) else [])


def fees_adapter(db, user, body):
    from .. import platform_finance_advanced as advanced
    keys(body, {'view', 'provider', 'q', 'category', 'article', 'sku'})
    provider = body.filters.get('provider', 'wb')
    q, category = body.filters.get('q', ''), body.filters.get('category', '')
    if provider not in ('wb', 'ozon') or not isinstance(q, str) or len(q) > 200 or not isinstance(category, str):
        bad()
    period = month(body)
    base = advanced.fees_screen(db, user, period, provider, q, category)
    field = body.metric
    selected = take_path(body.path, ['article', 'sku'])
    label = {'total': 'Удержания в выборке', 'pnl_channel_amount': 'Удержания площадки в P&L',
             'difference': 'Разница отчёта и P&L', 'marketplace_costs': 'Расходы площадки',
             'amount': 'Удержания'}.get(field)
    if not label:
        bad()
    article = selected[0] if selected else body.filters.get('article')
    sku = selected[1] if len(selected) > 1 else body.filters.get('sku')
    line = next((r for r in base['lines'] if r['code'] == article), None)
    if article is not None and line is None:
        bad()
    rows = [row for row in base['items'] if (article is None or row['kind'] == article) and (sku is None or row['id'] == sku)]
    if sku is not None and not rows:
        bad()
    if field == 'amount' and not article:
        bad()
    if field in ('difference', 'marketplace_costs', 'pnl_channel_amount') and (selected or article is not None or sku is not None):
        bad()
    value = (sum((decimal(row['amount']) for row in rows), ZERO) if sku is not None else decimal(line['amount']) if line and field == 'amount'
             else sum((decimal(row['amount']) for row in rows), ZERO) if line else decimal(base[field]))
    formula = [term(label, value)]
    if field == 'difference':
        formula = [term('Расходы площадки', base['marketplace_costs']), term('Расходы в P&L по площадке', base['pnl_channel_amount'], '−')]
    breakdown = None
    if rows and field == 'total' and not article:
        grouped = defaultdict(list)
        for row in rows:
            grouped[row['kind']].append(row)
        breakdown = items('article', 'Статьи удержаний', [(key, group[0]['label'],
            sum((decimal(r['amount']) for r in group), ZERO), None, True) for key, group in grouped.items()], value)
    href = link('/finance', tab='marketplace', month=period, provider=provider, category=article or category, q=q)
    records = [ExplainRow(key=f"{row['id']}:{row['kind']}:{index}", label=row['name'], value=decimal(row['amount']),
                          source='Финансовые начисления площадки', href='/products/' + quote(row['id'], safe='') if not row['shared'] else href)
               for index, row in enumerate(rows[:50])]
    return response(body, line['label'] if line else label, '₽', value, filters=[provider.upper(), q] if q else [provider.upper()],
                    formula=formula, breakdown=breakdown,
                    rows=ExplainRows(items=records, total=len(rows), href=href) if rows and breakdown is None and field in ('total', 'amount') else None,
                    freshness=notes('Финансовые начисления площадки', href),
                    gaps=[gap(base['reason'], href)] if base['reason'] else [])


def payouts_adapter(db, user, body):
    from .common import PROVIDERS
    keys(body, {'view'})
    selected = take_path(body.path, ['provider'])
    if body.metric not in ('expected_open', 'mismatch'):
        bad()
    result = platform_finance.payouts(db, user)
    money = body.metric == 'expected_open'
    grouped = defaultdict(list)
    for row in result['items']:
        if (money and row['state'] == 'waiting') or (not money and row['state'] in ('mismatch', 'conflict')):
            grouped[row['provider']].append(row)
    def amount(row):
        return decimal(row['open_amount']) if money else Decimal(1)
    def subtotal(rows):
        return sum((amount(row) for row in rows), ZERO)
    provider = selected[0] if selected else 'all'
    href = link('/finance', tab='payouts', provider=provider)
    label = 'Ожидаем поступления' if money else 'Расхождения по выплатам'
    rows = None
    if selected:
        records = grouped.get(provider)
        if not records:
            bad()
        value = subtotal(records)
        rows = ExplainRows(items=[ExplainRow(key=row['key'], label=row.get('bank_order') or row['state_name'],
            day=row['expected_on'] if money else row['until'], value=amount(row), source=row['channel'], href=href) for row in records[:50]],
            total=len(records), href=href)
        breakdown = None
    else:
        value = decimal(result['summary'][body.metric]) if result['items'] else None
        breakdown = items('provider', 'Площадки', [(key, PROVIDERS[key], subtotal(rows), None, True)
                                                 for key, rows in grouped.items()], value) if grouped else None
    return response(body, label, '₽' if money else 'шт', value,
                    formula=[term(label, value)], breakdown=breakdown, rows=rows,
                    breadcrumbs=[PROVIDERS[provider]] if selected else [],
                    freshness=notes('Реестр выплат и банковских поручений', href),
                    gaps=[gap(result['reason'], href)] if result['reason'] else [])
