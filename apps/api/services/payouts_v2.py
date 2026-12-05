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
from sqlalchemy import Numeric, String, cast, column, select, func, true, or_, and_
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


def wb_payout(raw=None, db=None):
    """Use the same signed settlement components as the detailed WB report."""
    from .wb_finance_math import sql_split
    from .search import contains_text
    def field(key):return raw.c[key] if raw is not None else Fact.raw[key].as_string()
    def contains(value,term):
        return contains_text(db,[value],term) if db is not None else func.lower(value).contains(term)
    return sql_split(field,contains)['payout']


def settlement_accounts(db, tenant):
    return list(db.scalars(select(Account).where(Account.tenant_id == tenant)))


def overview(db, user, days=None):
    # Settlement periods remain available until reconciled, regardless of age.
    tenant = user['tenant_id']; today = moscow_today(); start = date(2000, 1, 1)
    accounts = settlement_accounts(db, tenant)
    periods = {}
    for account in accounts:
        # Market's realization and service reports are not its settlement
        # schedule. Never apply WB weeks/Ozon half-months to a third provider.
        if account.provider not in ('wb', 'ozon'): continue
        # WB weeks come from the finance report where it is loaded and from
        # sales (forPay, before logistics, storage and fines) otherwise.
        raw = None
        if account.provider == 'wb' and db.get_bind().dialect.name == 'postgresql':
            from .wb_finance_math import MONEY_FIELDS
            fields = ('docTypeName','sellerOperName','bonusTypeName','quantity',*MONEY_FIELDS)
            raw = func.json_to_record(Fact.raw).table_valued(*(column(key, String) for key in fields)).render_derived(with_types=True).lateral()
        sources = [('finance', cast(Fact.raw[('total_amount', 'amount')].as_string(), Numeric(24, 6)))] if account.provider == 'ozon' else [('finance', wb_payout(raw,db)), ('sales', cast(Fact.raw['forPay'].as_string(), Numeric(24, 6)))]
        finance_jobs=[]
        for kind, value in sources:
            jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == kind, Job.status == 'done')))
            if kind=='finance':finance_jobs=jobs
            # Summed per day in the database: parsing tens of thousands of raw
            # operations in Python took over a second.
            query = select(Fact.day, func.sum(value), func.count()).where(
                Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == kind, Fact.day >= start).group_by(Fact.day)
            if raw is not None and kind == 'finance':
                query = query.select_from(Fact).join(raw, true())
            if kind=='sales' and finance_jobs:
                # Sales are only a fallback: don't parse their JSON again for
                # complete finance weeks that will win the selection anyway.
                first=period_of('wb',min(j.since for j in finance_jobs))[0]
                covered=[]
                while first<=today:
                    last=first+timedelta(days=6)
                    if coverage(finance_jobs,first,min(last,today)):
                        covered.append(and_(Fact.day>=first,Fact.day<=last))
                    first+=timedelta(days=7)
                if covered:query=query.where(~or_(*covered))
            for day, total, count in db.execute(query):
                since, until = period_of(account.provider, day)
                p = periods.setdefault((account.id, since, kind), {'account_id': account.id, 'provider': account.provider, 'name': PROVIDERS.get(account.provider, account.provider),
                                                                   'account_label': account.label,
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
