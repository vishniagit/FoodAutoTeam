"""Active product sales over a chosen period against an equal previous period."""
from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from . import stock_v2
from .money_v2 import catalog
from .price_effect_v2 import sales_days
from .sales_coverage import SalesCoverage
from .marketplace_reports import today as moscow_today

WEEKS = 8
HALF = 4
STEP = 30
MIN_UNITS = 20
MIN_NEW = 8
SHORT_DAYS = 21
STATUS = {'stopped': 'Перестал продаваться', 'down': 'Падает', 'up': 'Растёт', 'new': 'Новый', 'steady': 'Ровно', 'few': 'Мало продаж'}
ORDER = list(STATUS)
ZERO = Decimal(0)
NAMES = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}


def classify(before, after, recent):
    if before >= MIN_NEW and not recent: return 'stopped'
    if not before: return 'new' if after >= MIN_NEW else 'few'
    if before+after < MIN_UNITS: return 'few'
    delta = (after-before)*100/before
    return 'up' if delta >= STEP else 'down' if delta <= -STEP else 'steady'


def status(units):
    """Legacy eight-week classification used by existing callers."""
    return classify(sum(units[:HALF]), sum(units[HALF:]), sum(units[-2:]))


def change(before, after):
    return round((after-before)*100/before) if before else None


def period(since=None, until=None):
    today = moscow_today()
    if since is None and until is None:
        yesterday = today-timedelta(days=1)
        until = yesterday-timedelta(days=(yesterday.weekday()+1) % 7)
    until = until or today-timedelta(days=1)
    since = since or until-timedelta(days=27)
    if since > until or (until-since).days > 365 or until > today:
        raise HTTPException(422, 'Выберите корректный период до 366 дней, без будущих дат.')
    return since, until


def report(db, user, since=None, until=None, provider_filter='all'):
    tenant = user['tenant_id']; since, until = period(since, until)
    days = (until-since).days+1; previous_until = since-timedelta(days=1); start = since-timedelta(days=days)
    stop_days = min(14, days); recent_since = until-timedelta(days=stop_days-1)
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
        p = products.setdefault(sku_id, {'units': [0]*len(buckets), 'before': 0, 'after': 0,
            'revenue_before': ZERO, 'revenue_after': ZERO, 'recent': 0, 'channels': []})
        before = after = recent = 0
        for day, values in daily.items():
            units, revenue, _ = values; current = day >= since
            index = (half+(day-since).days//7) if current else (day-start).days//7
            p['units'][index] += units
            if current:
                after += units; p['revenue_after'] += revenue
                bucket = timeline[day].setdefault(provider, [0, ZERO]); bucket[0] += units; bucket[1] += revenue
                if day >= recent_since: recent += units
            else:
                before += units; p['revenue_before'] += revenue
        p['before'] += before; p['after'] += after; p['recent'] += recent
        st = stock.get((sku_id, provider)); key = classify(before, after, recent)
        if key == 'stopped' and not coverage.complete(provider, recent_since, until): key = 'few'
        channel = {'provider': provider, 'name': NAMES.get(provider, provider), 'before': before, 'after': after,
            'change': change(before, after), 'status': key, 'stock': st['available'] if st else None, 'days': None}
        if st and st['available'] and Decimal(st['daily']) > 0:
            share = max(ZERO, 1-Decimal(st['daily_own'])/Decimal(st['daily']))
            daily_pace = Decimal(recent)/stop_days*share
            channel['days'] = int(st['available']/daily_pace) if daily_pace > 0 else None
        channel['out'] = st is not None and st['status'] in ('out', 'idle')
        p['channels'].append(channel)
    items, totals = [], {key: 0 for key in STATUS}
    for sku_id, p in products.items():
        sku = skus[sku_id]; before, after, channels = p['before'], p['after'], sorted(p['channels'], key=lambda c: c['provider'])
        key = classify(before, after, p['recent'])
        if key == 'stopped' and not all(coverage.complete(c['provider'], recent_since, until) for c in channels): key = 'few'
        short = key == 'up' and any(c['days'] is not None and c['days'] < SHORT_DAYS for c in channels)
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
        points.append({'day': str(day), 'values': values})
    return {'since': str(since), 'until': str(until), 'previous': {'since': str(start), 'until': str(previous_until)},
        'days': days, 'stop_days': stop_days, 'active_only': True, 'providers': providers, 'timeline': points,
        'complete': bool(providers) and all(p['complete'] for p in providers),
        'previous_complete': bool(providers) and all(p['previous_complete'] for p in providers),
        'weeks': [b['since'] for b in buckets], 'buckets': buckets, 'half': half,
        'step': STEP, 'min_units': MIN_UNITS, 'short_days': SHORT_DAYS,
        'statuses': [{'key': k, 'name': v, 'count': totals[k]} for k, v in STATUS.items()],
        'short': sum(1 for i in items if i['short']), 'items': items}
