"""Expected marketplace payouts by settlement period.

Ozon settles twice a month (1-15, 16-end): the sum of accruals in the period.
WB settles weekly (Monday-Sunday): the sum of forPay of sales and returns,
without logistics, storage and fines, which need the WB finance report.
Actual receipts are registered and reconciled on /finance/payouts/register.
"""
from .marketplace_reports import today as moscow_today
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select, func
from ..models import now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job
from .marketplace_work import coverage
from .money_v2 import PROVIDERS


def period_of(provider, day):
    if provider == 'wb':
        start = day-timedelta(days=day.weekday())
        return start, start+timedelta(days=6)
    if day.day <= 15: return day.replace(day=1), day.replace(day=15)
    return day.replace(day=16), day.replace(day=monthrange(day.year, day.month)[1])


def overview(db, user, days=90):
    tenant = user['tenant_id']; today = moscow_today(); start = today-timedelta(days=days)
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    periods = {}
    for account in accounts.values():
        kind = 'finance' if account.provider == 'ozon' else 'sales'
        jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == kind, Job.status == 'done')))
        # Summed per day in the database: parsing tens of thousands of raw
        # operations in Python took over a second.
        value = Fact.raw[('total_amount', 'amount')] if account.provider == 'ozon' else Fact.raw['forPay']
        query = select(Fact.day, func.sum(value.as_float()), func.count()).where(
            Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == kind, Fact.day >= start).group_by(Fact.day)
        for day, total, count in db.execute(query):
            since, until = period_of(account.provider, day)
            p = periods.setdefault((account.id, since), {'provider': account.provider, 'name': PROVIDERS.get(account.provider, account.provider),
                                                         'since': since, 'until': until, 'amount': Decimal(0), 'operations': 0, '_jobs': jobs})
            p['amount'] += Decimal(str(total or 0)); p['operations'] += count
    items = []
    for p in periods.values():
        jobs = p.pop('_jobs')
        first = max(p['since'], start)
        complete = coverage(jobs, first, min(p['until'], today))
        items.append({**p, 'since': str(p['since']), 'until': str(p['until']), 'amount': str(p['amount'].quantize(Decimal('.01'))),
                      'closed': p['until'] < today, 'complete': complete and first == p['since'],
                      'without': [] if p['provider'] == 'ozon' else ['логистика', 'хранение', 'штрафы']})
    items.sort(key=lambda p: (p['since'], p['provider']), reverse=True)
    return {'items': items, 'since': str(start)}
