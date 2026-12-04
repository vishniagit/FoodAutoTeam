"""Monthly forms combine existing sources with explicit, versioned manual decisions."""
from calendar import monthrange
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import re
from fastapi import HTTPException
from sqlalchemy import select,func
from ..models import now
from ..pnl_models import PnlMonth as Month,PnlManualLine as Line,PnlRevision as Revision,PnlBudgetLine as Budget,PnlChange
from ..pnl_schemas import PnlSettings
from ..security import permissions
from .audit import log
from .operations import claim
from .marketplace_reports import today
from .pnl_sources import automatic,money
from . import pnl_articles
from . import pnl_management
from . import pnl_readiness

DEFINITIONS=[
 ('sales','Выручка от продаж','revenue',1),('returns','Возвраты','revenue',-1),('other_income','Прочие доходы по начислению','revenue',1),
 ('cogs','Себестоимость проданного товара','goods',-1),('marketplace_costs','Расходы маркетплейсов без рекламы','marketplace',-1),
 ('compensation','Компенсации площадок','marketplace',1),('advertising','Реклама: выбранный источник и дополнения','promotion',-1),
 ('company_opex','Команда, офис и сервисы — общая сумма','company',-1),('fulfillment','Фулфилмент вне себестоимости','company',-1),
 ('delivery','Доставка до МП вне себестоимости','company',-1),('writeoffs','Списания, брак и утилизация','company',-1),
 ('depreciation','Амортизация за месяц','depreciation',-1),('interest','Проценты и финансовые расходы','financing',-1),
 ('taxes','Начисленные налоги месяца','tax',-1),('vat_adjustment','Корректировка НДС по расчёту бухгалтера','tax',-1),
]
LABELS={code:label for code,label,_,_ in DEFINITIONS}
STAGES=[('net_revenue','Чистая выручка',{'revenue'}),('gross_profit','Валовая прибыль',{'revenue','goods'}),
 ('contribution','Маржинальная прибыль',{'revenue','goods','marketplace','promotion'}),
 ('ebitda','Операционный результат до амортизации (EBITDA)',{'revenue','goods','marketplace','promotion','company'}),
 ('operating_profit','Операционная прибыль (EBIT)',{'revenue','goods','marketplace','promotion','company','depreciation'}),
 ('before_tax','Прибыль до налогов',{'revenue','goods','marketplace','promotion','company','depreciation','financing'}),
 ('net_profit','Чистая прибыль',{'revenue','goods','marketplace','promotion','company','depreciation','financing','tax'})]


def digest(value):return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,separators=(',',':')).encode()).hexdigest()
def serial(value):return json.loads(json.dumps(value,ensure_ascii=False,default=str))


def month_dates(value):
    if not re.fullmatch(r'20\d{2}-\d{2}|2100-\d{2}',value):raise HTTPException(422,'Месяц должен быть в формате ГГГГ-ММ (2000–2100)')
    try:first=date.fromisoformat(value+'-01');last=first.replace(day=monthrange(first.year,first.month)[1])
    except ValueError:raise HTTPException(422,'Некорректный месяц') from None
    return first,last


def owned(db,tenant,month,lock=False):
    query=select(Month).where(Month.tenant_id==tenant,Month.month==month)
    return db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)


def report(db,user,month,*,live=False):
    start,end=month_dates(month);book=owned(db,user['tenant_id'],start)
    if book and book.status=='closed' and not live:
        frozen=db.scalar(select(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id,Revision.version==book.version,Revision.action=='close'))
        if frozen is None or digest(book.closed_snapshot)!=frozen.fingerprint or digest(frozen.snapshot)!=frozen.fingerprint:
            raise HTTPException(409,'Целостность закрытого среза не подтверждена; данные скрыты')
        result=serial(book.closed_snapshot)
        result.setdefault('layout',pnl_articles.layout(result['rows'],STAGES))
        from .cash_ledger import can_payroll
        overlay(db,user,book,result)
        result.update(version=book.version,status='closed',can_write='finance.write' in permissions(user),can_transition=pnl_management.can_transition(user),payroll_access=can_payroll(db,user),
                      history_count=db.scalar(select(func.count()).select_from(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id)))
        result.setdefault('readiness',pnl_readiness.build(db,user,result))
        result['readiness']['conclusion']='Месяц закрыт; суммы зафиксированы. Статус внешней сверки указан отдельно.'
        result['readiness']['closure'].update(state='closed',label='Закрыт',can_close=False)
        return result
    settings=PnlSettings(**(book.settings if book else {}))
    auto=automatic(db,user,start,end,settings,as_of=today())
    source_hash=digest({'month':month,'settings':settings.model_dump(),'sources':{key: value for key, value in auto.items() if key != 'reconciliation_amounts'},'as_of':str(today())})
    manual={row.code:row for row in db.scalars(select(Line).where(Line.tenant_id==user['tenant_id'],Line.month_id==book.id))} if book else {}
    rows=[];blockers=[]
    for code,label,group,sign in DEFINITIONS:
        source=auto['rows'][code];line=manual.get(code)
        mode=line.mode if line else 'auto';input_amount=line.amount if line else None
        value=Decimal(source['amount']) if source['amount'] is not None else None;complete=source['complete']
        if mode=='replace':value=input_amount;complete=bool(line.verified and value is not None)
        elif mode=='add':
            value=value+input_amount if value is not None and input_amount is not None else None
            complete=bool(complete and line.verified and value is not None)
        stale=bool(line and mode!='auto' and line.verified and line.source_proof!=source.get('basis_hash'))
        if stale:complete=False
        issues=list(source.get('issues',[])) if mode!='replace' else []
        if stale:issues.append({'code':'manual_source_changed','title':'Источник изменился после ручного подтверждения. Сверьте суммы и повторно подтвердите отсутствие дублей','href':'/finance/pnl/manual'})
        if mode!='auto' and not line.verified:issues.append({'code':'manual_verification','title':'Ручная сумма внесена, но не подтверждена по указанному основанию','href':'/finance/pnl/manual'})
        if not complete:
            resolved = issues[0] if issues else {}
            title = resolved.get('title', 'подтвердите данные или заполните итог вручную')
            issue_type, _, account_id = resolved.get('code', '').partition(':')
            coverage = next((item for item in auto.get('source_coverage', []) if item['key'] == account_id), None)
            if coverage and issue_type in ('finance', 'period'):
                from .money_v2 import complete_days, PROVIDERS
                provider = PROVIDERS[coverage['provider']]
                account_label = coverage['label'].removeprefix(provider + ' · ').removeprefix(provider + ' · ')
                kind = 'finance' if issue_type == 'finance' else coverage['sales_kind']
                days = complete_days(db, user['tenant_id'], account_id, kind, start, end)
                first, last = None, None
                ranges = []
                for day, loaded in days.items():
                    if not loaded:
                        first = first or day
                        last = day
                    elif first:
                        ranges.append((first, last))
                        first = last = None
                if first:
                    ranges.append((first, last))
                if ranges:
                    dates = ', '.join(f'{a:%d.%m.%Y}–{b:%d.%m.%Y}' if a != b else f'{a:%d.%m.%Y}' for a, b in ranges)
                    title = f'{provider}, кабинет «{account_label}»: нет отчёта за {dates}. Сумма начислений может быть неполной.'
            blockers.append({'key': code, 'title': label + ': ' + title,
                'href': '/finance/pnl/manual?month=' + month + '#pnl-field-' + code,
                'source_provider': coverage['provider'] if coverage else None})
        status='confirmed_zero' if complete and value==0 else 'complete' if complete else 'partial' if value is not None else 'missing'
        rows.append({'code':code,'label':label,'group':group,'sign':sign,'auto':source,'amount':money(value),'complete':complete,'status':status,'issues':issues,'allocation':line.allocation if line else None,
                     'manual_stale':stale,'manual':{'mode':mode,'amount':money(input_amount),'source_note':line.source_note if line else '',
                     'verified':bool(line.verified and not stale) if line else False,'source_proof':line.source_proof if line else None}})
    for row in rows:
        # Stable parent basis includes the base decision, without actor-specific details.
        source=row['auto']
        row['contributing']=True
        row['source_proof']=digest({'month':month,'code':row['code'],'basis':source.get('basis_hash'),
                                    'amount':source['amount'],'complete':source['complete'],'manual':row['manual']})
    rows=pnl_articles.expand(db,user,book,rows,blockers,month)
    totals=[]
    for key,label,groups in STAGES:
        selected=[r for r in rows if r['group'] in groups and r.get('contributing',True)]
        known=sum((Decimal(r['amount'])*r['sign'] for r in selected if r['amount'] is not None),Decimal(0))
        complete=all(r['complete'] for r in selected)
        totals.append({'key':key,'label':label,'amount':money(known) if complete else None,'draft_amount':money(known),'complete':complete,
                       'formula':' '.join(('+' if r['sign']>0 else '−')+' '+r['label'] for r in selected).lstrip('+ '),
                       'row_codes':[r['code'] for r in selected],'known_count':sum(r['amount'] is not None for r in selected)})
    if end>=today():blockers.append({'key':'calendar','title':'Месяц ещё не завершён; отчёт предварительный'})
    if not settings.tax_regime or settings.vat_status=='unknown':blockers.append({'key':'tax_settings','title':'Подтвердите налоговый режим и статус НДС'})
    if settings.tax_effective_from and settings.tax_effective_from>end:blockers.append({'key':'tax_date','title':'Налоговые настройки начинают действовать после выбранного месяца'})
    if settings.delivery_treatment=='unconfirmed':blockers.append({'key':'delivery_policy','title':'Выберите учёт доставки до МП и фулфилмента: себестоимость или расходы месяца'})
    if settings.self_buyouts=='unconfirmed':blockers.append({'key':'self_buyouts','title':'Подтвердите учёт самовыкупов: как в источниках или ручная корректировка'})
    if not auto['revenue_reconciled']:
        amounts = auto['reconciliation_amounts']
        display = {key: f"{Decimal(value):,.2f}".replace(',', ' ').replace('.', ',') + ' ₽' for key, value in amounts.items()}
        blockers.append({'key': 'reconciliation', 'title':
            f"Чистая выручка по отчётам {display['reports']}, по контрольному расчёту {display['control']}. "
            f"Разница {display['difference']} за {start:%d.%m.%Y}–{end:%d.%m.%Y}."})
    normalization = auto['normalization']
    if normalization['stale_rows'] or normalization['errors']:
        blockers.append({'key': 'normalization', 'title':
            f"Сохранённые продажи Яндекс Маркета за {start:%d.%m.%Y}–{end:%d.%m.%Y} требуют пересчёта. "
            f"Строк с изменившейся суммой или количеством: {normalization['stale_rows']}. "
            f"Строк, которые не удалось прочитать: {len(normalization['errors'])}. "
            "Чистая выручка и прибыль могут измениться."})
    result={'id':book.id if book else None,'month':month,'since':str(start),'until':str(end),'as_of':str(today()),'version':book.version if book else 0,'status':book.status if book else 'draft',
            'excluded':auto['excluded'],'hidden_unresolved_count':auto['hidden_unresolved_count'],
            'settings':settings.model_dump(mode='json'),'source_hash':source_hash,'layout':pnl_articles.layout(rows,STAGES),'rows':rows,'totals':totals,'quality':auto['quality'],
            'bank_tax_payments':auto['bank_tax_payments'],'payroll_access':auto['payroll_access'],'cost_method':'Существующие версии себестоимости на дату операции',
            'blockers':blockers,'can_close':not blockers,'can_write':'finance.write' in permissions(user),'can_transition':pnl_management.can_transition(user),
            'history_count':db.scalar(select(func.count()).select_from(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id)) if book else 0,
            'channels':channels(rows,auto['channels'])}
    overlay(db,user,book,result)
    result['readiness']=pnl_readiness.build(db,user,result,auto)
    return result


def channels(rows,base):
    """Marketplace split of P&L rows: source values, manual splits and the unallocated rest."""
    accounts=base['accounts'];result=[];by_account={a['id']:Decimal(0) for a in accounts}
    for row in rows:
        if row.get('parent_code'):continue
        auto=base['values'].get(row['code']);manual=row['manual'];split=row.get('allocation')
        if auto is None and not split:continue
        if manual['mode']=='replace':values=dict(split or {})
        else:
            values=dict(auto or {})
            if manual['mode']=='add':
                for key,value in (split or {}).items():values[key]=money(Decimal(values.get(key) or 0)+Decimal(value))
        known=sum((Decimal(v) for v in values.values() if v is not None),Decimal(0))
        rest=Decimal(row['amount'])-known if row['amount'] is not None else None
        for key,value in values.items():
            if key in by_account and value is not None:by_account[key]+=Decimal(value)*row['sign']
        result.append({'code':row['code'],'label':row['label'],'sign':row['sign'],'values':{a['id']:values.get(a['id']) for a in accounts},
                       'unallocated':money(rest),'amount':row['amount'],'complete':row['complete']})
    codes={r['code'] for r in result}
    return {'accounts':accounts,'rows':result,'result':{key:money(value) for key,value in by_account.items()},
            'missing':[label for code,label,_,_ in DEFINITIONS if code in ('cogs','company_opex') and code not in codes],
            'note':'Результат по площадке — сумма распределённых строк. Нераспределённые суммы и строки без разбивки в него не входят.'}


def planned_amount(rows, row_codes, values):
    selected=[r for r in rows if r.get('contributing',True) and r['code'] in row_codes and r['code'] in values]
    return money(sum((Decimal(values[r['code']])*r['sign'] for r in selected),Decimal(0))) if selected else None


def planning_only(db,user,month):
    """Read existing plan revisions without recalculating marketplace facts."""
    start,_=month_dates(month);book=owned(db,user['tenant_id'],start)
    approved,forecast=pnl_management.planning(db,user['tenant_id'],book)
    if book and book.status=='closed':
        frozen=db.scalar(select(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id,Revision.version==book.version,Revision.action=='close'))
        if frozen is None or digest(book.closed_snapshot)!=frozen.fingerprint or digest(frozen.snapshot)!=frozen.fingerprint:
            raise HTTPException(409,'Целостность закрытого среза не подтверждена; данные скрыты')
        approved=book.closed_snapshot.get('budget',{}).get('approved') or approved
    baseline=approved['lines'] if approved else {r.code:r.amount for r in db.scalars(select(Budget).where(Budget.tenant_id==user['tenant_id'],Budget.month_id==book.id))} if book else {}
    rows=[{'code':code,'group':group,'sign':sign} for code,_,group,sign in DEFINITIONS]
    for line in pnl_articles.bindings(db,user['tenant_id'],book):
        if line.active and line.effect=='additional':
            rows.append({'code':'custom:'+line.article_id,'group':line.definition['group'],'sign':line.definition['sign']})
    result=[]
    for key,_,groups in STAGES:
        codes=[r['code'] for r in rows if r['group'] in groups]
        result.append({'key':key,'plan':planned_amount(rows,codes,baseline),
            'forecast':planned_amount(rows,codes,forecast['lines']) if set(codes)<=forecast['lines'].keys() else None})
    return result


def overlay(db,user,book,result):
    """Plan and documents are read live: they never change the frozen fact figures."""
    tenant=user['tenant_id']
    plan={r.code:r.amount for r in db.scalars(select(Budget).where(Budget.tenant_id==tenant,Budget.month_id==book.id))} if book else {}
    approved,forecast=pnl_management.planning(db,tenant,book)
    frozen=result.get('budget',{}).get('approved') if book and book.status=='closed' else None
    approved=frozen or approved
    result['budget']={'version':book.budget_version if book else 0,'lines':{code:money(value) for code,value in plan.items()},**({'approved':approved} if approved else {})}
    result['forecast']=forecast
    # Forecast is full-month: recognized fact plus unrecognized approved accruals.
    # Cash payment schedules are deliberately not part of profit forecasting.
    commitments,commitment_basis=pnl_management.future_expenses(db,user,result['month'])
    automatic={row['code']:money(Decimal(row['amount'] or 0)+commitments.get(row['code'],Decimal(0)))
        for row in result['rows'] if row.get('contributing',True) and (row['amount'] is not None or row['code'] in commitments)}
    proof=digest({'facts':[(r['code'],r['amount'],r['complete'],r.get('source_proof')) for r in result['rows']],
        'commitments':commitment_basis})
    forecast.update(automatic_lines=automatic,commitments={k:money(v) for k,v in commitments.items()},current_source_proof=proof,
        stale=bool(forecast['version'] and forecast['source_proof']!=proof))
    effective={**automatic,**forecast['lines']}
    forecast['effective_lines']=effective
    baseline=approved['lines'] if approved else plan
    for row in result['rows']:
        row['plan']=money(baseline[row['code']]) if row['code'] in baseline else None
        row['forecast']=effective.get(row['code'])
    for total in result['totals']:
        for key,values in [('plan',baseline),('forecast',effective)]:
            total[key]=planned_amount(result['rows'],total.get('row_codes') or [],values)
    from ..attachment_models import Attachment
    from sqlalchemy.orm import defer
    files=db.scalars(select(Attachment).options(defer(Attachment.data)).where(Attachment.tenant_id==tenant,Attachment.object_type=='pnl_month',
        Attachment.object_id==book.id).order_by(Attachment.created_at)).all() if book else []
    result['attachments']=[{'id':a.id,'file_name':a.file_name,'size':a.size,'code':a.note.removeprefix('line:'),'created_at':str(a.created_at)} for a in files]


def months_between(since,until):
    first,_=month_dates(since);last,_=month_dates(until)
    if last<first:raise HTTPException(422,'Конец периода раньше начала')
    result=[];cursor=first
    while cursor<=last:
        result.append(cursor.strftime('%Y-%m'));cursor=date(cursor.year+cursor.month//12,cursor.month%12+1,1)
        if len(result)>12:raise HTTPException(422,'Выберите не больше 12 месяцев')
    return result


def period(db,user,since,until):
    """Several months side by side; closed months come from their frozen snapshots."""
    items=[];labels={}
    for month in months_between(since,until):
        data=report(db,user,month)
        for row in data['rows']:
            if not row.get('parent_code') or row.get('contributing'):labels.setdefault(row['code'],{'code':row['code'],'label':row['label'],'sign':row['sign'],'group':row['group']})
        items.append({'month':month,'status':data['status'],'can_close':data['can_close'],'readiness':data['readiness'],
                      'rows':{r['code']:{'amount':r['amount'],'complete':r['complete'],'plan':r.get('plan'),'forecast':r.get('forecast')} for r in data['rows']},
                      'totals':{t['key']:{'amount':t['amount'],'draft_amount':t['draft_amount'],'complete':t['complete'],'known_count':t.get('known_count'),'plan':t.get('plan'),'forecast':t.get('forecast')} for t in data['totals']}})
    def known(value):
        if not value:return None
        if value['amount'] is not None:return Decimal(value['amount'])
        return Decimal(value['draft_amount']) if value.get('draft_amount') is not None and value.get('known_count') else None
    def summed(values):
        amounts=[x for x in map(known,values) if x is not None];complete=bool(values) and all(v and v['complete'] for v in values)
        return {'amount':money(sum(amounts,Decimal(0))) if complete else None,'draft_amount':money(sum(amounts,Decimal(0))) if amounts else None,
                'complete':complete,'known_count':len(amounts),
                **{key:money(sum((Decimal(v[key]) for v in values if v and v.get(key) is not None),Decimal(0)))
                   for key in ('plan','forecast') if any(v and v.get(key) is not None for v in values)}}
    def applicable(month,code):
        return month['rows'].get(code) or ({'amount':'0.00','complete':True,'not_applicable':True} if month['status']=='closed' and code.startswith('custom:') else None)
    total={'rows':{code:summed([applicable(m,code) for m in items]) for code in labels},
           'totals':{key:summed([m['totals'].get(key) for m in items]) for key,_,_ in STAGES}}
    return {'since':items[0]['month'],'until':items[-1]['month'],'months':items,'rows':list(labels.values()),
            'stages':[{'key':key,'label':label} for key,label,_ in STAGES],'total':total}


def save_budget(db,user,month,body):
    first,_=month_dates(month);book=owned(db,user['tenant_id'],first,lock=True)
    if body.budget_version!=(book.budget_version if book else 0):raise HTTPException(409,'План изменился. Обновите данные')
    current=report(db,user,month)
    unknown=[r.code for r in body.lines if r.code not in pnl_management.allowed_codes(current)]
    if unknown:raise HTTPException(422,'Неизвестная статья плана')
    if not book:
        book=Month(tenant_id=user['tenant_id'],month=first);db.add(book);db.flush()
    old={r.code:r for r in db.scalars(select(Budget).where(Budget.tenant_id==user['tenant_id'],Budget.month_id==book.id))}
    before={code:money(r.amount) for code,r in old.items()}
    wanted={r.code:r.amount for r in body.lines}
    for code,row in old.items():
        if code not in wanted:db.delete(row)
    for code,amount in wanted.items():
        if code in old:old[code].amount=amount
        else:db.add(Budget(tenant_id=user['tenant_id'],month_id=book.id,code=code,amount=amount,created_by=user['id']))
    book.budget_version=(book.budget_version or 0)+1
    db.flush()
    log(db,user,'pnl.budget_saved',{'month':month,'budget_version':book.budget_version,'before':before,'after':{k:money(v) for k,v in wanted.items()}})
    return report(db,user,month)


def save(db,user,month,body):
    first,_=month_dates(month);book=owned(db,user['tenant_id'],first,lock=True)
    if book and book.status=='closed':raise HTTPException(409,'Месяц закрыт. Сначала откройте корректировку с причиной')
    if body.version!=(book.version if book else 0):raise HTTPException(409,'Форма изменилась. Обновите данные, сохранив свой черновик')
    current=report(db,user,month)
    before={r['code']:r.get('custom') or {**r['manual'],'allocation':r.get('allocation')} for r in current['rows']}
    if current['source_hash']!=body.source_hash:raise HTTPException(409,'Данные источников изменились. Проверьте автозаполнение перед сохранением')
    mirrors={'custom:'+r.article_id for r in pnl_articles.bindings(db,user['tenant_id'],book) if r.active} if body.custom_articles is None else set()
    unknown=[r.code for r in body.lines if r.code not in LABELS and r.code not in mirrors]
    if unknown:raise HTTPException(422,'Неизвестная статья P&L')
    from .money_v2 import accounts_of
    accounts=set(accounts_of(db,user['tenant_id']))
    if any(set(r.allocation or {})-accounts for r in body.lines):raise HTTPException(422,'Площадка распределения не найдена')
    if book:claim(db,book,body.version)
    else:
        book=Month(tenant_id=user['tenant_id'],month=first);db.add(book);db.flush()
    book.settings=body.settings.model_dump(mode='json')
    db.flush()
    basis_data=current if current['settings']==book.settings else report(db,user,month)
    basis_rows={r['code']:r for r in basis_data['rows']}
    lines={r.code:r for r in db.scalars(select(Line).where(Line.tenant_id==user['tenant_id'],Line.month_id==book.id))}
    for item in body.lines:
        if item.code in mirrors:continue  # Older editors echo new rows; composition was not requested.
        row=lines.get(item.code)
        values=item.model_dump(exclude={'code'});values['allocation']={k:money(v) for k,v in item.allocation.items()} if item.allocation else None
        basis=basis_rows[item.code]['auto'].get('basis_hash')
        if item.mode!='auto' and item.verified:
            if item.source_proof is not None and item.source_proof!=basis:raise HTTPException(409,'Источник строки изменился. Повторно сверьте ручную сумму')
            if row and row.verified and row.source_proof!=basis and item.source_proof is None:
                raise HTTPException(409,'Новые данные требуют явного подтверждения ручного итога')
            values['source_proof']=basis
        elif item.mode=='auto':values['source_proof']=None
        if row:
            for key,value in values.items():setattr(row,key,value)
        else:db.add(Line(tenant_id=user['tenant_id'],month_id=book.id,created_by=user['id'],code=item.code,**values))
    db.flush()
    updated=report(db,user,month)
    pnl_articles.apply(db,user,book,body.custom_articles,{r['code']:r for r in updated['rows'] if not r.get('parent_code')})
    log(db,user,'pnl.form_saved',{'month':month,'version':book.version,'codes':[r.code for r in body.lines if r.code in LABELS]})
    result=report(db,user,month)
    after={r['code']:r.get('custom') or {**r['manual'],'allocation':r.get('allocation')} for r in result['rows']}
    changes=[{'code':code,'before':before.get(code),'after':after.get(code)} for code in sorted(before.keys()|after.keys()) if before.get(code)!=after.get(code)]
    if current['settings']!=result['settings']:changes.append({'code':'@settings','before':current['settings'],'after':result['settings']})
    db.add(PnlChange(tenant_id=user['tenant_id'],month_id=book.id,version=book.version,changes=serial(changes),created_by=user['id']))
    db.flush()
    return result


def snapshot(report):
    result=serial(report)
    # Keep public source evidence; histories never persist a private payroll breakdown.
    for row in result['rows']:
        if row['code']=='company_opex':
            row['auto'].pop('details',None)
            row['auto']['details_note']='В зафиксированном срезе сохранён общий итог команды и офиса без персональной детализации.'
    return result


def transition(db,user,month,body,action):
    pnl_management.require_head(user)
    from .cash_ledger import ledger_lock
    ledger_lock(db, user['tenant_id'])
    first,_=month_dates(month);book=owned(db,user['tenant_id'],first,lock=True)
    if not book or book.version!=body.version:raise HTTPException(409,'Версия месяца изменилась; обновите форму')
    current=report(db,user,month)
    if current['source_hash']!=body.source_hash:raise HTTPException(409,'Источники изменились; обновите форму')
    if action=='close':
        if book.status!='draft' or not current['can_close']:raise HTTPException(422,'Месяц не готов к закрытию: заполните и подтвердите все строки')
        frozen=snapshot(current);book.closed_snapshot=frozen;book.status='closed'
    else:
        if book.status!='closed':raise HTTPException(422,'Месяц уже открыт')
        frozen=snapshot(current);book.status='draft';book.closed_snapshot=None
    claim(db,book,body.version)
    db.add(Revision(tenant_id=user['tenant_id'],month_id=book.id,version=book.version,action=action,reason=body.reason,snapshot=frozen,fingerprint=digest(frozen),created_by=user['id']))
    log(db,user,'pnl.'+action,{'month':month,'version':book.version,'reason':body.reason});db.flush()
    return report(db,user,month)
