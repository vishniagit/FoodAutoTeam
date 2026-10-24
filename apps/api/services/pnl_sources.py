"""Read existing financial facts only; P&L autofill never starts marketplace jobs."""
from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceFact as Fact
from . import cash_ledger,money_v2

ZERO=Decimal(0)


def money(value):return format(Decimal(value).quantize(Decimal('.01')),'.2f') if value is not None else None


def automatic(db,user,since,until,settings):
    finance=money_v2.finance(db,user,since,until)
    accounts=money_v2.accounts_of(db,user['tenant_id'])
    by_account=list(zip(accounts.values(),finance['providers']))
    gross,returns,count=ZERO,ZERO,0
    for account,provider in by_account:
        kind='finance' if account.provider=='ozon' or provider['source']=='финансовый отчёт WB' else 'sales'
        for fact in db.scalars(select(Fact).where(Fact.tenant_id==user['tenant_id'],Fact.account_id==account.id,Fact.kind==kind,Fact.day>=since,Fact.day<=until)):
            if account.provider=='ym' or kind=='sales':
                if fact.category not in ('sale','return'):continue
                value=abs(fact.amount or ZERO)*(-1 if fact.category=='return' else 1)
                parts=[value]
            else:
                _,components,_=(money_v2.wb_operations if account.provider=='wb' else money_v2.ozon_operations)(fact.raw)
                parts=[amount for _,group,amount in components if group=='revenue']
            for value in parts:
                count+=1
                if value>=0:gross+=value
                else:returns-=value
    # Two representations of the same loaded revenue must reconcile exactly.
    reconciled=gross-returns==Decimal(finance['total']['revenue'])
    revenue_complete=bool(by_account) and all(p['complete'] for _,p in by_account) and reconciled
    revenue_known=bool(count) or revenue_complete
    fee_complete=bool(by_account)
    for account,p in by_account:
        fee_complete=fee_complete and money_v2.complete(db,user['tenant_id'],account.id,'finance',since,until) and not p['unknown'] and not (account.provider=='wb' and p['estimate'])
    fees=defaultdict(Decimal)
    for provider in finance['providers']:
        for line in provider['lines']:fees[line['key']]-=Decimal(line['amount'])
    accrual=cash_ledger.accrual_totals(db,user['tenant_id'],since,until)
    payroll=cash_ledger.can_payroll(db,user)
    # Internal category aggregates contain no people or payment descriptions.
    # Only the combined company amount is exposed without personal payroll access.
    categories=cash_ledger.accrual_by_category(db,user['tenant_id'],since,until,hide_payroll=False)
    ledger_rows=[r for r in cash_ledger.accrual_rows(db,user['tenant_id'],since,until) if not r.review and r.kind!='unclassified']
    ledger_complete=settings.business_expenses_confirmed and not accrual['unresolved_out']['count']
    rows={}
    def period_href(href):
        return href+f'?from={since}&to={until}' if href in ('/finance','/finance/expenses','/sales/report') else href
    def put(code,value,complete,source,href,details=None):
        href=period_href(href)
        rows[code]={'amount':money(value),'complete':bool(complete and value is not None),'source':source,'href':href,**({'details':details} if details else {})}
    put('sales',gross if revenue_known else None,revenue_complete,'Продажи из загруженных финансовых источников','/sales/report')
    put('returns',returns if revenue_known else None,revenue_complete,'Возвраты из тех же финансовых источников','/sales/report')
    put('cogs',finance['total']['cogs'] if count or revenue_complete else None,revenue_complete and finance['total']['cost_missing_count']==0,
        'Существующие версии себестоимости на дату операции. Комплектующие повторно не добавляются','/products/costs')
    fee_codes=set(money_v2.GROUPS)-{'ads','compensation'}
    fee_known=any(p['lines'] for _,p in by_account) or fee_complete
    put('marketplace_costs',sum((fees[k] for k in fee_codes),ZERO) if fee_known else None,fee_complete,
        'Удержания площадок без рекламы и компенсаций; оценки WB отмечены неполными','/finance',
        [{'label':money_v2.GROUPS[k],'amount':money(fees[k])} for k in money_v2.GROUPS if k in fee_codes and fees[k]])
    put('compensation',-fees['compensation'] if fee_known else None,fee_complete,'Компенсации из отчётов площадок','/finance')
    ads_source=accrual['ads_source']
    if ads_source=='bank':
        put('advertising',accrual['bank_ads'] if categories or ledger_complete else None,ledger_complete,'Выбранный источник рекламы — журнал расходов','/finance/expenses')
    else:
        put('advertising',fees['ads'] if fee_known else None,fee_complete and ads_source=='marketplace','Реклама из отчётов площадок'+(' — источник ещё не выбран' if ads_source=='unresolved' else ''),'/finance/expenses')
    company=sum((r.amount for r in ledger_rows if r.kind in ('opex','salary') and r.category_code not in ('ads','fulfillment','delivery')),ZERO)
    detail=None
    if payroll:
        from .cash_import import CATEGORIES
        parts=defaultdict(Decimal)
        for row in ledger_rows:
            if row.kind in ('opex','salary') and row.category_code not in ('ads','fulfillment','delivery'):parts[row.category_code]+=row.amount
        detail=[{'label':CATEGORIES[k][0] if k in CATEGORIES else 'Прочие расходы','amount':money(v)} for k,v in sorted(parts.items())]
    put('company_opex',company if categories or ledger_complete else None,ledger_complete,'Офис, команда и сервисы из журнала по месяцу начисления; ФОТ включён в общий итог','/finance/expenses',detail)
    for code in ('fulfillment','delivery','interest'):
        value=Decimal(accrual['financial_expense']) if code=='interest' else sum((r.amount for r in ledger_rows if r.kind in ('opex','salary') and r.category_code==code),ZERO)
        put(code,value if categories or ledger_complete else None,ledger_complete,'Журнал расходов по месяцу начисления','/finance/expenses')
        if code in ('fulfillment','delivery'):
            if settings.delivery_treatment=='included_in_cogs':
                put(code,ZERO,True,'По подтверждённому выбору пользователя включено в себестоимость, повторно не списывается','/products/costs')
            elif settings.delivery_treatment=='unconfirmed':rows[code]['complete']=False
    for code,label in [('other_income','Прочие доходы по начислению, не банковские поступления'),('writeoffs','Списания по подтверждённым актам и стоимости'),('depreciation','Амортизация за месяц по расчёту бухгалтера'),('taxes','Начисленные налоги месяца, не сумма оплаты ЕНП'),('vat_adjustment','Корректировка НДС по расчёту бухгалтера')]:
        put(code,None,False,label,'/finance/pnl/manual')
    if settings.vat_status=='not_payer':put('vat_adjustment',ZERO,True,'В настройках явно указано: не плательщик НДС','/finance/pnl/manual')
    quality=[{'key':'source:'+a.id,'label':p['name'],'complete':p['complete'],'description':p['source'],'href':'/tools/marketplace-sources'} for a,p in by_account]
    quality.extend([
        {'key':'costs','label':'Себестоимость','complete':rows['cogs']['complete'],'description':f"Товаров без подтверждённой стоимости: {finance['total']['cost_missing_count']}",'href':'/products/costs'},
        {'key':'expenses','label':'Расходы компании','complete':ledger_complete,'description':f"Неразнесённых операций: {accrual['unresolved_out']['count']}. Полнота журнала подтверждается в форме.",'href':'/finance/expenses'},
        {'key':'tax','label':'Налоговые данные','complete':bool(settings.tax_regime and settings.vat_status!='unknown'),'description':'Режим и начисленные суммы подтверждает бухгалтер; ставки не предполагаются','href':'/finance/pnl/manual'},
    ])
    for item in quality:item['href']=period_href(item['href'])
    if not reconciled:quality.append({'key':'revenue_mismatch','label':'Сверка выручки','complete':False,'description':'Выручка не сошлась с существующим расчётом; нужна проверка источника','href':'/finance'})
    return {'rows':rows,'quality':quality,'providers':finance['providers'],'payroll_access':payroll,'bank_tax_payments':categories.get('tax'),
            'revenue_reconciled':reconciled,'account_count':len(accounts),'cost_missing_count':finance['total']['cost_missing_count']}
