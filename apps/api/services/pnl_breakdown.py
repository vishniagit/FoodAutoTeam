"""Read-only P&L source structure; manual decisions never become bank movements."""
from decimal import Decimal
from urllib.parse import urlencode
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..expense_models import ExpenseRequest
from ..security import permissions
from . import pnl, cash_ledger
from .business_accrual import projection, category_pnl, BANK_ADS
from .calculation_center import whole_workspace
from .expense_requests import visible_expense_predicate

ZERO=Decimal(0)
BUSINESS={'company_opex','advertising','fulfillment','delivery','interest','other_income','writeoffs','depreciation'}
DEFAULT_LIMIT=50
TOTAL_ITEMS=200


def money(value):
    return format(value.quantize(Decimal('.01')),'.2f') if value is not None else None


def breakdown(db,user,month,code,*,category=None,offset=0,limit=DEFAULT_LIMIT):
    """Source totals and their leaves share one PostgreSQL snapshot."""
    if 'finance.read' not in permissions(user):raise HTTPException(403,'Нет доступа к финансовому отчёту')
    whole_workspace(user)
    bind=db.get_bind()
    if bind.dialect.name=='postgresql':
        options={**bind.get_execution_options(),'isolation_level':'REPEATABLE READ','postgresql_readonly':True}
        with bind.engine.connect().execution_options(**options) as connection:
            with Session(bind=connection) as reader:
                return _breakdown(reader,user,month,code,category,offset,limit)
    return _breakdown(db,user,month,code,category,offset,limit)


def _source_categories(row):
    """Already permission-filtered source aggregates for marketplace/product rows."""
    result=[]
    for index,part in enumerate(row['auto'].get('details') or []):
        value=Decimal(part['amount']) if part.get('amount') is not None else None
        item={'id':'source:'+row['code']+':'+str(index),'type':'aggregate','label':part['label'],'amount':money(value),
            'href':part.get('href') or row['auto'].get('href'),'source_note':part.get('note')}
        result.append({'code':'source:'+str(index),'label':part['label'],'amount':value,'items':[item] if value is not None else [],
            'href':part.get('href') or row['auto'].get('href'),'note':part.get('note')})
    return result


def _business_categories(db,user,data,row):
    start,end=pnl.month_dates(data['month']);code=row['code']
    business=projection(db,user['tenant_id'],start,end)
    payroll=cash_ledger.can_payroll(db,user)
    parent_ids={getattr(entry,'parent_id',entry.id) for entry in business['valid_ledger']}
    visible=parent_ids if payroll else set(db.scalars(cash_ledger.visible_query(db,user).with_only_columns(cash_ledger.Entry.id)
        .where(cash_ledger.Entry.id.in_(parent_ids))))
    request_ids={row.request_id for row in business['recognized']}
    readable_requests=request_ids if payroll else set(db.scalars(select(ExpenseRequest.id).where(visible_expense_predicate(user),ExpenseRequest.id.in_(request_ids))))
    categories={};hidden=ZERO
    def add(key,label,amount,item):
        group=categories.setdefault(key,{'code':key,'label':label,'amount':ZERO,'items':[]})
        group['amount']+=amount;group['items'].append(item)
    for entry in business['valid_ledger']:
        if category_pnl(entry,business['catalog'])!=code:continue
        if code=='advertising' and business['summary']['ads_source'] not in BANK_ADS:continue
        if code in {'fulfillment','delivery'} and data['settings']['delivery_treatment']=='included_in_cogs':continue
        allocated=business['mapped'].get(entry.id,ZERO)
        remaining=entry.amount-allocated
        if not remaining:continue
        parent=getattr(entry,'parent_id',entry.id)
        if not payroll and parent not in visible:
            hidden+=remaining;continue
        name=getattr(business['catalog'].get(entry.category_code),'name',None) or entry.category or 'Прочие расходы'
        href='/finance/expenses?'+urlencode({'tab':'journal','from':str(entry.day),'to':str(entry.day),'operation':parent})
        note=entry.note
        if allocated:
            note=(note+' · ' if note else '')+f'Платёж {money(entry.amount)} ₽; связано с заявками {money(allocated)} ₽. В эту строку P&L входит остаток {money(remaining)} ₽.'
        add('ledger:'+entry.category_code,name,remaining,{'id':'cash:'+entry.id,'type':'cash',
            'label':entry.counterparty or name,'amount':money(remaining),'paid_on':str(entry.day),
            'period':str(entry.period or entry.day.replace(day=1))[:7],'href':href,'source_note':note})
    for accrual in business['recognized']:
        if accrual.pnl_code!=code:continue
        # Recognition is included by PnlSources regardless of bank advertising
        # selection. Linked advances have already been subtracted above.
        if not payroll and (accrual.snapshot.get('is_payroll') or accrual.request_id not in readable_requests):
            hidden+=accrual.amount;continue
        add('requests','Признанные услуги по заявкам',accrual.amount,{'id':'request:'+accrual.id,'type':'expense_request',
            'label':accrual.snapshot.get('title') or 'Признанный расход','amount':money(accrual.amount),
            'period':str(accrual.period)[:7],'href':'/finance/requests?'+urlencode({'request':accrual.request_id}),
            'source_note':accrual.reference})
    if hidden:
        categories['protected']={'code':'protected','label':'Расходы с ограниченным доступом','amount':hidden,
            'items':[],'protected':True}
    # Advertising can combine marketplace reports and the company's own ads.
    # Provider amounts are already included in the source aggregate and never
    # treated as another cash payment.
    if code=='advertising' and business['summary']['ads_source']!='bank':
        # describe() emits one leading detail per marketplace account; a bank
        # advertising detail follows them under policy 'both'. Keep the real
        # provider values instead of inventing a balancing remainder.
        count=len(data.get('channels',{}).get('accounts',[]))
        for group in _source_categories(row)[:count]:categories[group['code']]=group
    return list(categories.values())


def _present_categories(categories,selected,offset,limit):
    result=[];budget=TOTAL_ITEMS
    for group in categories:
        items=group['items'];protected=group.get('protected',False)
        if selected is not None and group['code']!=selected:continue
        start=offset if selected is not None else 0
        page=[] if protected else items[start:start+min(limit,budget)]
        budget-=len(page)
        result.append({**group,'amount':money(group['amount']),'items':page,'protected':protected,
            'count':None if protected else len(items),'displayed_amount':None if protected else money(sum((Decimal(item['amount']) for item in page),ZERO)),
            'has_more':not protected and start+len(page)<len(items),'offset':start})
    if selected is not None and not result:raise HTTPException(404,'Статья расшифровки не найдена; обновите P&L')
    return result


def _breakdown(db,user,month,code,category,offset,limit,*,data=None):
    data=data if data is not None else pnl.report(db,user,month)
    row=next((item for item in data['rows'] if item['code']==code),None)
    if row is None:raise HTTPException(404,'Статья P&L не найдена в этом месяце')
    custom=[{'code':item['code'],'label':item['label'],'amount':item['amount'],'effect':item['custom']['effect'],
             'included_in_parent':not item.get('contributing',True)} for item in data['rows'] if item.get('parent_code')==code]
    frozen=data['status']=='closed'
    result={'month':data['month'],'code':code,'label':row['label'],'amount':row['amount'],'automatic_amount':row['auto']['amount'],
        'manual_amount':row['manual']['amount'],'manual_mode':row['manual']['mode'],'complete':row['complete'],
        'source_hash':data['source_hash'],'version':data['version'],'frozen':frozen,'custom_children':custom,
        'pagination':{'category':category,'offset':offset,'limit':limit}}
    if frozen:
        return {**result,'detail_available':False,'notice':'Сумма зафиксирована при закрытии. Построчные источники в этом срезе не сохранены; текущие платежи не подставляются под закрытый итог.',
            'categories':[],'reconciliation':{'basis':'automatic','known_amount':None,'remainder':None,'complete':False}}
    groups=_business_categories(db,user,data,row) if code in BUSINESS else _source_categories(row)
    known_values=[group['amount'] for group in groups if group['amount'] is not None]
    known=sum(known_values,ZERO)
    automatic=Decimal(row['auto']['amount']) if row['auto']['amount'] is not None else None
    remainder=automatic-known if automatic is not None else None
    return {**result,'detail_available':bool(groups),'notice':'Расшифровка автоматического основания. Ручная сумма и дополнительные статьи показаны отдельно и не создают повторных платежей.',
        'categories':_present_categories(groups,category,offset,limit),
        'reconciliation':{'basis':'automatic','known_amount':money(known) if known_values or automatic is not None else None,'remainder':money(remainder),
            'complete':automatic is not None and remainder==0 and all(group['amount'] is not None for group in groups)}}
