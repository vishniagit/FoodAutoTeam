"""Expected marketplace payouts by settlement period.

Ozon settles twice a month (1-15, 16-end): the sum of accruals in the period.
WB settles weekly (Monday-Sunday): «Итого к оплате» from the WB finance report
once it covers the week, else the sum of forPay of sales and returns (without
logistics, storage and fines).
Actual receipts are registered and reconciled on /finance/payouts/register.
"""
from .marketplace_reports import today as moscow_today
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import case, select, func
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


def wb_payout():
    """«Итого к оплате» of one WB finance report row, summed in the database:
    a sale adds forPay, a return subtracts it, service rows subtract what WB
    withholds (see money_v2.wb_operations, which splits the same row)."""
    def number(key): return func.coalesce(Fact.raw[key].as_float(), 0)
    document, operation = Fact.raw['docTypeName'].as_string(), Fact.raw['sellerOperName'].as_string()
    paid = case((operation.in_(('Продажа', 'Возврат')) & (document == 'Возврат'), -func.abs(number('forPay'))),
                (operation.in_(('Продажа', 'Возврат')) & (document == 'Продажа'), func.abs(number('forPay'))), else_=number('forPay'))
    return paid-number('deliveryService')-number('rebillLogisticCost')-number('paidStorage')-number('paidAcceptance') \
        -number('penalty')-number('deduction')+number('additionalPayment')


def overview(db, user, days=90):
    tenant = user['tenant_id']; today = moscow_today(); start = today-timedelta(days=days)
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    periods = {}
    for account in accounts.values():
        # Market's realization and service reports are not its settlement
        # schedule. Never apply WB weeks/Ozon half-months to a third provider.
        if account.provider not in ('wb', 'ozon'): continue
        # WB weeks come from the finance report where it is loaded and from
        # sales (forPay, before logistics, storage and fines) otherwise.
        sources = [('finance', Fact.raw[('total_amount', 'amount')].as_float())] if account.provider == 'ozon' else [('finance', wb_payout()), ('sales', Fact.raw['forPay'].as_float())]
        for kind, value in sources:
            jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == kind, Job.status == 'done')))
            # Summed per day in the database: parsing tens of thousands of raw
            # operations in Python took over a second.
            query = select(Fact.day, func.sum(value), func.count()).where(
                Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == kind, Fact.day >= start).group_by(Fact.day)
            for day, total, count in db.execute(query):
                since, until = period_of(account.provider, day)
                p = periods.setdefault((account.id, since, kind), {'provider': account.provider, 'name': PROVIDERS.get(account.provider, account.provider),
                                                                   'since': since, 'until': until, 'amount': Decimal(0), 'operations': 0, '_jobs': jobs, '_kind': kind})
                p['amount'] += Decimal(str(total or 0)); p['operations'] += count
    items, chosen = [], {}
    for (account_id, since, kind), p in periods.items():
        jobs = p.pop('_jobs')
        first = max(p['since'], start)
        p['_complete'] = coverage(jobs, first, min(p['until'], today)) and first == p['since']
        # One row per account and period: a complete finance week wins.
        best = chosen.get((account_id, since))
        if best is None or (kind == 'finance' and p['_complete']) or (best['_kind'] == 'finance' and not best['_complete'] and kind == 'sales'):
            chosen[(account_id, since)] = p
    for p in chosen.values():
        kind, complete = p.pop('_kind'), p.pop('_complete')
        items.append({**p, 'since': str(p['since']), 'until': str(p['until']), 'amount': str(Decimal(p['amount']).quantize(Decimal('.01'))),
                      'closed': p['until'] < today, 'complete': complete,
                      'without': [] if p['provider'] == 'ozon' or kind == 'finance' else ['логистика', 'хранение', 'штрафы']})
    items.sort(key=lambda p: (p['since'], p['provider']), reverse=True)
    return {'items': items, 'since': str(start)}
