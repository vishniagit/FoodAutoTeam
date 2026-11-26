"""ABC analysis of products by net marketplace revenue.

A — the products that together bring the first 80 % of revenue, B — the next
15 %, C — the rest. Each product is compared with its class in the previous
period of the same length, and each product carries its stock warnings (none
on a marketplace warehouse, or under two weeks left) so that a leader about
to run out is visible next to its class.

XYZ shows how steady the demand is: the coefficient of variation of weekly
units over the last 8 full weeks, whatever the ABC period (over longer
periods growth would read as irregular demand). X — up to 25 % (steady),
Y — up to 50 %, Z — above (irregular). A product with no sales in the first
of those weeks has no XYZ: too little history.
"""
from datetime import timedelta
from decimal import Decimal
from math import sqrt
from sqlalchemy import select, func
from ..marketplace_work_models import MarketplaceFact as Fact
from ..security import permissions
from . import calc_settings, money_v2
from .marketplace_reports import today as moscow_today

LIMITS = (('A', Decimal(80)), ('B', Decimal(95)))
XYZ = ((Decimal('0.25'), 'X'), (Decimal('0.5'), 'Y'))
NAMES = {'A': 'Основная выручка', 'B': 'Средний вклад', 'C': 'Малый вклад'}


def revenue_limits(db, tenant):
    return tuple((grade, calc_settings.get(db, tenant, f'abc.{grade.lower()}_pct')) for grade in 'AB')


def variation_limits(db, tenant):
    return tuple((calc_settings.get(db, tenant, f'abc.{grade.lower()}_pct') / 100, grade) for grade in 'XY')


def classify(revenues, limits=LIMITS):
    """Class, share and cumulative share for each key, by descending revenue.
    A product is in A while the share before it is under 80 %, so the leader
    is always A; products with no positive revenue are C."""
    total = sum((v for v in revenues.values() if v > 0), Decimal(0))
    out, before = {}, Decimal(0)
    for key, value in sorted(revenues.items(), key=lambda kv: (-kv[1], kv[0])):
        if value <= 0 or not total:
            out[key] = ('C', Decimal(0), before); continue
        share = value*100/total
        grade = next((g for g, limit in limits if before < limit), 'C')
        before += share
        out[key] = (grade, share, before)
    return out


def variation(weeks):
    """Coefficient of variation of weekly units; None without sales."""
    if not weeks or not sum(weeks): return None
    mean = Decimal(sum(weeks))/len(weeks)
    return Decimal(sqrt(sum((Decimal(w)-mean)**2 for w in weeks)/len(weeks)))/mean


def xyz(cv, limits=XYZ):
    if cv is None: return None
    return next((g for limit, g in limits if cv <= limit), 'Z')


def weekly(db, tenant, until, count=None):
    """Units sold per product key in each of the count weeks ending at until."""
    count = calc_settings.get(db, tenant, 'abc.xyz_weeks') if count is None else count
    start = until-timedelta(days=7*count-1)
    accounts = money_v2.accounts_of(db, tenant)
    offers, skus, _ = money_v2.catalog(db, tenant)
    out = {}
    for account_id, external, day, quantity in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, func.sum(Fact.quantity)).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= start, Fact.day <= until).group_by(Fact.account_id, Fact.external_sku, Fact.day)):
        account = accounts.get(account_id)
        if not account: continue
        key = money_v2.row_key(offers, skus, account, external)
        weeks = out.setdefault(key if key in skus else 'offer:'+money_v2.row_head(key, offers, skus, {}, account, external)['code'], [0]*count)
        weeks[(day-start).days//7] += abs(quantity or 0)
    return out, count


def key_of(p):
    return p['id'] or 'offer:'+p['code']


def warnings(db, user):
    """Stock warnings by product: none on a marketplace warehouse, or under two
    weeks left. Sold from the seller's own warehouse ('own') or rarely sold
    ('idle') is not a warning."""
    if 'catalog.read' not in permissions(user): return None
    from . import stock_v2
    out = {}
    for s in stock_v2.overview(db, user)['products']:
        low_days = calc_settings.get(db, user['tenant_id'], 'supply.stockout_days', s['provider'])
        days = int(s['days']) if s['days'] is not None else None
        if s['status'] == 'out' or (s['status'] in ('ok', 'one_region', 'deficit') and days is not None and days < low_days):
            out.setdefault(s['id'], []).append({'provider': s['provider'], 'out': s['status'] == 'out', 'days': days})
    return out


def report(db, user, days):
    until = moscow_today()-timedelta(days=1)
    since = until-timedelta(days=days-1)
    data = money_v2.sales(db, user, since, until)
    prev_since, prev_until = money_v2.previous(since, until)
    earlier = money_v2.sales(db, user, prev_since, prev_until)
    rows = {key_of(p): p for p in data['products']}
    limits = revenue_limits(db, user['tenant_id'])
    xyz_limits = variation_limits(db, user['tenant_id'])
    now_class = classify({k: Decimal(p['revenue']) for k, p in rows.items()}, limits)
    then_class = classify({key_of(p): Decimal(p['revenue']) for p in earlier['products']}, limits)
    stock = warnings(db, user)
    weeks, count = weekly(db, user['tenant_id'], until)
    total = sum((Decimal(p['revenue']) for p in rows.values() if Decimal(p['revenue']) > 0), Decimal(0))
    items, groups = [], {g: {'grade': g, 'name': NAMES[g], 'products': 0, 'revenue': Decimal(0), 'units': 0} for g in NAMES}
    for k, p in rows.items():
        grade, share, cumulative = now_class[k]
        before = then_class.get(k)
        g = groups[grade]; g['products'] += 1; g['units'] += p['units']
        w = weeks.get(k)
        cv = variation(w) if w and w[0] else None
        if Decimal(p['revenue']) > 0: g['revenue'] += Decimal(p['revenue'])
        items.append({'id': p['id'], 'code': p['code'], 'name': p['name'], 'photo_url': p['photo_url'], 'linked': p['linked'],
                      'grade': grade, 'share': str(share.quantize(Decimal('.1'))), 'cumulative': str(cumulative.quantize(Decimal('.1'))),
                      'revenue': p['revenue'], 'previous_revenue': p['previous_revenue'], 'units': p['units'],
                      'channels': {c: v['revenue'] for c, v in p['channels'].items()},
                      'previous_grade': before[0] if before else None,
                      'xyz': xyz(cv, xyz_limits), 'variation': round(float(cv)*100) if cv is not None else None,
                      'stock': (stock or {}).get(p['id'], []) if p['id'] else []})
    items.sort(key=lambda i: (-Decimal(i['revenue']), i['name']))
    # Products that sold before and not at all now: a leader that vanished matters.
    gone = [{'id': p['id'], 'code': p['code'], 'name': p['name'], 'grade': then_class[key_of(p)][0], 'revenue': p['revenue']}
            for p in earlier['products'] if key_of(p) not in rows and then_class[key_of(p)][0] in ('A', 'B')]
    for g in groups.values():
        g['share'] = str((g['revenue']*100/total).quantize(Decimal('.1'))) if total else '0'
        g['revenue'] = str(g['revenue'])
    return {'days': days, 'since': str(since), 'until': str(until), 'previous': {'since': str(prev_since), 'until': str(prev_until)},
            'complete': data['complete'] and earlier['complete'], 'total': str(total), 'stock_known': stock is not None,
            'groups': list(groups.values()), 'weeks': count,
            'matrix': {a+x: sum(1 for i in items if i['grade'] == a and i['xyz'] == x) for a in 'ABC' for x in 'XYZ'}, 'items': items, 'gone': gone[:20]}
