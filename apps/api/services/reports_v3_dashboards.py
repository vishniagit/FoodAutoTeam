"""R3B: one request per dashboard, batched report queries and starter dashboards.

Every query still goes through reports_v3.validate/execute, so catalog ACL,
finance/payroll restrictions and AI-table column rules are unchanged.
"""
import json
from fastapi import HTTPException
from pydantic import ValidationError
from ..report_models import SavedReport, Dashboard
from ..report_schemas import Query, ReportPeriod, ReportCreate, DashboardCreate, Widget, resolve_relative
from . import reports_v3 as reports

MAX_DASHBOARD_QUERIES = 24


def _error(exc):
    if isinstance(exc, HTTPException): return {'status': exc.status_code, 'detail': str(exc.detail)}
    if isinstance(exc, ValidationError):
        return {'status': 422, 'detail': '; '.join(str(e.get('msg', '')) for e in exc.errors())[:300] or 'Неверный запрос'}
    if isinstance(exc, ValueError): return {'status': 422, 'detail': str(exc)[:300]}
    raise exc


def _run_many(db, user, items):
    """items: [(key, Query)]. Identical queries run once; errors are per item."""
    from . import attention_rules
    settings = attention_rules.read(db, user)
    results, errors, done = {}, {}, {}
    for key, body in items:
        fingerprint = json.dumps(body.model_dump(mode='json'), sort_keys=True, ensure_ascii=False)
        if fingerprint not in done:
            try:
                query = reports.validate(db, user, body)
                done[fingerprint] = ('ok', attention_rules.annotate_report(db, user, settings, reports.execute(db, user, query), query.filters))
            except (HTTPException, ValidationError, ValueError) as exc: done[fingerprint] = ('error', _error(exc))
        state, value = done[fingerprint]
        (results if state == 'ok' else errors)[key] = value
    return results, errors


def batch(db, user, body):
    reports.authorize(user)
    results, errors = _run_many(db, user, [(item.key, item.query) for item in body.items])
    return {'results': results, 'errors': errors}


def dashboard_period(obj):
    raw = (obj.settings or {}).get('period')
    return ReportPeriod.model_validate(raw) if raw else None


def effective_period(widget, requested, dashboard, own):
    if widget.period is not None and widget.period.relative != 'dashboard': return widget.period
    return requested or dashboard or own


def dashboard_data(db, user, identity, requested=None):
    obj = reports.document(db, user, Dashboard, identity, check_widgets=False)
    widgets = [Widget.model_validate(w) for w in obj.widgets][:MAX_DASHBOARD_QUERIES]
    period = requested or dashboard_period(obj)
    if period is not None and period.relative == 'dashboard': period = None
    items, meta = [], []
    for index, widget in enumerate(widgets):
        report, chosen = None, None
        try:
            report = reports.document(db, user, SavedReport, widget.report_id)
            query = Query.model_validate(report.query)
            chosen = effective_period(widget, requested, dashboard_period(obj), query.period)
            query = Query.model_validate({**query.model_dump(mode='json'), 'period': chosen.model_dump(mode='json')})
        except (HTTPException, ValidationError, ValueError) as exc:
            meta.append((index, widget, report, chosen, _error(exc))); continue
        items.append((str(index), query)); meta.append((index, widget, report, chosen, None))
    results, errors = _run_many(db, user, items)
    out = []
    for index, widget, report, chosen, error in meta:
        key = str(index)
        out.append({'index': index, 'report_id': widget.report_id, 'name': widget.title or (report.name if report else None),
                    'kind': widget.kind or (report.kind if report else None) or 'table', 'period': chosen.model_dump(mode='json') if chosen else None,
                    'result': results.get(key), 'error': error or errors.get(key)})
    return {'id': obj.id, 'version': obj.version, 'period': period.model_dump(mode='json') if period else None, 'widgets': out}


# Starter dashboards: system source only; a starter is offered only when every
# one of its reports passes the user's catalog ACL (finance metrics need finance.read).
def _q(metrics, dimensions=(), rule='dashboard', compare=None, limit=100, sort=None):
    since, until = resolve_relative('last_30_days')
    query = {'metrics': list(metrics), 'dimensions': list(dimensions), 'period': {'since': str(since), 'until': str(until), 'relative': rule},
             'limit': limit}
    if compare: query['compare'] = compare
    if sort: query['sort'] = [{'key': sort[0], 'direction': sort[1]}]
    return query


STARTERS = {
    'sales_week': ('Продажи: неделя', 'Выручка, штуки и заказы за 7 дней к прошлой неделе; по дням, площадкам и товарам.', 'last_7_days', [
        ('Ключевые показатели', 'kpi', _q(['revenue', 'units', 'orders_units', 'average_price'], compare='previous_period'), 12, 2),
        ('Выручка по дням', 'line', _q(['revenue'], ['day'], compare='previous_period', limit=400), 8, 5),
        ('Выручка по площадкам', 'bar', _q(['revenue'], ['provider'], sort=('revenue', 'desc')), 4, 5),
        ('Товары недели', 'table', _q(['revenue', 'units', 'returns'], ['sku'], compare='previous_period', limit=20, sort=('revenue', 'desc')), 12, 6),
    ]),
    'sales_week_ops': ('Продажи: неделя (штуки)', 'Штуки, заказы и возвраты за 7 дней без денежных показателей.', 'last_7_days', [
        ('Ключевые показатели', 'kpi', _q(['units', 'orders_units', 'returns'], compare='previous_period'), 12, 2),
        ('Продажи по дням', 'line', _q(['units'], ['day'], compare='previous_period', limit=400), 8, 5),
        ('По площадкам', 'bar', _q(['units'], ['provider'], sort=('units', 'desc')), 4, 5),
        ('Товары недели', 'table', _q(['units', 'orders_units', 'returns'], ['sku'], compare='previous_period', limit=20, sort=('units', 'desc')), 12, 6),
    ]),
    'finance_month': ('Финансы: месяц', 'Выручка, расходы площадок, себестоимость и валовая прибыль за прошлый месяц.', 'previous_month', [
        ('Итоги месяца', 'kpi', _q(['revenue', 'profit_known', 'margin', 'cogs'], compare='previous_period'), 12, 2),
        ('Расходы по площадкам', 'table', _q(['revenue', 'commission', 'logistics', 'storage', 'acquiring', 'ads', 'other_mp_costs', 'cogs', 'profit_known', 'margin'], ['provider']), 12, 5),
        ('Выручка и прибыль по неделям', 'line', {**_q(['revenue', 'profit_known'], ['week'], limit=400), 'period': None}, 12, 5),
    ]),
    'products_attention': ('Товары: лидеры и возвраты', 'Лидеры выручки с изменением к прошлому периоду, возвраты и категории за 30 дней.', 'last_30_days', [
        ('Лидеры выручки', 'table', _q(['revenue', 'units', 'margin'], ['sku'], compare='previous_period', limit=20, sort=('revenue', 'desc')), 7, 7),
        ('Больше всего возвратов', 'table', _q(['returns', 'returns_amount', 'units'], ['sku'], limit=15, sort=('returns', 'desc')), 5, 7),
        ('Выручка по категориям', 'bar', _q(['revenue'], ['category'], sort=('revenue', 'desc')), 12, 5),
    ]),
    'ads': ('Реклама и расходы площадок', 'Реклама, ДРР, комиссии и логистика за 30 дней к прошлому периоду.', 'last_30_days', [
        ('Показатели', 'kpi', _q(['ads', 'drr', 'commission', 'logistics'], compare='previous_period'), 12, 2),
        ('Реклама по дням', 'line', _q(['ads'], ['day'], limit=400), 8, 5),
        ('ДРР по площадкам', 'bar', _q(['drr'], ['provider'], sort=('drr', 'desc')), 4, 5),
        ('Реклама по товарам', 'table', _q(['ads', 'revenue', 'drr'], ['sku'], limit=20, sort=('ads', 'desc')), 12, 6),
    ]),
}

for _provider, _label in (('wb', 'WB'), ('ozon', 'Ozon')):
    STARTERS[f'marketplace_{_provider}_daily'] = (
        f'{_label} — ежедневная сводка', 'Ключевые показатели и товары для пополнения из ежедневного снимка.',
        'last_7_days', [
            ('Ежедневные показатели', 'kpi', {
                **_q(['revenue_7d', 'revenue_30d', 'sales_7d', 'sales_30d', 'urgent']),
                'source': f'mp_analytics:{_provider}:dashboard',
            }, 12, 2),
            ('Пополнение', 'table', {
                **_q(['stock_now', 'days_to_oos', 'recommended_qty' if _provider == 'wb' else 'final_recommended_qty'],
                     ['name', 'risk_flag'], limit=10),
                'source': f'mp_analytics:{_provider}:replenishment',
                'filters': {'buy_decision': ['URGENT_BUY' if _provider == 'wb' else 'BUY NOW']},
            }, 12, 6),
        ])


def _starter_queries(key):
    name, description, rule, widgets = STARTERS[key]
    out = []
    for title, kind, raw, width, height in widgets:
        raw = dict(raw)
        if raw.get('period') is None:
            since, until = resolve_relative('last_90_days'); raw['period'] = {'since': str(since), 'until': str(until), 'relative': 'last_90_days'}
        out.append((title, kind, Query.model_validate(raw), width, height))
    return name, description, rule, out


def _available(db, user, key):
    try:
        for _, _, query, _, _ in _starter_queries(key)[3]: reports.validate(db, user, query)
        return True
    except HTTPException as exc:
        if exc.status_code in (403, 422): return False
        raise


def starters(db, user):
    reports.authorize(user)
    items = []
    for key in STARTERS:
        if not _available(db, user, key): continue
        if key == 'sales_week_ops' and _available(db, user, 'sales_week'): continue
        name, description, _, widgets = STARTERS[key]
        items.append({'key': key, 'name': name, 'description': description, 'widgets': len(widgets)})
    return {'items': items}


def create_starter(db, user, key):
    reports.authorize(user, True)
    if key not in STARTERS or not _available(db, user, key): raise HTTPException(404, 'Шаблон недоступен')
    name, _, rule, widgets = _starter_queries(key)
    since, until = resolve_relative(rule)
    placed, x, y, row_height = [], 0, 0, 0
    for title, kind, query, width, height in widgets:
        report = reports.save(db, user, SavedReport, ReportCreate(name=f'{name} · {title}', query=query, kind=kind))
        if x + width > 12: x, y, row_height = 0, y + row_height, 0
        placed.append(Widget(report_id=report['id'], title=title, kind=kind,
                             period=None if query.period.relative == 'dashboard' else query.period, x=x, y=y, width=width, height=height))
        x += width; row_height = max(row_height, height)
    body = DashboardCreate(name=name, widgets=placed, period=ReportPeriod(since=since, until=until, relative=rule))
    return reports.save(db, user, Dashboard, body)
