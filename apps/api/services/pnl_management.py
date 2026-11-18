"""Independent planning revisions, source review and bounded spreadsheet staging."""
from ..security import effective_roles
import base64
import binascii
from decimal import Decimal,InvalidOperation
from fastapi import HTTPException
from sqlalchemy import select
from ..pnl_models import PnlMonth,PnlPlanRevision,PnlChange
from ..security import permissions
from . import calculation_import
from .audit import log


def can_transition(user):return bool(effective_roles(user)&{'head','admin'} and 'finance.write' in permissions(user))


def require_head(user):
    if not can_transition(user):raise HTTPException(403,'Утверждение плана и закрытие месяца доступны руководителю')


def allowed_codes(data):return {r['code'] for r in data['rows']}


def future_expenses(db,user,month):
    """Company aggregates include payroll without exposing any request details."""
    from ..expense_models import ExpenseRequest
    from .expense_requests import authorize,state
    from .marketplace_reports import today
    authorize(user)
    totals={};basis=[]
    for row in db.scalars(select(ExpenseRequest).where(ExpenseRequest.tenant_id==user['tenant_id'],ExpenseRequest.status.in_(['submitted','confirmed']))):
        status=state(db,row)
        if status not in ('approved','confirmed') or status=='confirmed' and month<=today().strftime('%Y-%m'):continue
        for allocation in row.allocations:
            if allocation['month']!=month:continue
            totals[row.pnl_code]=totals.get(row.pnl_code,Decimal(0))+Decimal(allocation['amount'])
            basis.append((row.id,row.terms_version,status,allocation['amount']))
    return totals,basis


def planning(db,tenant,book):
    rows=list(db.scalars(select(PnlPlanRevision).where(PnlPlanRevision.tenant_id==tenant,
        PnlPlanRevision.month_id==book.id).order_by(PnlPlanRevision.created_at.desc(),PnlPlanRevision.version.desc()))) if book else []
    approved=next((r for r in rows if r.kind=='approved'),None)
    forecast=next((r for r in rows if r.kind=='forecast'),None)
    return ({'version':approved.version,'lines':approved.lines,'approved_at':str(approved.created_at),'reason':approved.reason} if approved else None,
        {'version':book.forecast_version if book else 0,'lines':forecast.lines if forecast else {},'source_proof':forecast.source_proof if forecast else None,
         'history_count':sum(r.kind=='forecast' for r in rows),
         'history':[{'version':r.version,'lines':r.lines,'reason':r.reason,'created_at':str(r.created_at)} for r in rows if r.kind=='forecast']})


def approve_budget(db,user,month,body):
    from . import pnl
    require_head(user);first,_=pnl.month_dates(month);book=pnl.owned(db,user['tenant_id'],first,lock=True)
    if not book or book.budget_version!=body.budget_version:raise HTTPException(409,'План изменился. Обновите данные')
    data=pnl.report(db,user,month)
    if not data['budget']['lines']:raise HTTPException(422,'Сначала заполните план')
    existing=db.scalar(select(PnlPlanRevision).where(PnlPlanRevision.tenant_id==user['tenant_id'],PnlPlanRevision.month_id==book.id,
        PnlPlanRevision.kind=='approved',PnlPlanRevision.version==body.budget_version))
    if existing:return data
    db.add(PnlPlanRevision(tenant_id=user['tenant_id'],month_id=book.id,kind='approved',version=body.budget_version,
        lines=data['budget']['lines'],reason=body.reason,created_by=user['id']))
    db.flush();log(db,user,'pnl.plan_approved',{'month':month,'version':body.budget_version})
    return pnl.report(db,user,month)


def save_forecast(db,user,month,body):
    from . import pnl
    first,_=pnl.month_dates(month);book=pnl.owned(db,user['tenant_id'],first,lock=True)
    if body.version!=(book.forecast_version if book else 0):raise HTTPException(409,'Прогноз изменился. Сохраните черновик и обновите данные')
    current=pnl.report(db,user,month)
    if body.source_proof!=current['forecast']['current_source_proof']:raise HTTPException(409,'Источники прогноза изменились. Сверьте факт и согласованные заявки')
    if any(r.code not in allowed_codes(current) for r in body.lines):raise HTTPException(422,'Неизвестная статья прогноза')
    if not book:book=PnlMonth(tenant_id=user['tenant_id'],month=first);db.add(book);db.flush()
    book.forecast_version+=1
    db.add(PnlPlanRevision(tenant_id=user['tenant_id'],month_id=book.id,kind='forecast',version=book.forecast_version,
        lines={r.code:pnl.money(r.amount) for r in body.lines},reason=body.reason,source_proof=current['forecast']['current_source_proof'],created_by=user['id']))
    db.flush();log(db,user,'pnl.forecast_saved',{'month':month,'version':book.forecast_version})
    return pnl.report(db,user,month)


def changes(db,user,month):
    from . import pnl
    first,_=pnl.month_dates(month);book=pnl.owned(db,user['tenant_id'],first)
    rows=list(db.scalars(select(PnlChange).where(PnlChange.tenant_id==user['tenant_id'],PnlChange.month_id==book.id)
        .order_by(PnlChange.version.desc()).limit(100))) if book else []
    return {'items':[{'id':r.id,'version':r.version,'created_at':str(r.created_at),'actor':r.created_by,'changes':r.changes} for r in rows]}


def import_preview(db,user,month,body):
    from . import pnl
    data=pnl.report(db,user,month)
    from . import pnl_sales_import
    if body.source_import_id:
        book,name=pnl_sales_import.saved_book(db,user,body.source_import_id)
    else:
        try:content=base64.b64decode(body.content_base64,validate=True)
        except (ValueError,binascii.Error):raise HTTPException(422,'Некорректное содержимое файла') from None
        try:book=calculation_import.read_file(content,body.file_name)
        except (ValueError,UnicodeError) as exc:raise HTTPException(422,str(exc)) from None
        name=body.file_name
    if body.target=='budget':
        sales=pnl_sales_import.preview(book,month,name)
        if sales is not None:return sales
    names={}
    for row in data['rows']:
        for value in (row['code'],row['label']):names.setdefault(value.strip().casefold(),[]).append(row)
    result=[];errors=[];seen=set()
    for sheet in book['sheets']:
        for raw in sheet['rows']:
            values=[str(c.get('v') or '').strip() for c in raw['cells']]
            if not values:continue
            label=values[0];matches=names.get(label.casefold(),[])
            if label.casefold() in {'статья','article','code','код'}:continue
            code=matches[0]['code'] if len(matches)==1 else '';error=None;amount=None
            if not code:error='Не найдена однозначная статья P&L'
            if any('formula' in c or 'f' in c for c in raw['cells']):error='Формулы не исполняются: укажите подтверждённое числовое значение'
            try:
                value=Decimal(values[1].replace('\u00a0','').replace(' ','').replace(',','.'))
                if not value.is_finite() or value.as_tuple().exponent<-2 or abs(value)>=Decimal('1e16'):raise ValueError()
                amount=pnl.money(value)
            except (IndexError,InvalidOperation,ValueError):error='Укажите сумму с точностью до копеек'
            if code in seen:error='Статья повторяется в файле'
            if code:seen.add(code)
            note=values[2] if len(values)>2 else 'Импорт '+body.file_name+' · '+sheet['name']+':'+str(raw['r'])
            result.append({'code':code,'label':label,'amount':amount,'source_note':note[:1000],'error':error})
            if len(result)>1000:raise HTTPException(422,'В одном импорте допускается не более 1000 строк')
    if not result:errors.append('В файле нет строк для импорта')
    return {'file_name':body.file_name,'rows':result,'errors':errors}
