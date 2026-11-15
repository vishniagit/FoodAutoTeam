"""One business-cost projection for P&L, expense structure and finance overviews.

Recognize approved services once, subtract their linked cash allocations, and
keep bank tax payments, financing and unresolved transactions outside profit.
This module deliberately has no dependency on marketplace/money read models.
"""
from calendar import monthrange
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import or_,select
from ..opex_models import CashCategory
from . import cash_ledger
from .expense_requests import allocated_payment_amounts,recognized_accruals
from .opex import money

ZERO=Decimal(0)
PNL_CODES={'company_opex','advertising','fulfillment','delivery','interest','other_income','writeoffs','depreciation','sales','cogs'}
# Journal advertising counts in profit under these policies. 'both' is for companies whose
# bank advertising (bloggers, social media) is not a top-up of a marketplace ad account.
BANK_ADS={'bank','both'}


def category_pnl(row,categories):
    if row.kind in {'tax','financing','transfer','marketplace_income','unclassified'}:return None
    configured=getattr(categories.get(row.category_code),'pnl_code',None)
    if configured in PNL_CODES:return configured
    if row.kind=='financial_expense':return 'interest'
    if row.kind not in {'opex','salary'}:return None
    return {'ads':'advertising','fulfillment':'fulfillment','delivery':'delivery'}.get(row.category_code,'company_opex')


def projection(db,tenant,since,until,*,hide_payroll=False):
    ledger=cash_ledger.accrual_rows(db,tenant,since,until)
    mapped=allocated_payment_amounts(db,tenant,ids=[row.id for row in ledger])
    recognized=recognized_accruals(db,tenant,since,until)
    catalog={row.code:row for row in db.scalars(select(CashCategory).where(CashCategory.tenant_id==tenant))}
    private=set()
    if hide_payroll:
        from ..cash_audit_models import CashEntryRevision
        private=set(db.scalars(select(CashEntryRevision.entry_id).where(CashEntryRevision.tenant_id==tenant,
            or_(CashEntryRevision.snapshot['kind'].as_string()=='salary',CashEntryRevision.snapshot['category_code'].as_string()=='salary'))))
    ledger_by_pnl=defaultdict(Decimal);by_pnl=defaultdict(Decimal);categories=defaultdict(Decimal)
    monthly=bool(recognized);count=0;prorated=ZERO;tax_payments=ZERO
    policy=cash_ledger.db_policy(db,tenant) if hasattr(cash_ledger,'db_policy') else None
    if policy is None:
        from ..opex_models import CashPolicy
        policy=db.scalar(select(CashPolicy).where(CashPolicy.tenant_id==tenant))
    ads_source=policy.ads_source if policy else 'unresolved'
    valid=[]
    for row in ledger:
        if row.review or row.kind=='unclassified':continue
        amount=row.amount-mapped.get(row.id,ZERO)
        income_code=category_pnl(row,catalog) in {'sales','other_income'}
        if (row.direction == 'out' if income_code else row.direction == 'in'):amount=-amount
        if row.kind=='tax':tax_payments+=amount;continue
        code=category_pnl(row,catalog)
        if code is None:continue
        valid.append(row);count+=1
        ledger_by_pnl[code]+=amount
        if code!='advertising' or ads_source in BANK_ADS:by_pnl[code]+=amount
        category={'advertising':'ads','fulfillment':'fulfillment','delivery':'delivery','interest':'interest'}.get(code,
            'salary' if row.kind=='salary' else row.category_code or row.kind)
        if hide_payroll and (row.id in private or row.kind=='salary' or row.category_code=='salary' or row.source.get('split_payroll')):
            category='_private_ads' if code=='advertising' else '_private'
        categories[category]+=amount
        if row.period is not None:
            monthly=True
            end=row.period.replace(day=monthrange(row.period.year,row.period.month)[1])
            if code!='interest' and (code!='advertising' or ads_source in BANK_ADS):
                prorated+=amount*Decimal(max(0,(min(until,end)-max(since,row.period)).days+1))/Decimal(end.day)
        elif code!='interest' and (code!='advertising' or ads_source in BANK_ADS):prorated+=amount
    approved_ads=ZERO
    for row in recognized:
        by_pnl[row.pnl_code]+=row.amount;count+=1
        private_row=hide_payroll and row.snapshot.get('is_payroll')
        category=('_private_ads' if row.pnl_code=='advertising' else '_private') if private_row else {
            'company_opex':'_expense_company_opex','advertising':'ads','interest':'interest'}.get(row.pnl_code,row.pnl_code)
        categories[category]+=row.amount
        if row.pnl_code=='advertising':approved_ads+=row.amount
        if row.pnl_code!='interest':
            end=row.period.replace(day=monthrange(row.period.year,row.period.month)[1])
            prorated+=row.amount*Decimal(max(0,(min(until,end)-max(since,row.period)).days+1))/Decimal(end.day)
    pending=cash_ledger.pending_import(db,tenant,since,until)
    unresolved=[row for row in ledger if row.review or row.kind=='unclassified']
    full_months=since.day==1 and (until+timedelta(days=1)).day==1
    opex=sum((amount for code,amount in by_pnl.items() if code not in {'interest','sales','other_income','cogs'}),ZERO)
    summary={'count':count,'ads_source':ads_source,'compatible_window':not monthly or full_months,
        'opex':money(opex),'financial_expense':money(by_pnl['interest']),
        'bank_ads':money(ledger_by_pnl['advertising']),'tax_payments':money(tax_payments),
        'opex_prorated':money(prorated) if count and monthly and not full_months else None,
        'unclassified_out':{'amount':money(sum((row.amount for row in ledger if row.kind=='unclassified'),ZERO)),
            'count':sum(row.kind=='unclassified' for row in ledger)},
        'unresolved_out':{'amount':money(sum((row.amount for row in unresolved),pending['amount'])),'count':len(unresolved)+pending['count']},
        'review_count':sum(row.review for row in ledger),'pending_import':{'amount':money(pending['amount']),'count':pending['count']},
        'accrual_since':str(since.replace(day=1)),'accrual_until':str(until.replace(day=1))}
    return {'ledger':ledger,'valid_ledger':valid,'mapped':mapped,'recognized':recognized,'catalog':catalog,
        'ledger_by_pnl':dict(ledger_by_pnl),'by_pnl':dict(by_pnl),'categories':{key:money(value) for key,value in categories.items()},
        'approved_advertising':approved_ads,'summary':summary}
