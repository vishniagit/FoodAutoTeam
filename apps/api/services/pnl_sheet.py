"""Atomic spreadsheet edits reuse monthly decisions and immutable evidence."""
from contextlib import contextmanager
from copy import deepcopy
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select,or_,func,text
from sqlalchemy.orm import Session
from ..calculation_models import CalculationRecord
from ..models import now
from ..pnl_schemas import PnlSave, PnlBudgetSave, PnlForecastSave
from ..security import permissions
from . import pnl,pnl_management
from .audit import log
from .calculation_center import whole_workspace
from .cash_ledger import ledger_lock

KIND='pnl_sheet_save'


def months(since,until):
    start,_=pnl.month_dates(since);end,_=pnl.month_dates(until)
    if start>end:raise HTTPException(422,'Начало периода должно быть не позже окончания')
    count=(end.year-start.year)*12+end.month-start.month+1
    if count>12:raise HTTPException(422,'В рабочей таблице можно открыть до 12 месяцев')
    result=[]
    for index in range(count):
        absolute=start.year*12+start.month-1+index
        result.append(f'{absolute//12:04d}-{absolute%12+1:02d}')
    return result


@contextmanager
def transaction(db,*,write=False,tenant=None):
    """One PostgreSQL snapshot for every month; bound test connections keep options."""
    bind=db.get_bind()
    if bind.dialect.name=='postgresql':
        with bind.engine.connect().execution_options(**bind.get_execution_options()) as connection:
            locked=False;key='cash-ledger-import:'+str(tenant)
            try:
                if write:
                    if tenant is None:raise ValueError('Tenant required for financial write transaction')
                    # Acquire serialization before the repeatable-read snapshot.
                    # A blocking advisory SELECT inside RR would retain old cash.
                    connection=connection.execution_options(isolation_level='AUTOCOMMIT',postgresql_readonly=False)
                    connection.execute(text('SELECT pg_advisory_lock(hashtextextended(:key,0))'),{'key':key})
                    locked=True;connection.commit()
                connection=connection.execution_options(isolation_level='REPEATABLE READ',postgresql_readonly=not write)
                with Session(bind=connection) as session:
                    yield session
                    if write:session.commit()
            finally:
                if locked:
                    try:
                        if connection.in_transaction():connection.rollback()
                        connection=connection.execution_options(isolation_level='AUTOCOMMIT',postgresql_readonly=False)
                        connection.execute(text('SELECT pg_advisory_unlock(hashtextextended(:key,0))'),{'key':key})
                        connection.commit()
                    except Exception:
                        connection.invalidate();raise
    else:
        yield db
        if write:db.commit()


def report(db,user,since,until):
    whole_workspace(user)
    return {'since':since,'until':until,'months':[pnl.report(db,user,month) for month in months(since,until)]}


def author(db,user):
    from ..workspace_models import Employee
    from ..local_account_models import LocalAccount
    name=db.scalar(select(Employee.name).where(Employee.tenant_id==user['tenant_id'],Employee.subject==user['id']))
    if name:return name
    if user['id'].startswith('local:'):
        name=db.scalar(select(LocalAccount.login).where(LocalAccount.tenant_id==user['tenant_id'],LocalAccount.id==user['id'][6:]))
        if name:return name
    return user['id']


def parse_month(raw,mode,reason):
    if not isinstance(raw,dict):raise HTTPException(422,'Месяц должен содержать поля отчёта')
    values=deepcopy(raw);month=values.pop('month',None)
    if not isinstance(month,str):raise HTTPException(422,'Укажите месяц в формате ГГГГ-ММ')
    pnl.month_dates(month)
    model={'actual':PnlSave,'budget':PnlBudgetSave,'forecast':PnlForecastSave}[mode]
    if mode=='forecast':values['reason']=reason
    if mode=='actual':
        for line in values.get('lines',[]) if isinstance(values.get('lines',[]),list) else []:
            if isinstance(line,dict) and line.get('mode','auto')!='auto' and not line.get('source_note'):
                line['source_note']=reason
    try:return month,model.model_validate(values)
    except ValidationError as error:
        details=[{'month':month,'field':'.'.join(map(str,e['loc'])),'message':e['msg']} for e in error.errors()]
        raise HTTPException(422,{'message':'Проверьте ячейки рабочего листа','errors':details}) from None


def safe_result(value):
    value=deepcopy(value)
    # Item-level source detail is loaded separately with current payroll rights.
    for row in value['rows']:
        row['auto'].pop('details',None)
    return value


def save(db,user,body):
    whole_workspace(user)
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет права изменять P&L')
    ledger_lock(db,user['tenant_id'])
    key='pnl-sheet:'+str(body.request_key);request_hash=pnl.digest(body.model_dump(mode='json'))
    previous=db.scalar(select(CalculationRecord).where(CalculationRecord.tenant_id==user['tenant_id'],CalculationRecord.request_key==key))
    if previous:
        if previous.kind!=KIND or previous.request_hash!=request_hash or previous.created_by!=user['id']:
            raise HTTPException(409,'Ключ сохранения уже использован с другими условиями')
        result=deepcopy(previous.snapshot['result'])
        result['months']=[safe_result(pnl.report(db,user,month['month'])) for month in result['months']]
        result['replayed']=True
        return result
    parsed=[parse_month(raw,body.mode,body.reason) for raw in body.months]
    if len({month for month,_ in parsed})!=len(parsed):raise HTTPException(422,'Месяц повторяется в пакете')
    parsed.sort(key=lambda pair:pair[0])
    # Same lock order for all editors. The first save of a month is protected by
    # tenant locking and native uniqueness, including overlapping browser tabs.
    for month,_ in parsed:
        first,_=pnl.month_dates(month);book=pnl.owned(db,user['tenant_id'],first,lock=True)
        if book and book.status=='closed':raise HTTPException(409,f'{month}: месяц закрыт, откройте корректировку с причиной')
    result_months=[];audit_months=[];cell_changes=[];changed_cells=0
    for month,values in parsed:
        before=pnl.report(db,user,month)
        if body.mode=='actual':
            after=pnl.save(db,user,month,values)
            old={r['code']:r.get('custom')or {**r['manual'],'allocation':r.get('allocation')} for r in before['rows']}
            new={r['code']:r.get('custom')or {**r['manual'],'allocation':r.get('allocation')} for r in after['rows']}
            count=sum(old.get(code)!=new.get(code) for code in old.keys()|new.keys())
            count+=before['settings']!=after['settings']
            version=after['version']
        elif body.mode=='budget':
            after=pnl.save_budget(db,user,month,values)
            old=before['budget']['lines'];new=after['budget']['lines']
            count=sum(old.get(code)!=new.get(code) for code in old.keys()|new.keys());version=after['budget']['version']
        else:
            after=pnl_management.save_forecast(db,user,month,values)
            old=before['forecast']['lines'];new=after['forecast']['lines']
            count=sum(old.get(code)!=new.get(code) for code in old.keys()|new.keys());version=after['forecast']['version']
        before_rows={r['code']:r for r in before['rows']};after_rows={r['code']:r for r in after['rows']}
        for code in sorted(old.keys()|new.keys()):
            if old.get(code)==new.get(code):continue
            cell_changes.append({'month':month,'code':code,'label':after_rows.get(code,before_rows.get(code,{})).get('label',code),
                'before':old.get(code),'after':new.get(code),
                'before_amount':before_rows.get(code,{}).get('amount') if body.mode=='actual' else old.get(code),
                'after_amount':after_rows.get(code,{}).get('amount') if body.mode=='actual' else new.get(code)})
        if body.mode=='actual' and before['settings']!=after['settings']:
            cell_changes.append({'month':month,'code':'@settings','label':'Параметры учёта','before':before['settings'],
                'after':after['settings'],'before_amount':None,'after_amount':None})
        result_months.append(safe_result(after));changed_cells+=count
        audit_months.append({'month':month,'mode':body.mode,'version':version,'changed_cells':count})
    stamp=now().isoformat();actor=author(db,user)
    result={'request_key':str(body.request_key),'mode':body.mode,'months':result_months,'changed_cells':changed_cells,'replayed':False,
            'actor':actor,'created_at':stamp}
    db.add(CalculationRecord(tenant_id=user['tenant_id'],kind=KIND,request_key=key,request_hash=request_hash,
        fingerprint=pnl.digest(result),snapshot={'reason':body.reason,'mode':body.mode,'months':audit_months,'actor':actor,'changes':cell_changes,'result':result},created_by=user['id']))
    log(db,user,'pnl.sheet_saved',{'request_key':str(body.request_key),'mode':body.mode,'months':audit_months,'changed_cells':changed_cells})
    db.flush()
    return result


def history(db,user,since,until,offset=0):
    whole_workspace(user);wanted=set(months(since,until));items=[]
    query=select(CalculationRecord).where(CalculationRecord.tenant_id==user['tenant_id'],CalculationRecord.kind==KIND,
        or_(*(CalculationRecord.snapshot['months'][i]['month'].as_string().in_(wanted) for i in range(12))))
    count=db.scalar(select(func.count()).select_from(query.subquery()))
    records=db.scalars(query.order_by(CalculationRecord.created_at.desc(),CalculationRecord.id.desc()).offset(offset).limit(100))
    for record in records:
        data=record.snapshot;matched=[m for m in data['months'] if m['month'] in wanted]
        if matched:items.append({'id':record.id,'request_key':record.request_key.removeprefix('pnl-sheet:'),'actor':data['actor'],
            'created_at':record.created_at,'reason':data['reason'],'mode':data['mode'],'months':matched,
            'changed_cells':sum(m['changed_cells'] for m in matched),'changes':[c for c in data.get('changes',[]) if c['month'] in wanted]})
    return {'items':items,'count':count,'offset':offset,'has_more':offset+len(items)<count}
