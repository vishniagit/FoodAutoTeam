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
from ..pnl_models import PnlMonth as Month,PnlManualLine as Line,PnlRevision as Revision
from ..pnl_schemas import PnlSettings
from ..security import permissions
from .audit import log
from .operations import claim
from .marketplace_reports import today
from .pnl_sources import automatic,money
from . import pnl_articles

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
        result=dict(book.closed_snapshot)
        result.setdefault('layout',pnl_articles.layout(result['rows'],STAGES))
        from .cash_ledger import can_payroll
        result.update(version=book.version,status='closed',can_write='finance.write' in permissions(user),payroll_access=can_payroll(db,user),
                      history_count=db.scalar(select(func.count()).select_from(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id)))
        return result
    settings=PnlSettings(**(book.settings if book else {}))
    auto=automatic(db,user,start,end,settings)
    source_hash=digest({'month':month,'settings':settings.model_dump(),'sources':auto,'as_of':str(today())})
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
        issues=list(source.get('issues',[])) if mode!='replace' else []
        if mode!='auto' and not line.verified:issues.append({'code':'manual_verification','title':'Ручная сумма внесена, но не подтверждена по указанному основанию','href':'/finance/pnl/manual'})
        if not complete:blockers.append({'key':code,'title':label+': '+(issues[0]['title'] if issues else 'подтвердите данные или заполните итог вручную'),'href':'/finance/pnl/manual?month='+month+'#pnl-field-'+code})
        status='confirmed_zero' if complete and value==0 else 'complete' if complete else 'partial' if value is not None else 'missing'
        rows.append({'code':code,'label':label,'group':group,'sign':sign,'auto':source,'amount':money(value),'complete':complete,'status':status,'issues':issues,
                     'manual':{'mode':mode,'amount':money(input_amount),'source_note':line.source_note if line else '', 'verified':line.verified if line else False}})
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
    if not auto['revenue_reconciled']:blockers.append({'key':'reconciliation','title':'Не сошлась контрольная сумма выручки из источников'})
    return {'month':month,'since':str(start),'until':str(end),'as_of':str(today()),'version':book.version if book else 0,'status':book.status if book else 'draft',
            'settings':settings.model_dump(mode='json'),'source_hash':source_hash,'layout':pnl_articles.layout(rows,STAGES),'rows':rows,'totals':totals,'quality':auto['quality'],
            'bank_tax_payments':auto['bank_tax_payments'],'payroll_access':auto['payroll_access'],'cost_method':'Существующие версии себестоимости на дату операции',
            'blockers':blockers,'can_close':not blockers,'can_write':'finance.write' in permissions(user),
            'history_count':db.scalar(select(func.count()).select_from(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.month_id==book.id)) if book else 0}


def save(db,user,month,body):
    first,_=month_dates(month);book=owned(db,user['tenant_id'],first,lock=True)
    if book and book.status=='closed':raise HTTPException(409,'Месяц закрыт. Сначала откройте корректировку с причиной')
    if body.version!=(book.version if book else 0):raise HTTPException(409,'Форма изменилась. Обновите данные, сохранив свой черновик')
    current=report(db,user,month)
    if current['source_hash']!=body.source_hash:raise HTTPException(409,'Данные источников изменились. Проверьте автозаполнение перед сохранением')
    mirrors={'custom:'+r.article_id for r in pnl_articles.bindings(db,user['tenant_id'],book) if r.active} if body.custom_articles is None else set()
    unknown=[r.code for r in body.lines if r.code not in LABELS and r.code not in mirrors]
    if unknown:raise HTTPException(422,'Неизвестная статья P&L')
    if book:claim(db,book,body.version)
    else:
        book=Month(tenant_id=user['tenant_id'],month=first);db.add(book);db.flush()
    book.settings=body.settings.model_dump(mode='json')
    lines={r.code:r for r in db.scalars(select(Line).where(Line.tenant_id==user['tenant_id'],Line.month_id==book.id))}
    for item in body.lines:
        if item.code in mirrors:continue  # Older editors echo new rows; composition was not requested.
        row=lines.get(item.code)
        if row:
            for key,value in item.model_dump(exclude={'code'}).items():setattr(row,key,value)
        else:db.add(Line(tenant_id=user['tenant_id'],month_id=book.id,created_by=user['id'],**item.model_dump()))
    db.flush()
    updated=report(db,user,month)
    pnl_articles.apply(db,user,book,body.custom_articles,{r['code']:r for r in updated['rows'] if not r.get('parent_code')})
    log(db,user,'pnl.form_saved',{'month':month,'version':book.version,'codes':[r.code for r in body.lines if r.code in LABELS]})
    return report(db,user,month)


def snapshot(report):
    result=serial(report)
    # Keep public source evidence; histories never persist a private payroll breakdown.
    for row in result['rows']:
        if row['code']=='company_opex':
            row['auto'].pop('details',None)
            row['auto']['details_note']='В зафиксированном срезе сохранён общий итог команды и офиса без персональной детализации.'
    return result


def transition(db,user,month,body,action):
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
