"""Active product sales over a chosen period against an equal previous period."""
from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from . import calc_settings, sales_settlement
from . import stock_v2
from .money_v2 import catalog
from .price_effect_v2 import sales_days
from .sales_coverage import SalesCoverage
from .marketplace_reports import today as moscow_today

HALF = calc_settings.PARAMETERS['trends.period_days'].default // 7
STEP = calc_settings.PARAMETERS['trends.change_pct'].default
MIN_UNITS = calc_settings.PARAMETERS['trends.min_units'].default
MIN_NEW = calc_settings.PARAMETERS['trends.min_new'].default
STATUS = {'stopped': 'Перестал продаваться', 'down': 'Падает', 'up': 'Растёт', 'new': 'Новый', 'steady': 'Ровно', 'few': 'Мало продаж'}
ORDER = list(STATUS)
ZERO = Decimal(0)
NAMES = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}


def classify(before, after, recent, step=STEP, min_units=MIN_UNITS, min_new=MIN_NEW):
    if before >= min_new and not recent: return 'stopped'
    if not before: return 'new' if after >= min_new else 'few'
    if before+after < min_units: return 'few'
    delta = (after-before)*100/before
    return 'up' if delta >= step else 'down' if delta <= -step else 'steady'


def status(units):
    """Legacy eight-week classification used by existing callers."""
    return classify(sum(units[:HALF]), sum(units[HALF:]), sum(units[-2:]))


def change(before, after):
    return round((after-before)*100/before) if before else None


def period(since=None, until=None, days=28):
    today = moscow_today()
    if since is None and until is None:
        yesterday = today-timedelta(days=1)
        until = yesterday-timedelta(days=(yesterday.weekday()+1) % 7)
    until = until or today-timedelta(days=1)
    since = since or until-timedelta(days=days-1)
    if since > until or (until-since).days > 365 or until > today:
        raise HTTPException(422, 'Выберите корректный период до 366 дней, без будущих дат.')
    return since, until


def report(db, user, since=None, until=None, provider_filter='all'):
    tenant = user['tenant_id']
    since, until = period(since, until, calc_settings.get(db, tenant, 'trends.period_days', provider_filter))
    limits = sales_settlement.cutoffs(db, tenant, moscow_today())
    settings = {
        provider: {key: calc_settings.get(db, tenant, f'trends.{key}', provider) for key in
                   ('stop_days', 'min_units', 'min_new', 'change_pct', 'short_days')}
        for provider in ('all', *calc_settings.PROVIDERS)
    }
    filters = settings[provider_filter if provider_filter in settings else 'all']

    def classify_with(before, after, recent, config):
        return classify(before, after, recent, config['change_pct'], config['min_units'], config['min_new'])
    days = (until-since).days+1; previous_until = since-timedelta(days=1); start = since-timedelta(days=days)
    stop_days = min(filters['stop_days'], days)
    coverage = SalesCoverage(db, tenant, start, until)
    data = sales_days(db, tenant, start, until, active_only=True)
    if provider_filter != 'all':
        data = {key: value for key, value in data.items() if key[1] == provider_filter}
        coverage.providers = [p for p in coverage.providers if p == provider_filter]
    _, skus, photos = catalog(db, tenant)
    stock = {(p['id'], p['provider']): p for p in stock_v2.overview(db, user)['products']} if data else {}
    buckets = []
    for first, last, part in [(start, previous_until, 'previous'), (since, until, 'current')]:
        cursor = first
        while cursor <= last:
            end = min(last, cursor+timedelta(days=6))
            buckets.append({'since': str(cursor), 'until': str(end), 'period': part})
            cursor = end+timedelta(days=1)
    half = len(buckets)//2
    products = {}; timeline = {since+timedelta(days=i): {p: [0, ZERO] for p in coverage.providers} for i in range(days)}
    for (sku_id, provider), daily in data.items():
        settled = min(until, sales_settlement.cutoff(limits, provider))
        # A window made only of provisional days keeps its own numbers (shown
        # as «данные дополняются»); otherwise compare the settled part with
        # the same number of days right before the window.
        if settled < since: settled = until
        matched_since = since-timedelta(days=(settled-since).days+1)
        p = products.setdefault(sku_id, {'units': [0]*len(buckets), 'before': 0, 'after': 0,
            'revenue_before': ZERO, 'revenue_after': ZERO, 'recent': 0, 'channels': []})
        before = after = recent = channel_recent = 0
        config = settings.get(provider, filters)
        channel_days = min(config['stop_days'], days)
        channel_since = max(since, settled-timedelta(days=channel_days-1))
        for day, values in daily.items():
            units, revenue, _ = values; current = day >= since
            index = (half+(day-since).days//7) if current else (day-start).days//7
            p['units'][index] += units
            if current:
                bucket = timeline[day].setdefault(provider, [0, ZERO]); bucket[0] += units; bucket[1] += revenue
                if day <= settled:
                    after += units; p['revenue_after'] += revenue
                    if day >= settled-timedelta(days=stop_days-1): recent += units
                    if day >= channel_since: channel_recent += units
            elif day >= matched_since:
                before += units; p['revenue_before'] += revenue
        p['before'] += before; p['after'] += after; p['recent'] += recent
        st = stock.get((sku_id, provider)); key = classify_with(before, after, channel_recent, config)
        if key == 'stopped' and not coverage.complete(provider, channel_since, settled): key = 'few'
        channel = {'provider': provider, 'name': NAMES.get(provider, provider), 'before': before, 'after': after,
            'change': change(before, after), 'status': key, 'stock': st['available'] if st else None, 'days': None}
        if st and st['available'] and Decimal(st['daily']) > 0:
            share = max(ZERO, 1-Decimal(st['daily_own'])/Decimal(st['daily']))
            daily_pace = Decimal(channel_recent)/channel_days*share
            channel['days'] = int(st['available']/daily_pace) if daily_pace > 0 else None
        channel['out'] = st is not None and st['status'] in ('out', 'idle')
        p['channels'].append(channel)
    items, totals = [], {key: 0 for key in STATUS}
    for sku_id, p in products.items():
        sku = skus[sku_id]; before, after, channels = p['before'], p['after'], sorted(p['channels'], key=lambda c: c['provider'])
        key = classify_with(before, after, p['recent'], filters)
        def settled_end(provider):
            end = min(until, sales_settlement.cutoff(limits, provider))
            return end if end >= since else until
        if key == 'stopped' and not all(coverage.complete(c['provider'],
            max(since, settled_end(c['provider'])-timedelta(days=stop_days-1)), settled_end(c['provider'])) for c in channels): key = 'few'
        short = key == 'up' and any(c['days'] is not None and c['days'] < settings.get(c['provider'], filters)['short_days'] for c in channels)
        out = key in ('down', 'stopped') and any(c['out'] and c['before'] > c['after'] for c in channels)
        totals[key] += 1
        items.append({'id': sku_id, 'code': sku.code, 'name': sku.name, 'photo_url': photos.get(sku_id), 'status': key,
            'units': p['units'], 'before': before, 'after': after, 'change': change(before, after),
            'revenue_before': str(p['revenue_before']), 'revenue_after': str(p['revenue_after']),
            'channels': channels, 'short': short, 'out_of_stock': out})
    items.sort(key=lambda i: (ORDER.index(i['status']), -abs(i['after']-i['before']), i['name']))
    providers = [{'key': provider, 'name': NAMES[provider], 'complete': coverage.complete(provider, since, until),
        'previous_complete': coverage.complete(provider, start, previous_until)} for provider in coverage.providers]
    points = []
    for day, row in timeline.items():
        values = {}
        for provider in coverage.providers:
            units, revenue = row[provider]
            known = units > 0 or coverage.complete(provider, day, day)
            values[provider] = {'units': units if known else None, 'revenue': str(revenue) if known else None}
            if day > sales_settlement.cutoff(limits, provider):
                values[provider]['provisional'] = True
        points.append({'day': str(day), 'values': values})
    return {'since': str(since), 'until': str(until), 'previous': {'since': str(start), 'until': str(previous_until)},
        'days': days, 'stop_days': stop_days, 'active_only': True, 'providers': providers, 'timeline': points,
        'complete': bool(providers) and all(p['complete'] for p in providers),
        'previous_complete': bool(providers) and all(p['previous_complete'] for p in providers),
        'weeks': [b['since'] for b in buckets], 'buckets': buckets, 'half': half,
        'step': filters['change_pct'], 'min_units': filters['min_units'], 'short_days': filters['short_days'],
        'statuses': [{'key': k, 'name': v, 'count': totals[k]} for k, v in STATUS.items()],
        'short': sum(1 for i in items if i['short']), 'items': items}
