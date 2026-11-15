"""Approval-backed expense recognition, independent from actual cash movements."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from uuid import NAMESPACE_URL,uuid4,uuid5

from fastapi import HTTPException
from sqlalchemy import and_,exists,func,or_,select

from ..expense_models import ExpenseRequest as Request,ExpenseRevision as Revision,ExpenseAccrual as Accrual,ExpensePaymentAllocation as Payment,ExpensePaymentVoid as Void
from ..models import Approval,ApprovalDecision,ApprovalTemplate,Notification,now
from ..opex_models import OpexEntry,CashPayrollGrant
from ..pnl_models import PnlMonth
from ..security import permissions
from . import cash_ledger
from .pnl_period_lock import assert_request_open, assert_entry_open
from .audit import log
from .catalog_code_reservation import writer_lease
from .marketplace_reports import today
from .operations import claim
from .pagination import utc

LABELS={'company_opex':'Команда, офис и сервисы','advertising':'Реклама','fulfillment':'Фулфилмент','delivery':'Доставка до МП','interest':'Проценты и финансовые расходы'}
FIELDS=('title','counterparty','amount','currency','pnl_code','allocations','payment_schedule','source_note','documents','is_payroll','correction_of')


def digest(value):return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def money(value):return format(Decimal(value).quantize(Decimal('.01')),'.2f')
def serial(value):return json.loads(json.dumps(value,default=str,ensure_ascii=False))


def visible_expense_predicate(user,model=Request):
    if 'finance.read' not in permissions(user):return model.id.is_(None)
    private=False if user.get('demo') or user['id'].startswith('demo:') else exists(select(CashPayrollGrant.id).where(
        CashPayrollGrant.tenant_id==user['tenant_id'],CashPayrollGrant.subject_hash==sha256(user['id'].encode()).hexdigest()))
    return and_(model.tenant_id==user['tenant_id'],or_(model.is_payroll.is_(False),private))


def can_read_approval(db,user,approval):
    if 'finance.read' not in permissions(user):return False
    if not approval.snapshot.get('is_payroll'):return True
    return db is not None and cash_ledger.can_payroll(db,user)


def authorize(user,write=False):
    if ('finance.write' if write else 'finance.read') not in permissions(user):raise HTTPException(403,'Нет доступа к заявкам на расходы')


def owned(db,user,identity,lock=False):
    authorize(user)
    query=select(Request).where(Request.id==identity,visible_expense_predicate(user))
    row=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None:raise HTTPException(404,'Заявка на расход не найдена')
    return row


def approval(db,row):
    return db.scalar(select(Approval).where(Approval.tenant_id==row.tenant_id,Approval.id==row.approval_id)) if row.approval_id else None


def state(db,row):
    if row.status!='submitted':return row.status
    current=approval(db,row)
    return current.status if current and current.status in {'approved','rejected'} else 'submitted'


def active_payments(db,tenant,request_id=None,cash_ids=None):
    query=select(Payment).where(Payment.tenant_id==tenant,~exists(select(Void.id).where(Void.tenant_id==tenant,Void.allocation_id==Payment.id)))
    if request_id is not None:query=query.where(Payment.request_id==request_id)
    if cash_ids is not None:query=query.where(Payment.cash_entry_id.in_(list(cash_ids)))
    return list(db.scalars(query.order_by(Payment.created_at,Payment.id)))


def allocated_payment_amounts(db,tenant,ids=None):
    totals={}
    for row in active_payments(db,tenant,cash_ids=ids):totals[row.cash_entry_id]=totals.get(row.cash_entry_id,Decimal(0))+row.amount
    return totals


def assert_cash_editable(db,tenant,identity):
    if active_payments(db,tenant,cash_ids=[identity]):
        raise HTTPException(409,'Платёж распределён по расходам. Сначала отмените распределения с причиной')


def group_totals(db,row):
    root=db.get(Request,row.correction_of) if row.correction_of else row
    adjustments=db.scalars(select(Request.amount).where(Request.tenant_id==root.tenant_id,Request.correction_of==root.id,Request.status=='confirmed'))
    net=root.amount+sum(adjustments,Decimal(0));paid=sum((item.amount for item in active_payments(db,root.tenant_id,root.id)),Decimal(0))
    return root,net,paid


def present(db,user,row):
    current=approval(db,row);status=state(db,row);root,net,paid=group_totals(db,row)
    voids=set(db.scalars(select(Void.allocation_id).where(Void.tenant_id==row.tenant_id,Void.request_id==root.id)))
    payments=list(db.scalars(select(Payment).where(Payment.tenant_id==row.tenant_id,Payment.request_id==root.id).order_by(Payment.created_at,Payment.id)))
    accruals=list(db.scalars(select(Accrual).where(Accrual.tenant_id==row.tenant_id,Accrual.request_id==row.id).order_by(Accrual.period)))
    write='finance.write' in permissions(user)
    return {'id':row.id,'version':row.version,'status':status,**{field:money(getattr(row,field)) if field=='amount' else getattr(row,field) for field in FIELDS},
        'approval_id':row.approval_id,'approval_version':current.version if current else None,'payment_request_id':root.id,
        'paid':money(paid),'net_amount':money(net),'remaining':money(max(Decimal(0),net-paid)),'overpaid':money(max(Decimal(0),paid-net)),
        'accruals':[{'id':a.id,'month':a.period.strftime('%Y-%m'),'amount':money(a.amount),'pnl_code':a.pnl_code} for a in accruals],
        'payments':[{'id':p.id,'cash_entry_id':p.cash_entry_id,'cash_version':p.cash_version,'amount':money(p.amount),'paid_on':str(p.paid_on),
            'stage_id':p.stage_id,'void':p.id in voids} for p in payments],
        'created_at':utc(row.created_at),'updated_at':utc(row.updated_at),
        'can':{'edit':write and status in {'draft','submitted','approved','rejected'},'submit':write and status in {'draft','rejected'},
            'confirm':write and status=='approved','cancel':write and status not in {'confirmed','cancelled'},
            'pay':write and root.id==row.id and status in {'approved','confirmed'},'correct':write and row.status=='confirmed' and not row.correction_of}}


def replay(db,user,body,action,identity=None):
    request_hash=digest({'actor':user['id'],'action':action,'id':identity,'body':body.model_dump(mode='json')})
    prior=db.scalar(select(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.request_key==str(body.request_key)))
    if prior:
        if prior.request_hash!=request_hash:raise HTTPException(409,'Ключ запроса использован с другими параметрами')
        if digest(prior.snapshot)!=prior.fingerprint:raise HTTPException(409,'Целостность истории расхода нарушена')
        return request_hash,{**present(db,user,owned(db,user,prior.request_id)),'unchanged':True}
    return request_hash,None


def append(db,user,row,body,action,request_hash,reason=''):
    db.flush()
    snapshot=serial({field:getattr(row,field) for field in (*FIELDS,'id','version','status','approval_id')})
    db.add(Revision(tenant_id=user['tenant_id'],request_id=row.id,revision=row.version,request_key=str(body.request_key),
        request_hash=request_hash,action=action,reason=reason,snapshot=snapshot,fingerprint=digest(snapshot),created_by=user['id']))
    log(db,user,'expense.'+action,{'id':row.id,'version':row.version,'is_payroll':row.is_payroll})
    db.flush();return {**present(db,user,row),'unchanged':False}


def check_correction(db,user,values):
    if values['is_payroll']:cash_ledger.payroll_required(db,user)
    if not values['correction_of']:return
    root=owned(db,user,values['correction_of'],True)
    if root.status!='confirmed' or root.correction_of:raise HTTPException(422,'Корректировка создаётся к исходному проведённому расходу')
    if any(values[field]!=getattr(root,field) for field in ('pnl_code','counterparty','is_payroll')):
        raise HTTPException(422,'Корректировка сохраняет статью, контрагента и допуск ФОТ исходного расхода')


def create(db,user,body):
    authorize(user,True);writer_lease(db)
    request_hash,old=replay(db,user,body,'created')
    if old:return old
    assert_request_open(db,user['tenant_id'],body.allocations)
    values=body.model_dump(mode='json',exclude={'request_key'});check_correction(db,user,values);values['amount']=Decimal(values['amount'])
    row=Request(tenant_id=user['tenant_id'],created_by=user['id'],**values);db.add(row);db.flush()
    return append(db,user,row,body,'created',request_hash)


def edit(db,user,identity,body):
    authorize(user,True);writer_lease(db);row=owned(db,user,identity,True)
    request_hash,old=replay(db,user,body,'revised',identity)
    if old:return old
    assert_request_open(db,user['tenant_id'],row.allocations)
    if hasattr(body,'allocations'):assert_request_open(db,user['tenant_id'],body.allocations)
    if row.version!=body.version:raise HTTPException(409,'Заявка изменилась; обновите данные')
    if row.status in {'confirmed','cancelled'}:raise HTTPException(409,'Проведённый расход изменяется отдельной корректировкой')
    if active_payments(db,row.tenant_id,row.id):raise HTTPException(409,'Сначала отмените распределения оплат, затем измените заявку')
    values=body.model_dump(mode='json',exclude={'version','request_key'});check_correction(db,user,values);values['amount']=Decimal(values['amount'])
    if values['correction_of']!=row.correction_of:raise HTTPException(422,'Основание корректировки нельзя заменить')
    current=approval(db,row)
    if current and current.status in {'pending','approved'}:
        current.status='invalidated';current.version+=1
        for n in db.scalars(select(Notification).where(Notification.tenant_id==row.tenant_id,Notification.kind=='approval.waiting',
            Notification.object_ref.in_([current.id+':'+str(i) for i in range(len(current.route))]),Notification.resolved_at.is_(None))):n.resolved_at=now()
    claim(db,row,body.version)
    for field,value in values.items():setattr(row,field,value)
    row.status='draft';row.approval_id=None;row.terms_version=row.version
    return append(db,user,row,body,'revised',request_hash)


def action(db,user,identity,body,operation):
    from . import approval_gates as gates,approval_objects as objects
    authorize(user,True);writer_lease(db);row=owned(db,user,identity,True)
    request_hash,old=replay(db,user,body,operation,identity)
    if old:return old
    assert_request_open(db,user['tenant_id'],row.allocations)
    if hasattr(body,'allocations'):assert_request_open(db,user['tenant_id'],body.allocations)
    if row.version!=body.version:raise HTTPException(409,'Заявка изменилась; обновите данные')
    status=state(db,row)
    if operation=='submitted':
        if status not in {'draft','rejected'}:raise HTTPException(422,'На согласование отправляется черновик')
        claim(db,row,body.version);row.status='submitted';row.terms_version=row.version;db.flush()
        previous=list(db.scalars(select(Approval).where(Approval.tenant_id==row.tenant_id,Approval.object_type=='expense_request',
            Approval.object_id==row.id,Approval.status.in_(['pending','approved'])).with_for_update()))
        for stale in previous:
            stale.status='invalidated';stale.version+=1
            for n in db.scalars(select(Notification).where(Notification.tenant_id==row.tenant_id,Notification.kind=='approval.waiting',
                Notification.object_ref.in_([stale.id+':'+str(i) for i in range(len(stale.route))]),Notification.resolved_at.is_(None))):n.resolved_at=now()
        db.flush()
        required=gates.requirements(db,row.tenant_id,'expense_request',row)
        template=db.scalar(select(ApprovalTemplate).where(ApprovalTemplate.tenant_id==row.tenant_id,ApprovalTemplate.name=='Расходы: руководитель'))
        if template is None:
            template=ApprovalTemplate(tenant_id=row.tenant_id,name='Расходы: руководитель',roles=['head'],mode='sequential');db.add(template);db.flush()
        review=Approval(tenant_id=row.tenant_id,title='Согласование расхода ФОТ' if row.is_payroll else row.title,description='Заявка на расход',
            requester=user['id'],requester_roles=user['roles'],template_id=template.id,route=required['required_roles'],mode=required['mode'],
            object_type='expense_request',object_id=row.id,object_version=row.terms_version,snapshot=objects.snapshot('expense_request',row))
        db.add(review);db.flush();gates.bind_approval(db,review,required);row.approval_id=review.id
        route=review.route if review.mode=='parallel' else review.route[:1]
        for step,role in enumerate(route):db.add(Notification(tenant_id=row.tenant_id,kind='approval.waiting',object_ref=review.id+':'+str(step),role=role,
            title='Требуется согласование расхода ФОТ' if row.is_payroll else 'Требуется согласование: '+row.title))
    elif operation=='confirmed':
        if status!='approved':raise HTTPException(422,'Сначала нужно согласование руководителя')
        periods=sorted(date.fromisoformat(value['month']+'-01') for value in row.allocations)
        closed=db.scalar(select(PnlMonth.month).where(PnlMonth.tenant_id==row.tenant_id,PnlMonth.month.in_(periods),PnlMonth.status=='closed').order_by(PnlMonth.month).with_for_update())
        if closed:raise HTTPException(409,'Месяц '+closed.strftime('%Y-%m')+' закрыт. Руководителю нужно открыть корректировку P&L')
        if row.pnl_code in {'delivery','fulfillment'}:
            books=list(db.scalars(select(PnlMonth).where(PnlMonth.tenant_id==row.tenant_id,PnlMonth.month.in_(periods))))
            if any(book.settings.get('delivery_treatment')=='included_in_cogs' for book in books):
                raise HTTPException(422,'Доставка/фулфилмент включены в себестоимость. Подтвердите journal_opex в P&L или исправьте классификацию')
        if row.correction_of:
            root=owned(db,user,row.correction_of,True);_,net,_=group_totals(db,root)
            if net+row.amount<0:raise HTTPException(422,'Сторно превышает признанную сумму исходного расхода')
            if row.amount<0:
                family=select(Request.id).where(Request.tenant_id==row.tenant_id,or_(Request.id==root.id,
                    and_(Request.correction_of==root.id,Request.status=='confirmed')))
                remaining={period:Decimal(amount) for period,amount in db.execute(select(Accrual.period,func.sum(Accrual.amount)).where(
                    Accrual.tenant_id==row.tenant_id,Accrual.request_id.in_(family)).group_by(Accrual.period))}
                if any(remaining.get(date.fromisoformat(a['month']+'-01'),Decimal(0))+Decimal(a['amount'])<0 for a in row.allocations):
                    raise HTTPException(422,'Сторно превышает сумму исходного расхода в выбранном месяце')
        execution=gates.consume_gate(db,user,'expense_request',row,'confirm_expense')
        if execution is None:raise HTTPException(409,'Для признания расхода требуется действующее согласование руководителя')
        source=objects.snapshot('expense_request',row)
        for allocation,period in zip(sorted(row.allocations,key=lambda value:value['month']),periods):
            snap={**source,'period':str(period),'amount':allocation['amount'],'approval_id':row.approval_id,'execution_id':execution.id,'reason':body.reason}
            db.add(Accrual(tenant_id=row.tenant_id,request_id=row.id,request_version=row.terms_version,period=period,pnl_code=row.pnl_code,
                amount=Decimal(allocation['amount']),reference=row.source_note,snapshot=snap,fingerprint=digest(snap),created_by=user['id']))
        row.confirmed_version=row.version;claim(db,row,body.version);row.status='confirmed'
    elif operation=='cancelled':
        if row.status in {'confirmed','cancelled'}:raise HTTPException(422,'Проведённый расход отменяется корректирующей заявкой')
        if active_payments(db,row.tenant_id,row.id):raise HTTPException(409,'Сначала отмените распределения существующих оплат')
        current=approval(db,row)
        if current and current.status in {'pending','approved'}:
            current.status='invalidated';current.version+=1
            for n in db.scalars(select(Notification).where(Notification.tenant_id==row.tenant_id,Notification.kind=='approval.waiting',
                Notification.object_ref.in_([current.id+':'+str(i) for i in range(len(current.route))]),Notification.resolved_at.is_(None))):n.resolved_at=now()
        claim(db,row,body.version);row.status='cancelled'
    else:raise HTTPException(422,'Неизвестное действие')
    return append(db,user,row,body,operation,request_hash,getattr(body,'reason',''))


def cash_snapshot(row):
    return {'id':row.id,'version':row.version,'amount':money(row.amount),'day':str(row.day),'period':str(row.period),
        'direction':row.direction,'kind':row.kind,'planned':row.planned,'review':row.review,'deleted':row.deleted_at is not None}


def allocate(db,user,identity,body):
    authorize(user,True);writer_lease(db);row=owned(db,user,identity,True)
    request_hash,old=replay(db,user,body,'payment_allocated',identity)
    if old:return old
    assert_request_open(db,user['tenant_id'],row.allocations)
    if hasattr(body,'allocations'):assert_request_open(db,user['tenant_id'],body.allocations)
    if row.version!=body.version:raise HTTPException(409,'Заявка изменилась; обновите данные')
    if row.correction_of or state(db,row) not in {'approved','confirmed'}:raise HTTPException(422,'Оплата относится к согласованной исходной заявке')
    source=db.scalar(cash_ledger.visible_query(db,user).where(OpexEntry.id==body.cash_entry_id).with_for_update().execution_options(populate_existing=True))
    if source is None:raise HTTPException(404,'Банковская операция недоступна')
    assert_entry_open(db,user['tenant_id'],source)
    if source.source.get('split_key'):raise HTTPException(422,'Разделённый платёж уже разнесён по частям; выберите другую операцию')
    if source.version!=body.cash_version:raise HTTPException(409,'Банковская операция изменилась; перечитайте источник')
    if source.direction!='out' or source.planned or source.review or source.kind not in {'opex','salary','financial_expense'}:
        raise HTTPException(422,'Выберите фактический проверенный исходящий платёж по расходам')
    if (source.kind=='salary')!=row.is_payroll:raise HTTPException(422,'Оплата ФОТ связывается только с защищённой заявкой ФОТ')
    _,net,paid=group_totals(db,row)
    allocated=allocated_payment_amounts(db,row.tenant_id,[source.id]).get(source.id,Decimal(0))
    if allocated+body.amount>source.amount or paid+body.amount>net:raise HTTPException(422,'Распределение превышает остаток платежа или расхода')
    if body.stage_id:
        stage=next((value for value in row.payment_schedule if value['id']==body.stage_id),None)
        if stage is None:raise HTTPException(422,'Этап отсутствует в графике')
        used=sum((p.amount for p in active_payments(db,row.tenant_id,row.id) if p.stage_id==body.stage_id),Decimal(0))
        if used+body.amount>Decimal(stage['amount']):raise HTTPException(422,'Оплата превышает сумму этапа')
    db.add(Payment(tenant_id=row.tenant_id,request_id=row.id,cash_entry_id=source.id,cash_version=source.version,cash_source_hash=digest(cash_snapshot(source)),
        amount=body.amount,paid_on=source.day,stage_id=body.stage_id,reason=body.reason,created_by=user['id']))
    claim(db,row,body.version)
    return append(db,user,row,body,'payment_allocated',request_hash,body.reason)


def unallocate(db,user,identity,allocation_id,body):
    authorize(user,True);writer_lease(db);row=owned(db,user,identity,True)
    request_hash,old=replay(db,user,body,'payment_void:'+allocation_id,identity)
    if old:return old
    assert_request_open(db,user['tenant_id'],row.allocations)
    if hasattr(body,'allocations'):assert_request_open(db,user['tenant_id'],body.allocations)
    if row.version!=body.version:raise HTTPException(409,'Заявка изменилась; обновите данные')
    allocation=db.scalar(select(Payment).where(Payment.tenant_id==row.tenant_id,Payment.request_id==row.id,Payment.id==allocation_id))
    if allocation is None:raise HTTPException(404,'Распределение не найдено')
    source=db.scalar(select(OpexEntry).where(OpexEntry.tenant_id==row.tenant_id,OpexEntry.id==allocation.cash_entry_id).with_for_update())
    if source:assert_entry_open(db,user['tenant_id'],source)
    if db.scalar(select(Void.id).where(Void.tenant_id==row.tenant_id,Void.allocation_id==allocation.id)):raise HTTPException(409,'Распределение уже отменено')
    db.add(Void(tenant_id=row.tenant_id,request_id=row.id,allocation_id=allocation.id,reason=body.reason,created_by=user['id']))
    claim(db,row,body.version)
    return append(db,user,row,body,'payment_void:'+allocation_id,request_hash,body.reason)


def listing(db,user,status=None,offset=0,limit=25):
    authorize(user)
    # Status derived from approvals must be filtered before paging.
    effective=select(Request).outerjoin(Approval,and_(Approval.id==Request.approval_id,Approval.tenant_id==Request.tenant_id)).where(visible_expense_predicate(user))
    if status in {'approved','rejected'}:effective=effective.where(Request.status=='submitted',Approval.status==status)
    elif status=='submitted':effective=effective.where(Request.status=='submitted',or_(Approval.status=='pending',Approval.id.is_(None)))
    elif status:effective=effective.where(Request.status==status)
    rows=list(db.scalars(effective.order_by(Request.created_at.desc(),Request.id.desc()).offset(offset).limit(limit+1)))
    return {'items':[present(db,user,row) for row in rows[:limit]],'offset':offset,'limit':limit,'has_more':len(rows)>limit}


def options(db,user):
    authorize(user)
    return {'pnl_codes':[{'code':code,'label':label} for code,label in LABELS.items()],'currency':'RUB',
        'can_payroll':cash_ledger.can_payroll(db,user),'can_write':'finance.write' in permissions(user)}


def payment_options(db,user,request_id=None,q='',offset=0):
    authorize(user)
    request=owned(db,user,request_id) if request_id else None
    query=cash_ledger.visible_query(db,user).where(OpexEntry.direction=='out',OpexEntry.planned.is_(False),OpexEntry.review.is_(False),
        OpexEntry.kind.in_(['opex','salary','financial_expense']),OpexEntry.source['split_key'].as_string().is_(None))
    if request:query=query.where(OpexEntry.kind=='salary' if request.is_payroll else OpexEntry.kind!='salary')
    if q:query=query.where(OpexEntry.counterparty.icontains(q,autoescape=True)|OpexEntry.note.icontains(q,autoescape=True))
    rows=list(db.scalars(query.order_by(OpexEntry.day.desc(),OpexEntry.id).offset(offset).limit(26)))
    used=allocated_payment_amounts(db,user['tenant_id'],[row.id for row in rows])
    return {'items':[{'id':row.id,'version':row.version,'paid_on':str(row.day),'amount':money(row.amount),'available':money(row.amount-used.get(row.id,Decimal(0))),
        'category':row.category,'counterparty':row.counterparty} for row in rows[:25]],'has_more':len(rows)>25}


def history(db,user,identity):
    row=owned(db,user,identity)
    records=list(db.scalars(select(Revision).where(Revision.tenant_id==row.tenant_id,Revision.request_id==row.id).order_by(Revision.revision.desc()).limit(100)))
    items=[{'id':r.id,'revision':r.revision,'action':r.action,'reason':r.reason,'created_at':utc(r.created_at),
        'snapshot':r.snapshot if digest(r.snapshot)==r.fingerprint else None} for r in records]
    decisions=db.execute(select(ApprovalDecision,Approval.object_version).join(Approval,and_(Approval.id==ApprovalDecision.approval_id,
        Approval.tenant_id==ApprovalDecision.tenant_id)).where(Approval.tenant_id==row.tenant_id,Approval.object_type=='expense_request',
            Approval.object_id==row.id).order_by(ApprovalDecision.created_at.desc()).limit(100))
    items.extend({'id':d.id,'revision':version,'action':'approved' if d.decision=='approve' else 'rejected','reason':d.comment,
        'created_at':utc(d.created_at),'snapshot':{'approval_id':d.approval_id,'role':d.role,'actor':d.actor,'decision':d.decision}}
        for d,version in decisions)
    return {'items':sorted(items,key=lambda value:(value['created_at'],value['id']),reverse=True)[:100]}


def recognized_accruals(db,tenant,since,until):
    rows=list(db.scalars(select(Accrual).where(Accrual.tenant_id==tenant,Accrual.period>=since.replace(day=1),
        Accrual.period<=min(until.replace(day=1),today().replace(day=1))).order_by(Accrual.period,Accrual.id)))
    if any(digest(row.snapshot)!=row.fingerprint for row in rows):raise HTTPException(409,'Целостность начислений расхода нарушена')
    return rows


def expense_source_basis(db,tenant,since,until):
    accruals=recognized_accruals(db,tenant,since,until)
    cash_ids=list(db.scalars(select(OpexEntry.id).where(OpexEntry.tenant_id==tenant,OpexEntry.deleted_at.is_(None),
        or_(and_(OpexEntry.period.is_not(None),OpexEntry.period>=since.replace(day=1),OpexEntry.period<=until.replace(day=1)),
            and_(OpexEntry.period.is_(None),OpexEntry.day>=since,OpexEntry.day<=until)))))
    payments=list(db.scalars(select(Payment).where(Payment.tenant_id==tenant,Payment.cash_entry_id.in_(cash_ids)).order_by(Payment.id))) if cash_ids else []
    voids=list(db.scalars(select(Void).where(Void.tenant_id==tenant,Void.allocation_id.in_([p.id for p in payments])).order_by(Void.id))) if payments else []
    value={'accruals':[(a.id,a.request_id,a.request_version,str(a.period),a.pnl_code,money(a.amount),a.fingerprint) for a in accruals],
        'payments':[(p.id,p.request_id,p.cash_entry_id,p.cash_version,money(p.amount),p.cash_source_hash) for p in payments],
        'voids':[(v.id,v.allocation_id,v.reason) for v in voids]}
    return {'fingerprint':digest(value),'accruals':[a.fingerprint for a in accruals],
        'payments':[digest(value) for value in value['payments']],'voids':[digest(value) for value in value['voids']]}


def expense_forecast(db,user,since,until):
    authorize(user)
    rows=list(db.scalars(select(Request).where(visible_expense_predicate(user),Request.status.in_(['submitted','confirmed'])).order_by(Request.id)))
    result=[];current=today().replace(day=1)
    for row in rows:
        status=state(db,row)
        if status not in {'approved','confirmed'}:continue
        root,net,paid=group_totals(db,row)
        allocations=[a for a in row.allocations if since.strftime('%Y-%m')<=a['month']<=until.strftime('%Y-%m') and (status!='confirmed' or date.fromisoformat(a['month']+'-01')>current)]
        schedule=[];payments=active_payments(db,row.tenant_id,root.id)
        unassigned=sum((p.amount for p in payments if not p.stage_id),Decimal(0));cap=max(Decimal(0),net-paid)
        for stage in sorted(root.payment_schedule,key=lambda stage:(stage['due_on'],stage['id'])):
            direct=sum((p.amount for p in payments if p.stage_id==stage['id']),Decimal(0))
            settled=min(unassigned,max(Decimal(0),Decimal(stage['amount'])-direct));unassigned-=settled
            remaining=min(cap,max(Decimal(0),Decimal(stage['amount'])-direct-settled));cap-=remaining
            if remaining>0 and str(since)<=stage['due_on']<=str(until):schedule.append({**stage,'remaining':money(remaining)})
        if allocations or schedule:result.append({'request_id':row.id,'title':row.title,'pnl_code':row.pnl_code,'status':status,'is_payroll':row.is_payroll,
            'allocations':allocations,'payment_schedule':schedule if not row.correction_of else [],'remaining':money(max(Decimal(0),net-paid))})
    return result
