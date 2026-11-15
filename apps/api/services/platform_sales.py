"""PA1 sales screens, aggregated locally from the existing read services."""
from datetime import timedelta
from decimal import Decimal
from ..security import permissions
from . import platform_core as core, reports_v3


def overview(db, user, window, provider='all', compare='previous_period', *, revenue_metric='revenue', metrics=None):
    def aggregate(period, dimensions):
        rows, total = core.aggregate(db, user, period, dimensions, provider,
                                     metrics=[revenue_metric if key == 'revenue' else key for key in (metrics or core.METRICS)])
        if revenue_metric != 'revenue':
            for values in [total, *(r['metrics'] for r in rows)]:
                values['revenue'] = values.pop(revenue_metric)
        return rows, total
    current_rows, current = aggregate(window, ['provider'])
    old_window = reports_v3.previous_period(window, compare)
    old_rows, previous = aggregate(old_window, ['provider']) if old_window else ([], None)
    days, _ = aggregate(window, ['day', 'provider'])
    old_days, _ = aggregate(old_window, ['day','provider']) if old_window else ([], None)
    old_daily = {(r['dimensions']['day'],r['dimensions']['provider']):r['metrics'] for r in old_days}
    old_map = {r['dimensions']['provider']: r['metrics'] for r in old_rows}
    current_map = {r['dimensions']['provider']: r['metrics'] for r in current_rows}
    providers = [provider] if provider != 'all' else ['wb', 'ozon', 'ym']
    empty = {m: core.redact(user, core.measure(), m not in {'units', 'returns', 'orders', 'buyout_rate'}) for m in (metrics or core.METRICS)}
    summaries = [{'provider': p, **core.comparison(current_map.get(p, empty), old_map.get(p) if old_window else None)} for p in providers]
    lookup = {(r['dimensions']['day'], r['dimensions']['provider']): r['metrics'] for r in days}
    daily = []
    for offset in range((window.until-window.since).days+1):
        day = window.since+timedelta(days=offset)
        for p in providers:
            previous_day = reports_v3.comparison_date(day,window,old_window,compare) if old_window else None
            daily.append({'day': day, 'provider': p, 'metrics': lookup.get((str(day), p), empty),
                'previous_metrics':old_daily.get((str(previous_day),p),empty) if old_window else None})
    return {**core.comparison(current, previous), 'period': window, 'previous_period': old_window,
            'daily': daily, 'providers': summaries,
            'source': 'money_v2.sales: продажи минус возвраты, календарные дни МСК' if revenue_metric == 'revenue_operational' else 'fact_sku_day / reports_v3 / money_v2'}


def abc(db, user, window, provider='all'):
    from .platform_products import rankings
    rows = rankings(db, user, window, provider)
    return {'period': window, 'items': rows,
            'reason': None if any(r['abc'] for r in rows) else 'нет данных: выручка неполна или недоступна'}


def trends(db, user, window, provider='all', limit=10, *, revenue_metric='revenue'):
    from .platform_products import movers
    rows = movers(db, user, window, provider, revenue_metric=revenue_metric)
    return {'period': window, 'reason': None if any(r['delta']['value'] is not None for r in rows) else 'нет данных: выручка периода или база сравнения неполна либо недоступна',
            'growing': sorted((r for r in rows if r['delta']['value'] is not None and Decimal(r['delta']['value']) > 0),
             key=lambda r: -Decimal(r['delta']['value']))[:limit],
            'falling': sorted((r for r in rows if r['delta']['value'] is not None and Decimal(r['delta']['value']) < 0),
             key=lambda r: Decimal(r['delta']['value']))[:limit]}


def geo(db, user, days, sku_id=None):
    from . import geo_v2
    data = geo_v2.report(db, user, days, sku_id)
    complete = data.get('complete', False)
    def rows(key):
        return [{'name': r['name'], 'units': core.measure(r['units'], complete),
                 'returns': core.measure(r['returns'], complete),
                 'revenue': core.measure(reason='нет данных: финансовая выручка не распределяется по регионам'),
                 'share': core.measure(r['share'], complete)} for r in data.get(key, [])]
    return {'period': {'since': data['since'], 'until': data['until']}, 'complete': complete,
            'reason': 'География доступна только по оперативным продажам WB; Ozon и ЯМ не передают регион в этом источнике.',
            'countries': rows('countries'), 'regions': rows('regions')}


def funnel(db, user, provider):
    from . import funnel_v2
    if provider == 'ym':
        return {'provider': provider, 'reason': 'нет данных: воронка ЯМ не загружена', 'current': {}, 'previous': {}, 'items': []}
    data = funnel_v2.overview(db, user, provider)
    # An empty dict is deliberately not represented by zero funnel counters.
    def counters(values, present):
        return {k: core.redact(user, core.measure(v, present), k == 'orderSum') for k, v in values.items()
                if isinstance(v, (int, float, str)) or v is None}
    present = bool(data['items'])
    return {'provider': provider, 'reason': None if present else core.MISSING,
            'current': counters(data['totals']['now'], present), 'previous': counters(data['totals']['before'], present),
            'items': [{**r, 'current': counters(r['now'], True), 'previous': counters(r['before'], True)} for r in data['items']]}


def prices(db, user, provider, source=None):
    from . import prices_v2
<<<<<<< HEAD
    data = source if source is not None else prices_v2.overview(db, user, provider)
    items = [{**r, 'price': core.redact(user, core.measure(r.get('current_price'))),
              'buyer_price': core.redact(user, core.measure(r.get('buyer_price'))),
||||||| d70083f
    data = prices_v2.overview(db, user, provider)
    items = [{**r, 'price': core.redact(user, core.measure(r.get('current_price'))),
              'buyer_price': core.redact(user, core.measure(r.get('buyer_price'))),
=======
    data = prices_v2.overview(db, user, provider)
    pricing = bool({'finance.read', 'mp_actions.write'} & permissions(user))
    items = [{**r, 'price': core.measure(r.get('current_price')) if pricing else core.redact(user, core.measure(r.get('current_price'))),
              'buyer_price': core.measure(r.get('buyer_price')) if pricing else core.redact(user, core.measure(r.get('buyer_price'))),
>>>>>>> platform/F6a
              'index': core.measure(r.get('index_value')), 'discount': core.measure(r.get('seller_discount')),
              'promotion': ', '.join(r.get('actions') or []) or None} for r in data['items']]
    return {'items': items, 'reason': None if items else core.MISSING}


def ads(db, user, window, provider):
    from . import ads_v2
    data = ads_v2.overview(db, user, provider, window.since, window.until)
    present = bool(data['items'])
    def cell(key, value):
        return core.redact(user, core.measure(value, present), key not in {'orders', 'views', 'clicks', 'campaigns'})
    def item(r):
        return {'id': r.get('id'), 'name': r.get('name') or 'Кампания '+str(r.get('id') or '')+' · название не загружено',
                **{k: cell(k, r.get(k)) for k in ('spend', 'revenue', 'orders', 'views', 'clicks', 'drr')}}
    return {'period': window, 'items': [item(r) for r in data['items']], 'campaigns': [item(r) for r in data['campaigns']],
            'summary': {k: cell(k, v) for k, v in data['summary'].items()},
            'reason': data['limitation'] if present else core.MISSING+'; '+data['limitation']}
