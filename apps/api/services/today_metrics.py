"""Thirty complete Moscow days, with explicit gaps and equal comparisons.

GET never fetches marketplaces or writes snapshots. Stock history is rebuilt
from completed, retained capture pages, using that day's stock and trailing
sales. Catalog links and unit factors are the current, approved catalog.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select
from ..models import SKU
from ..security import permissions
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplacePage as Page
from . import money_v2
from .marketplace_work import coverage, instant
from .offer_units import confirmed_factor
from .access_scope_guard import sku_predicates, context_for_actor

MOSCOW = ZoneInfo('Europe/Moscow')


def days(since, until):
    for offset in range((until-since).days+1): yield since+timedelta(days=offset)


def comparison(current, previous):
    if current is None or previous is None or Decimal(previous) == 0: return None
    return str(((Decimal(current)-Decimal(previous))*100/abs(Decimal(previous))).quantize(Decimal('.1')))


def orders(db, tenant, accounts, jobs, since, until):
    before = since-timedelta(days=30)
    values = defaultdict(int)
    for account, day, quantity in db.execute(select(Fact.account_id, Fact.day, Fact.quantity).where(
            Fact.tenant_id == tenant, Fact.kind == 'orders', Fact.category == 'ordered', Fact.day >= before, Fact.day <= until)):
        if account in accounts: values[day] += quantity or 0
    def known(day):
        # A capture made during the day cannot certify that whole day, even
        # when the requested window includes it. Recheck it after midnight.
        closed = datetime.combine(day+timedelta(days=1), time.min, MOSCOW)
        return bool(accounts) and all(coverage([j for j in jobs if j.account_id == a and j.kind == 'orders'
            and instant(j.updated_at) >= closed], day, day) for a in accounts)
    def total(start, end):
        complete = all(known(day) for day in days(start, end))
        return sum(values[day] for day in days(start, end)) if complete else None
    current, previous = total(since, until), total(before, since-timedelta(days=1))
    return {'value': current, 'previous': previous, 'delta': comparison(current, previous), 'complete': current is not None,
            'daily': [{'day': str(day), 'value': values[day] if known(day) else None} for day in days(since, until)],
            'unit': 'ordered_marketplace_units', 'providers': sorted({a.provider for a in accounts.values()})}


def stock_history(db, user, accounts, jobs, since, until):
    tenant = user['tenant_id']
    ids = set(db.scalars(select(SKU.id).where(*sku_predicates(db, context_for_actor(user)), SKU.status == 'active')))
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.in_(ids)))} if ids else {}
    unconfirmed = {o.sku_id for o in offers.values() if o.account_id in accounts and confirmed_factor(o) is None}
    required = defaultdict(set)
    for offer in offers.values():
        if offer.account_id in accounts: required[offer.sku_id].add(offer.account_id)
    # Choose one successful full capture per account/day. Failed/retry pages
    # and later observations are never used to fill earlier days.
    snapshots = {}
    for job in db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'stocks', Job.status == 'done',
            Job.updated_at >= datetime.combine(since, time.min, MOSCOW),
            Job.updated_at < datetime.combine(until+timedelta(days=1), time.min, MOSCOW))):
        day = instant(job.updated_at).astimezone(MOSCOW).date()
        key = (job.account_id, day)
        old = snapshots.get(key)
        if job.account_id in accounts and (not old or (instant(job.updated_at), job.id) > (instant(old.updated_at), old.id)): snapshots[key] = job
    stock = defaultdict(lambda: defaultdict(int))
    selected = {job.id: (account, day) for (account, day), job in snapshots.items()}
    if selected:
        for job_id, payload in db.execute(select(Page.job_id, Page.payload).where(Page.tenant_id == tenant, Page.job_id.in_(selected))):
            account, day = selected[job_id]
            for row in payload:
                sku = str(row.get('nmId') if accounts[account].provider == 'wb' else row.get('sku'))
                offer = offers.get((account, sku))
                quantity = row.get('quantity') if accounts[account].provider == 'wb' else row.get('available_stock_count')
                if offer and offer.sku_id not in unconfirmed and isinstance(quantity, int) and not isinstance(quantity, bool):
                    stock[day][offer.sku_id, account] += quantity*confirmed_factor(offer)
    sold = defaultdict(lambda: defaultdict(int))
    for account, external, day, quantity in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.quantity).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= since-timedelta(days=29), Fact.day <= until)):
        offer = offers.get((account, external))
        if offer and offer.sku_id not in unconfirmed: sold[day][offer.sku_id, account] += abs(quantity or 0)*confirmed_factor(offer)
    result = []
    for day in days(since, until):
        sales_ok = {account for account in accounts if coverage([j for j in jobs if j.account_id == account and j.kind == 'sales'], day-timedelta(days=29), day)}
        count, unknown = 0, 0
        for sku in ids:
            linked = required[sku]
            if sku in unconfirmed or not linked or any((account, day) not in snapshots or account not in sales_ok for account in linked):
                unknown += 1; continue
            units = sum(sold[d][sku, account] for d in days(day-timedelta(days=29), day) for account in linked)
            available = sum(stock[day][sku, account] for account in linked)
            if units > 0 and Decimal(available)*30/units < 21: count += 1
        result.append({'day': str(day), 'value': count if ids and not unknown else None, 'unknown_products': unknown})
    return {'daily': result[-30:], 'previous': next((r['value'] for r in result if r['day'] == str(until-timedelta(days=29))), None),
            'basis': 'current_catalog_links_and_factors', 'threshold_days': 21}


def report(db, user, until):
    tenant, allowed = user['tenant_id'], permissions(user)
    since, before = until-timedelta(days=29), until-timedelta(days=59)
    accounts = money_v2.accounts_of(db, tenant)
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.status == 'done', Job.since <= until,
        Job.until >= before-timedelta(days=29), Job.kind.in_(('orders', 'sales')))))
    result = {'since': str(since), 'until': str(until), 'previous': {'since': str(before), 'until': str(since-timedelta(days=1))}}
    if 'sales.read' in allowed: result['orders'] = orders(db, tenant, accounts, jobs, since, until)
    if 'catalog.read' in allowed: result['stock'] = stock_history(db, user, accounts, jobs, since-timedelta(days=30), until)
    if 'marketplace_reports.read' in allowed:
        sales = money_v2.sales(db, user, since, until)
        ok = bool(accounts) and sales['complete']; old_ok = bool(accounts) and sales['previous_complete']
        result['revenue'] = {'value': sales['total']['current']['net'] if accounts else None, 'complete': ok,
            'basis': sales['revenue_basis'], 'period_kind': 'complete_moscow_days',
            'delta': comparison(sales['total']['current']['net'], sales['total']['previous']['net']) if ok and old_ok else None,
            'daily': [{'day': row['day'], 'value': str(sum((Decimal(v) for k, v in row.items() if k != 'day'), Decimal(0))) if ok else None} for row in sales['daily']]}
    if 'finance.read' in allowed:
        finance = money_v2.finance(db, user, before, until, include_daily=True)
        series = finance['daily']
        def margin(rows):
            if not rows or not all(r['complete'] for r in rows): return None
            revenue = sum((Decimal(r['revenue']) for r in rows), Decimal(0))
            profit = sum((Decimal(r['profit']) for r in rows), Decimal(0))
            return str((profit*100/revenue).quantize(Decimal('.1'))) if revenue > 0 else None
        current, previous = margin(series[30:]), margin(series[:30])
        current_finance = money_v2.finance(db, user, since, until)
        total = current_finance['total']
        known = (str((Decimal(total['profit_known'])*100/Decimal(total['revenue'])).quantize(Decimal('.1')))
                 if Decimal(total['revenue']) > 0 and any(p['cogs'] is not None for p in current_finance['products']) else None)
        result['margin'] = {'value': current, 'previous': previous,
            'known': known, 'complete': current is not None, 'cost_coverage': total['cost_coverage'],
            'cost_missing_count': total['cost_missing_count'],
            'cost_missing_revenue_share': total['cost_missing_revenue_share'],
            'delta': str(Decimal(current)-Decimal(previous)) if current is not None and previous is not None else None,
            'daily': [{'day': row['day'], 'value': row['margin']} for row in series[30:]],
            'gaps': current_finance['gaps']}
    return result
