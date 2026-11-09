"""Read-only management views over obligations, cash and source-backed estimates."""
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..models import now
from ..opex_models import OpexEntry,CashAccount,CashMonthlyPlan
from ..workspace_models import PurchaseOrder
from ..order_payment_models import OrderPaymentPlan,OrderPaymentEvidence
from ..security import permissions
from . import cash_ledger,order_payments,b2b_orders,payout_register_v2
from .marketplace_reports import today

ZERO=Decimal(0)
def money(value):return format(Decimal(value).quantize(Decimal('.01')),'.2f')


def require_read(user):
    from .access_scope_guard import context_for_actor
    context=context_for_actor(user)
    if 'finance.read' not in permissions(user) or context.blocked or context.brands.mode!='all' or context.categories.mode!='all':
        raise HTTPException(403,'Нет доступа к финансовым отчётам компании')


def expense_rows(db,user):
    from . import expense_requests
    rows=[];offset=0
    while True:
        result=expense_requests.listing(db,user,offset=offset,limit=100)
        rows.extend(result['items'])
        if not result['has_more']:break
        offset+=100
        if offset>=5000:raise HTTPException(409,'Сузьте период: слишком много заявок')
    return rows


def private_expenses(db,user):
    """Financial company totals include payroll, without per-person projection."""
    if cash_ledger.can_payroll(db,user):return []
    from ..expense_models import ExpenseRequest
    from . import expense_requests as service
    result=[]
    for row in db.scalars(select(ExpenseRequest).where(ExpenseRequest.tenant_id==user['tenant_id'],ExpenseRequest.is_payroll.is_(True),ExpenseRequest.correction_of.is_(None))):
        status=service.state(db,row)
        root,net,paid=service.group_totals(db,row)
        payments=service.active_payments(db,row.tenant_id,root.id)
        from ..expense_models import ExpenseAccrual
        related=select(ExpenseRequest.id).where(ExpenseRequest.tenant_id==user['tenant_id'],
            (ExpenseRequest.id==row.id)|(ExpenseRequest.correction_of==row.id))
        accruals=list(db.scalars(select(ExpenseAccrual).where(ExpenseAccrual.tenant_id==user['tenant_id'],ExpenseAccrual.request_id.in_(related))))
        if any(service.digest(r.snapshot)!=r.fingerprint for r in accruals):raise HTTPException(409,'Целостность начислений расхода нарушена')
        result.append({'id':row.id,'status':status,'allocations':row.allocations,'payment_schedule':row.payment_schedule,
            'net_amount':money(net),'paid':money(paid),'remaining':money(max(ZERO,net-paid)),
            'accruals':[{'month':r.period.strftime('%Y-%m'),'amount':money(r.amount)} for r in accruals],
            'payments':[{'amount':money(p.amount),'stage_id':p.stage_id,'void':False} for p in payments]})
    return result


def execution(db,user,since,until):
    require_read(user)
    if until<since:raise HTTPException(422,'Некорректный период отчёта')
    items=[];all_expenses=expense_rows(db,user)
    for row in all_expenses:
        if row.get('correction_of'):continue
        months=[part['month'] for part in row['allocations']]
        if not any(since.strftime('%Y-%m')<=m<=until.strftime('%Y-%m') for m in months):continue
        active=row['status'] not in ('draft','submitted','rejected','cancelled')
        related=[r for r in all_expenses if r['id']==row['id'] or r.get('payment_request_id')==row['id']]
        accrued=sum((Decimal(part['amount']) for request in related for part in request.get('accruals',[])
            if since.strftime('%Y-%m')<=part['month']<=min(until.strftime('%Y-%m'),today().strftime('%Y-%m'))),ZERO)
        owed=Decimal(row['remaining']);paid=Decimal(row['paid'])
        overdue=scheduled_remaining(row,today()-timedelta(days=1))
        items.append({'id':row['id'],'title':row['title'],'counterparty':row['counterparty'],'status':row['status'],
            'amount':row['net_amount'],'approved_amount':row['net_amount'] if active else '0.00','accrued_amount':money(accrued),
            'paid_amount':money(paid),'remaining_amount':money(owed) if active else '0.00',
            'overdue_amount':money(min(owed,overdue)) if active else '0.00','href':'/finance/requests?request='+row['id'],'source':'expense_request'})
    private_totals=defaultdict(Decimal)
    for row in private_expenses(db,user):
        if not any(since.strftime('%Y-%m')<=a['month']<=until.strftime('%Y-%m') for a in row['allocations']):continue
        private_totals['amount']+=Decimal(row['net_amount'])
        if row['status'] in ('approved','confirmed'):
            private_totals['approved_amount']+=Decimal(row['net_amount']);private_totals['paid_amount']+=Decimal(row['paid'])
            private_totals['remaining_amount']+=Decimal(row['remaining']);private_totals['overdue_amount']+=min(Decimal(row['remaining']),scheduled_remaining(row,today()-timedelta(days=1)))
        private_totals['accrued_amount']+=sum((Decimal(a['amount']) for a in row['accruals'] if since.strftime('%Y-%m')<=a['month']<=min(until.strftime('%Y-%m'),today().strftime('%Y-%m'))),ZERO)
    if private_totals:
        items.append({'id':'private-company-expenses','title':'Расходы команды без персональной детализации','counterparty':'Сводные данные','status':'aggregate',
            **{key:money(private_totals[key]) for key in ('amount','approved_amount','accrued_amount','paid_amount','remaining_amount','overdue_amount')},
            'href':'/finance/pnl','source':'expense_request'})
    plans=list(db.scalars(select(OrderPaymentPlan).where(OrderPaymentPlan.tenant_id==user['tenant_id'],OrderPaymentPlan.status=='ready')))
    views=order_payments.calendar_views(db,user,plans,since,until+timedelta(days=1))
    by_plan={r.id:r for r in plans}
    orders={r.id:r for r in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.id.in_([r.order_id for r in plans] or [''])))}
    for view in views:
        if not view['source_current']:continue
        stages=view['stages']
        if not any(since<=s['due_on']<=until for s in stages):continue
        plan=by_plan[view['id']];order=orders[plan.order_id]
        remaining=sum((Decimal(s['remaining_units'])/100 for s in stages),ZERO)
        total=Decimal(plan.total_units)/100
        items.append({'id':plan.id,'title':'Закупочный заказ '+order.id[:8],'counterparty':'Поставщик','status':order.status,
            'amount':money(total),'approved_amount':money(total),'accrued_amount':'0.00','paid_amount':money(total-remaining),
            'remaining_amount':money(remaining),'overdue_amount':money(sum((Decimal(s['remaining_units'])/100 for s in stages if s['due_on']<today()),ZERO)),
            'href':'/supply/orders/'+order.id,'source':'purchase_order'})
    keys={'requested':'amount','approved':'approved_amount','accrued':'accrued_amount','paid':'paid_amount','remaining':'remaining_amount','overdue':'overdue_amount'}
    return {'since':str(since),'until':str(until),'totals':{key:money(sum((Decimal(r[field]) for r in items),ZERO)) for key,field in keys.items()},'items':items}


def stage_amounts(row):
    """Attributed payments win; unattributed advances settle oldest stages first."""
    specific=defaultdict(Decimal);general=ZERO
    for payment in row.get('payments',[]):
        if payment.get('void'):continue
        if payment.get('stage_id'):specific[payment['stage_id']]+=Decimal(payment['amount'])
        else:general+=Decimal(payment['amount'])
    result=[]
    for stage in sorted(row['payment_schedule'],key=lambda s:(s['due_on'],s['id'])):
        remaining=max(ZERO,Decimal(stage['amount'])-specific[stage['id']])
        used=min(remaining,general);general-=used;remaining-=used
        if remaining:result.append((stage,remaining))
    # A negative correction reduces the final unpaid stages, without inventing a refund.
    excess=max(ZERO,sum((amount for _,amount in result),ZERO)-Decimal(row['remaining']))
    for index in range(len(result)-1,-1,-1):
        stage,amount=result[index];used=min(excess,amount);excess-=used;result[index]=(stage,amount-used)
    return [(s,a) for s,a in result if a]


def scheduled_remaining(row,through):
    return sum((amount for stage,amount in stage_amounts(row) if stage['due_on']<=str(through)),ZERO)


def cash_calendar(db,user,since):
    require_read(user)
    if not date(2000,1,1)<=since<=date(2099,9,30):raise HTTPException(422,'Неподдерживаемая дата календаря')
    start=since-timedelta(days=since.weekday());end=start+timedelta(weeks=13);entries=[];warnings=[];unscheduled=[]
    def warn(code,title,href=None):
        if not any(w['code']==code for w in warnings):warnings.append({'code':code,'title':title,'href':href})
    def add(identity,day,label,amount,direction,source,confidence,href=None):
        day=max(start,day)
        if not start<=day<end or Decimal(amount)<=0:return
        entries.append({'id':identity,'day':str(day),'label':label,'amount':money(amount),'direction':direction,'source':source,'confidence':confidence,'href':href})
    balances=cash_ledger.cashflow(db,user,start,end-timedelta(days=1))
    accounts=list(db.scalars(select(CashAccount).where(CashAccount.tenant_id==user['tenant_id'])))
    opening_complete=bool(balances) and all(a.opening_on<=start for a in accounts) and all(a['opening_verified'] and a['movement_coverage_complete'] and a['opening'] is not None for a in balances)
    opening=sum((Decimal(a['opening']) for a in balances if a['opening'] is not None),ZERO) if opening_complete else None
    if not opening_complete:warn('opening','Подтвердите начальные остатки и полноту банковских данных','/finance/expenses?tab=cashflow')
    plans={p.id:p for p in db.scalars(select(OrderPaymentPlan).where(OrderPaymentPlan.tenant_id==user['tenant_id'],OrderPaymentPlan.status=='ready'))}
    observed_plans={identity:(plan.version,plan.head_hash) for identity,plan in plans.items()}
    legacy=order_payments.calendar(db,user,start)
    current_plans={identity:(version,fingerprint) for identity,version,fingerprint in db.execute(
        select(OrderPaymentPlan.id,OrderPaymentPlan.version,OrderPaymentPlan.head_hash).where(
            OrderPaymentPlan.tenant_id==user['tenant_id'],OrderPaymentPlan.status=='ready'))}
    # The supplier calendar verifies the complete ready plan and exact declared
    # CashEntry hashes. Its schedule owns goods-payment dates, even when paid in
    # full or outside this window. A stale source must not hide a ledger plan.
    unverified_plans={warning['plan_id'] for warning in legacy['source_warnings']}
    scheduled_orders={plan.order_id for identity,plan in plans.items() if identity not in unverified_plans
        and current_plans.get(identity)==observed_plans[identity]}
    if current_plans!=observed_plans:warn('supplier_sources','Графики поставщиков изменились во время чтения; обновите календарь','/finance/supplier-payments')
    cash=list(db.scalars(select(OpexEntry).where(OpexEntry.tenant_id==user['tenant_id'],OpexEntry.deleted_at.is_(None),OpexEntry.day<end)))
    visible_ids=set(db.scalars(cash_ledger.visible_query(db,user).with_only_columns(OpexEntry.id)))
    private=defaultdict(Decimal)
    for row in cash:
        if row.planned:
            if row.links.get('settled_by') or row.links.get('closes_plan'):continue
            if row.id not in visible_ids:continue
            if row.direction=='out' and row.kind=='cogs_payment' and row.links.get('purchase_order_id') in scheduled_orders:continue
            add('cash-plan:'+row.id,row.day,row.category,row.amount,row.direction,'cash_plan','expected','/finance/expenses?tab=journal')
        elif start<=row.day<end:
            if row.id not in visible_ids:
                week=row.day-timedelta(days=row.day.weekday());private[(week,row.direction)]+=row.amount
            else:add('cash:'+row.id,row.day,row.category+' · '+row.counterparty,row.amount,row.direction,'bank_or_manual','confirmed','/finance/expenses?tab=journal')
    for (week,direction),amount in private.items():add('private:'+str(week)+':'+direction,week,'Расходы компании без персональной детализации',amount,direction,'private_aggregate','confirmed')
    for row in expense_rows(db,user):
        if row['status'] not in ('approved','confirmed','posted') or row.get('correction_of'):continue
        for stage,amount in stage_amounts(row):
            add('request:'+row['id']+':'+stage['id'],date.fromisoformat(stage['due_on']),row['title'],amount,'out','expense_request','expected','/finance/requests?request='+row['id'])
    private_plans=defaultdict(Decimal)
    for row in private_expenses(db,user):
        if row['status'] not in ('approved','confirmed'):continue
        for stage,amount in stage_amounts(row):
            due=max(start,date.fromisoformat(stage['due_on']));week=due-timedelta(days=due.weekday());private_plans[week]+=amount
    for week,amount in private_plans.items():
        add('private-plan:'+str(week),week,'Согласованные расходы команды без персональной детализации',amount,'out','private_aggregate','expected')
    declared=defaultdict(Decimal)
    for evidence in db.scalars(select(OrderPaymentEvidence).where(OrderPaymentEvidence.tenant_id==user['tenant_id'],OrderPaymentEvidence.plan_id.in_(plans),OrderPaymentEvidence.action=='payment',OrderPaymentEvidence.payment_units.is_not(None))):
        declared[evidence.plan_id]+=Decimal(evidence.payment_units)/100
    extra=defaultdict(Decimal)
    for row in cash:
        if not row.planned and row.direction=='out' and row.kind=='cogs_payment' and row.links.get('purchase_order_id'):
            extra[row.links['purchase_order_id']]+=row.amount
    for key,plan in plans.items():extra[plan.order_id]=max(ZERO,extra[plan.order_id]-declared.get(key,ZERO))
    for week in legacy['weeks']:
        for row in week['entries']:
            amount=abs(Decimal(row['amount']));plan=plans.get(row.get('plan_id'));confidence='expected' if plan else 'unverified'
            if plan:
                used=min(amount,extra[plan.order_id]);extra[plan.order_id]-=used;amount-=used
            add('supplier:'+row['id'],date.fromisoformat(row['day']),row['label'],amount,'out' if Decimal(row['amount'])<0 else 'in',
                'supplier_plan' if plan else 'legacy_cash_plan',confidence,'/finance/supplier-payments')
            if not plan:warn('legacy_cash','Ручные планы старого календаря требуют сверки с журналом','/finance/supplier-payments')
    if legacy['source_warnings']:warn('supplier_sources','Некоторые графики поставщиков требуют сверки основания','/finance/supplier-payments')
    for row in db.scalars(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id==user['tenant_id'],CashMonthlyPlan.period>=start.replace(day=1),CashMonthlyPlan.period<end)):
        add('monthly:'+row.id,row.period,'Месячный план: '+row.category,row.amount,'out','monthly_cash_plan','unverified','/finance/expenses?tab=matrix')
        warn('monthly_dates','Месячным планам необходимо задать точные даты оплаты','/finance/expenses?tab=matrix')
    offset=0
    while True:
        customers=b2b_orders.listing(db,user,offset=offset,limit=100)
        for row in customers['items']:
            if row['status'] not in ('confirmed','fulfilled','shipped','partially_shipped'):continue
            amount=row['summary'].get('remaining_payment')
            if amount is None:warn('b2b_sources','Расчёты с клиентами требуют сверки источников','/sales/b2b/orders');continue
            add('b2b:'+row['id'],date.fromisoformat(row['payment_due_on']),row['reference'],max(ZERO,Decimal(amount)),'in','b2b_order','expected','/sales/b2b/orders?id='+row['id'])
        if not customers['has_more']:break
        offset+=100
        if offset>=5000:raise HTTPException(409,'Слишком много заказов для календаря')
    payouts=payout_register_v2.listing(db,user)
    grouped=defaultdict(list)
    for payout in payouts['items']:
        grouped[payout['key']].append(payout)
    for key,group in grouped.items():
        payout=group[0]
        if len(group)>1:warn('payout_accounts','Выплаты нескольких кабинетов требуют отдельной сверки','/finance/payouts/register')
        expected=sum((Decimal(p['report_amount']) for p in group),ZERO) if len(group)>1 else Decimal(payout['amount'])
        remaining=expected-max(Decimal(p['received']) for p in group)
        if remaining<=0:continue
        unscheduled.append({'id':'payout:'+payout['key'],'label':payout['channel']+' · '+payout['since']+' — '+payout['until'],
            'amount':money(remaining),'source':'marketplace_payout','confidence':'expected' if len(group)==1 and payout['complete'] else 'unverified','href':'/finance/payouts/register'})
    if unscheduled:warn('payout_dates','Ожидаемые выплаты площадок не имеют подтверждённых дат. Они показаны отдельно от недельного остатка','/finance/payouts/register')
    complete=opening_complete and not warnings
    balance=opening;weeks=[]
    for index in range(13):
        week=start+timedelta(weeks=index);following=week+timedelta(days=7)
        own=[e for e in entries if str(week)<=e['day']<str(following)]
        incoming=sum((Decimal(e['amount']) for e in own if e['direction']=='in'),ZERO)
        outgoing=sum((Decimal(e['amount']) for e in own if e['direction']=='out'),ZERO)
        if balance is not None:balance+=incoming-outgoing
        weeks.append({'since':str(week),'until':str(following-timedelta(days=1)),'income':money(incoming),'outgoing':money(outgoing),
            'net':money(incoming-outgoing),'balance':money(balance) if complete else None,'entries':sorted(own,key=lambda e:(e['day'],e['id']))})
    return {'since':str(start),'until':str(end-timedelta(days=1)),'as_of':now().isoformat(),'opening_balance':money(opening) if opening is not None else None,
        'opening_complete':opening_complete,'complete':complete,'warnings':warnings,'weeks':weeks,'unscheduled':unscheduled}
