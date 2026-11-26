"""What Ozon keeps from each sale: commission, logistics and other fees.

From Ozon accruals over the last 28 complete days: per product, revenue at
the seller's price, the commission, logistics and other fees, and what is
left to pay out — per unit sold and as a share of revenue. Fees that belong
to no product (subscriptions, promotion of the whole store) are in the
totals only. Delivery logistics of postings is also split by scheme: from
the seller's own warehouse (FBS) and from Ozon's (FBO). For a product sold
both ways the difference per unit is what FBS costs more in Ozon fees — the
seller's own costs (packing, taking orders to Ozon, supplying Ozon's
warehouses, storage there) are not in it. Shares by week over 13 full weeks
show whether Ozon's take is changing. Read-only.

The same report for WB (provider='wb') reads its detailed finance report
through money_v2.wb_operations; WB rows carry no FBS/FBO split here.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from . import calc_settings
from ..marketplace_work_models import MarketplaceFact as Fact
from . import money_v2
from .marketplace_reports import today as moscow_today

SCHEMES = ('fbo', 'fbs')
ZERO = Decimal(0)


def scheme(raw):
    """'fbo' or 'fbs' for a posting; None for other schemes and fees outside postings."""
    value = str(((raw.get('posting') or {}).get('delivery_schema') or '')).lower()
    return value if value in SCHEMES else None


def pct(part, whole):
    return round(float(part*100/whole), 1) if whole else None


def per_unit(value, units):
    return str((value/units).quantize(Decimal('1'))) if units else None


def week_start(day):
    return day-timedelta(days=day.weekday())


def blank():
    return {'groups': defaultdict(lambda: ZERO), 'units': 0, 'returns': 0,
            'schemes': {s: {'units': 0, 'logistics': ZERO} for s in SCHEMES}}


def add(bucket, parts, sold, kind, sku=None):
    """Add one accrual's parts (all of them, or one product's) and units to a bucket."""
    for s, group, value in parts:
        if sku is not None and s != sku: continue
        bucket['groups'][group] += value
        if kind and group == 'logistics': bucket['schemes'][kind]['logistics'] += value
    for s, _, units in sold:
        if sku is not None and s != sku: continue
        if units > 0:
            bucket['units'] += units
            if kind: bucket['schemes'][kind]['units'] += units
        else: bucket['returns'] -= units


def shares(bucket):
    """Revenue, fees by group and payout of a bucket, in money, per unit and as shares of revenue."""
    g, units = bucket['groups'], bucket['units']
    revenue = g.get('revenue', ZERO)
    fees = sum((v for k, v in g.items() if k != 'revenue'), ZERO)
    other = fees-g.get('commission', ZERO)-g.get('logistics', ZERO)
    return {'units': units, 'returns': bucket['returns'], 'revenue': str(revenue.quantize(Decimal('1'))), 'price': per_unit(revenue, units),
            'commission': str(-g.get('commission', ZERO).quantize(Decimal('1'))), 'commission_pct': pct(-g.get('commission', ZERO), revenue),
            'logistics': str(-g.get('logistics', ZERO).quantize(Decimal('1'))), 'logistics_pct': pct(-g.get('logistics', ZERO), revenue),
            'logistics_unit': per_unit(-g.get('logistics', ZERO), units),
            'other': str(-other.quantize(Decimal('1'))), 'other_pct': pct(-other, revenue),
            'payout': str((revenue+fees).quantize(Decimal('1'))), 'payout_pct': pct(revenue+fees, revenue), 'payout_unit': per_unit(revenue+fees, units)}


def compare(bucket, min_units):
    """FBS against FBO logistics per unit, when both schemes sold at least the configured minimum."""
    s = bucket['schemes']
    out = {k: {'units': v['units'], 'logistics_unit': per_unit(-v['logistics'], v['units'])} for k, v in s.items()}
    if s['fbs']['units'] < min_units or s['fbo']['units'] < min_units: return out, None, None
    diff = -s['fbs']['logistics']/s['fbs']['units']+s['fbo']['logistics']/s['fbo']['units']
    return out, diff, diff*s['fbs']['units'] if diff > 0 else ZERO


def report(db, user, provider='ozon'):
    tenant = user['tenant_id']
    days = calc_settings.get(db, tenant, 'channels.fees_days', provider)
    window_weeks = calc_settings.get(db, tenant, 'channels.fees_weeks', provider)
    min_units = calc_settings.get(db, tenant, 'channels.fees_min_units', provider)
    trend_weeks = calc_settings.get(db, tenant, 'channels.fees_trend_weeks', provider)
    accounts = [a for a in money_v2.accounts_of(db, tenant).values() if a.provider == provider]
    operations = money_v2.ozon_operations if provider == 'ozon' else money_v2.wb_operations
    until = moscow_today()-timedelta(days=1)
    since = until-timedelta(days=days-1)
    last_week = until-timedelta(days=(until.weekday()+1) % 7)
    first_week = last_week-timedelta(days=7*window_weeks-1)
    offers, skus, photos = money_v2.catalog(db, tenant)
    total, shared, rows, weeks = blank(), defaultdict(lambda: ZERO), {}, {}
    complete = True
    for account in accounts:
        complete = complete and money_v2.complete(db, tenant, account.id, 'finance', since, until)
        for day, raw in db.execute(select(Fact.day, Fact.raw).where(Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'finance',
                                                                    Fact.day >= min(since, first_week), Fact.day <= until)):
            raw = raw or {}
            _, parts, sold = operations(raw)
            kind = scheme(raw) if provider == 'ozon' else None
            if first_week <= day <= last_week: add(weeks.setdefault(week_start(day), blank()), parts, sold, kind)
            if day < since: continue
            add(total, parts, sold, kind)
            for sku in {s for s, _, _ in parts} | {s for s, _, _ in sold}:
                if not sku:
                    for s, group, value in parts:
                        if not s: shared[group] += value
                    continue
                key = money_v2.row_key(offers, skus, account, sku)
                if key not in rows: rows[key] = {**money_v2.row_head(key, offers, skus, photos, account, sku), **blank()}
                add(rows[key], parts, sold, kind, sku)
    items, extra, compared = [], ZERO, 0
    for row in rows.values():
        if not row['units'] and not row['groups'].get('revenue'): continue
        by_scheme, diff, more = compare(row, min_units)
        if diff is not None: compared += 1; extra += more
        items.append({k: row[k] for k in ('id', 'code', 'name', 'photo_url', 'linked')} | shares(row) | {
            'schemes': by_scheme, 'fbs_diff': str(diff.quantize(Decimal('1'))) if diff is not None else None,
            'fbs_extra': str(more.quantize(Decimal('1'))) if diff is not None else None})
    items.sort(key=lambda i: (-Decimal(i['revenue']), i['name']))
    revenue = total['groups'].get('revenue', ZERO)
    lines = [{'key': k, 'label': label, 'amount': str(total['groups'][k].quantize(Decimal('1'))), 'pct': pct(-total['groups'][k], revenue)}
             for k, label in money_v2.GROUPS.items() if total['groups'].get(k)]
    by_scheme, _, _ = compare(total, min_units)
    keys = [w for w, b in sorted(weeks.items()) if b['groups'].get('revenue', ZERO) > 0]
    series = [{'start': str(w), 'end': str(w+timedelta(days=6)), **shares(weeks[w])} for w in keys]
    trend = None
    if len(keys) >= 2*trend_weeks:
        def share(part):
            revenue = sum((weeks[w]['groups']['revenue'] for w in part), ZERO)
            return -sum((weeks[w]['groups'].get('commission', ZERO) for w in part), ZERO)*100/revenue
        first, last = share(keys[:trend_weeks]), share(keys[-trend_weeks:])
        trend = {'weeks': trend_weeks, 'first': round(float(first), 1), 'last': round(float(last), 1), 'change': round(float(last-first), 1)}
    return {'connected': bool(accounts), 'complete': complete, 'since': str(since), 'until': str(until), 'days': days, 'min_units': min_units,
            'total': shares(total) | {'schemes': by_scheme}, 'lines': lines,
            'shared': str(-sum(shared.values(), ZERO).quantize(Decimal('1'))),
            'fbs': {'products': compared, 'extra': str(extra.quantize(Decimal('1')))},
            'weeks': series, 'trend': trend, 'items': items}

