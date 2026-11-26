"""Revenue of the month so far and where it is heading.

Revenue is net of returns, by marketplace, as in the sales overview. The
month so far (to yesterday) is compared with the same days of the previous
month. The forecast adds the remaining days at the average daily revenue of
the last 14 days, shaped by the weekday pattern of the last 8 weeks (each
weekday's average against the overall average). On the first day of a month
the report is about the previous, complete month. A forecast, not a plan:
promotions, stock-outs and season will move it.
"""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from . import calc_settings
from . import money_v2
from .marketplace_reports import today as moscow_today

ZERO = Decimal(0)
MONTHS = ('январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь')


def daily(db, user, since, until):
    """{day: {provider: net revenue}} and the providers with their names."""
    data = money_v2.sales(db, user, since, until)
    out = {}
    for row in data['daily']:
        # A day without a loaded report is None; the forecast keeps treating it as no revenue.
        out[date.fromisoformat(row['day'])] = {k: Decimal(v) for k, v in row.items() if k != 'day' and v is not None}
    return out, {p['provider']: p['name'] for p in data['providers']}, data


def weekday_factors(days, providers):
    """Each weekday's average revenue against the overall average, per marketplace; 1 without data."""
    out = {}
    for p in providers:
        by = defaultdict(list)
        for d, values in days.items(): by[d.weekday()].append(values.get(p, ZERO))
        overall = sum((sum(v, ZERO) for v in by.values()), ZERO)/max(1, sum(len(v) for v in by.values()))
        out[p] = {w: (sum(v, ZERO)/len(v)/overall if overall and v else Decimal(1)) for w, v in ((w, by.get(w, [])) for w in range(7))}
    return out


def products(current, earlier):
    """Products by change against the same days of the previous month."""
    before = {money_v2_key(p): Decimal(p['revenue']) for p in earlier['products']}
    rows = []
    for p in current['products']:
        now, was = Decimal(p['revenue']), before.pop(money_v2_key(p), ZERO)
        rows.append({'id': p['id'], 'code': p['code'], 'name': p['name'], 'revenue': str(now), 'previous': str(was), 'change': str(now-was)})
    for p in earlier['products']:
        if money_v2_key(p) in before:
            rows.append({'id': p['id'], 'code': p['code'], 'name': p['name'], 'revenue': '0', 'previous': p['revenue'], 'change': str(-Decimal(p['revenue']))})
    rows.sort(key=lambda r: Decimal(r['change']))
    return rows


def money_v2_key(p):
    return p['id'] or 'offer:'+p['code']


def report(db, user, until=None):
    rate_days = calc_settings.get(db, user['tenant_id'], 'channels.month_rate_days')
    pattern_weeks = calc_settings.get(db, user['tenant_id'], 'channels.month_pattern_weeks')
    until = until or moscow_today()-timedelta(days=1)
    start = until.replace(day=1)
    length = monthrange(start.year, start.month)[1]
    end = start.replace(day=length)
    prev_end = start-timedelta(days=1)
    prev_start = prev_end.replace(day=1)
    elapsed = (until-start).days+1
    same_end = min(prev_end, prev_start+timedelta(days=elapsed-1))
    now_days, names, current = daily(db, user, start, until)
    _, _, earlier = daily(db, user, prev_start, same_end)
    prev_month, _, _ = daily(db, user, prev_start, prev_end)
    history, _, _ = daily(db, user, until-timedelta(days=pattern_weeks*7-1), until)
    factors = weekday_factors(history, names)
    recent = [d for d in history if d > until-timedelta(days=rate_days)]
    remaining = [start+timedelta(days=i) for i in range(elapsed, length)]
    channels, totals = [], defaultdict(lambda: ZERO)
    for p, name in names.items():
        so_far = sum((v.get(p, ZERO) for v in now_days.values()), ZERO)
        same = sum((v.get(p, ZERO) for d, v in prev_month.items() if d <= same_end), ZERO)
        whole = sum((v.get(p, ZERO) for v in prev_month.values()), ZERO)
        rate = sum((history[d].get(p, ZERO) for d in recent), ZERO)/len(recent) if recent else ZERO
        # The recent average already mixes weekdays; scale it by each remaining day's weekday factor.
        mix = sum((factors[p][d.weekday()] for d in recent), ZERO)/len(recent) if recent else Decimal(1)
        rest = sum((rate/mix*factors[p][d.weekday()] for d in remaining), ZERO) if mix else ZERO
        forecast = so_far+rest
        row = {'provider': p, 'name': name, 'so_far': so_far, 'same_days': same, 'previous_month': whole, 'daily_rate': rate, 'forecast': forecast}
        channels.append(row)
        for k in ('so_far', 'same_days', 'previous_month', 'daily_rate', 'forecast'): totals[k] += row[k]
    whole_number = lambda v: str(v.quantize(Decimal('1')))
    change = lambda a, b: round(float((a-b)*100/b), 1) if b else None
    view = lambda r: {**{k: whole_number(r[k]) for k in ('so_far', 'same_days', 'previous_month', 'daily_rate', 'forecast')},
                      'vs_same_days': change(r['so_far'], r['same_days']), 'vs_previous_month': change(r['forecast'], r['previous_month'])}
    by_day = [{'day': str(start+timedelta(days=i)), 'actual': whole_number(sum(now_days.get(start+timedelta(days=i), {}).values(), ZERO)) if i < elapsed else None,
               'previous': whole_number(sum(prev_month.get(prev_start+timedelta(days=i), {}).values(), ZERO)) if prev_start+timedelta(days=i) <= prev_end else None}
              for i in range(length)]
    moved = products(current, earlier)
    return {'month': MONTHS[start.month-1], 'year': start.year, 'since': str(start), 'until': str(until), 'end': str(end), 'days': length, 'elapsed': elapsed,
            'previous': {'month': MONTHS[prev_start.month-1], 'since': str(prev_start), 'until': str(prev_end), 'same_until': str(same_end)},
            'complete': current['complete'] and earlier['complete'], 'rate_days': rate_days, 'pattern_weeks': pattern_weeks,
            'total': view(totals), 'channels': [{'provider': r['provider'], 'name': r['name'], **view(r)} for r in channels],
            'by_day': by_day, 'down': [r for r in moved if Decimal(r['change']) < 0][:8], 'up': [r for r in reversed(moved) if Decimal(r['change']) > 0][:8]}
