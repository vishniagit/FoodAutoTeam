"""Read existing financial facts only; P&L autofill never starts marketplace jobs."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceFact as Fact
from . import cash_ledger,money_v2

ZERO=Decimal(0)


def money(value):return format(Decimal(value).quantize(Decimal('.01')),'.2f') if value is not None else None


def automatic(db,user,since,until,settings,*,as_of=None):
    from .marketplace_normalization import status as normalization_status
    normalization=normalization_status(db,user['tenant_id'],since,until)
    revenue_evidence={}
    finance=money_v2.finance(db,user,since,until,revenue_evidence=revenue_evidence)
    accounts=money_v2.accounts_of(db,user['tenant_id'])
    by_account=list(zip(accounts.values(),finance['providers']))
    from .marketplace_reports import today
    as_of=as_of or today()
    expected=min(until,as_of-timedelta(days=1))
    source_coverage=[]
    fact_basis=[]
    gross,returns,count=ZERO,ZERO,0
    revenue_parts=[]
    # Per-account split of the marketplace-sourced rows; company rows stay unsplit.
    channel_accounts=[];channel_values={code:{} for code in ('sales','returns','marketplace_costs','compensation','advertising')}
    for account,provider in by_account:
        account_gross,account_returns,account_count=ZERO,ZERO,0
        kind='finance' if account.provider=='ozon' or provider['source']=='финансовый отчёт WB' else 'sales'
        sales_through=money_v2.loaded_through(db,user['tenant_id'],account.id,kind,since,until)
        fees_through=money_v2.loaded_through(db,user['tenant_id'],account.id,'finance',since,until)
        full=provider['complete'] and money_v2.complete(db,user['tenant_id'],account.id,'finance',since,until) and not (account.provider=='wb' and provider['estimate'])
        # WB publishes the final finance report weekly. Its unsettled latest
        # week is expected during an open month, never proof of full coverage.
        finance_due=min(expected,as_of-timedelta(days=7)) if account.provider=='wb' else expected
        sales_due=finance_due if account.provider=='wb' and kind=='finance' else expected
        current=(since<=as_of<=until and expected>=since and sales_through is not None and sales_through>=sales_due
                 and (finance_due<since or fees_through is not None and fees_through>=finance_due))
        source_coverage.append({'key':account.id,'label':provider['name']+' · '+account.label,'provider':account.provider,
            'state':'complete' if full else 'current_partial' if current else 'not_started' if since>as_of else 'delayed',
            'sales_kind':kind,'sales_through':str(sales_through) if sales_through else None,
            'finance_through':str(fees_through) if fees_through else None,
            'expected_through':str(expected) if expected>=since else None,
            'finance_due_through':str(finance_due) if finance_due>=since else None,
            'href':'/tools/marketplace-sources'})
        # Columns only: raw JSON is decoded just where the operation breakdown needs it.
        raw_needed=not (account.provider=='ym' or kind=='sales')
        columns=[Fact.id,Fact.payload_hash,Fact.revision,Fact.category,Fact.amount]+([Fact.raw] if raw_needed else [])
        if account.id in revenue_evidence:
            evidence=revenue_evidence[account.id]
        else:
            evidence=[]
            for fact in db.execute(select(*columns).where(Fact.tenant_id==user['tenant_id'],Fact.account_id==account.id,Fact.kind==kind,Fact.day>=since,Fact.day<=until)):
                parts=[]
                if raw_needed:
                    _,components,_=(money_v2.wb_operations if account.provider=='wb' else money_v2.ozon_operations)(fact.raw)
                    parts=[amount for _,group,amount in components if group=='revenue']
                elif fact.category in ('sale','return'):
                    parts=[abs(fact.amount or ZERO)*(-1 if fact.category=='return' else 1)]
                evidence.append((fact.id,fact.payload_hash,fact.revision,parts))
        for identity,payload_hash,revision,parts in evidence:
            fact_basis.append((identity,payload_hash,revision))
            for value in parts:
                count+=1;account_count+=1
                if value>=0:gross+=value;account_gross+=value
                else:returns-=value;account_returns-=value
        known=bool(account_count) or provider['complete']
        href=f'/finance/wb/operations?from={since}&to={until}&account_id={account.id}' if account.provider=='wb' else f'/finance?from={since}&to={until}' if account.provider=='ym' else f'/finance/ozon-fees?from={since}&to={until}'
        revenue_parts.append({'label':provider['name']+' · '+account.label,'sales':money(account_gross) if known else None,'returns':money(account_returns) if known else None,'note':provider['source'],'href':href})
        channel_accounts.append({'id':account.id,'label':provider['name']+' · '+account.label,'provider':account.provider,'complete':bool(provider['complete'])})
        lines={line['key']:Decimal(line['amount']) for line in provider['lines']}
        channel_values['sales'][account.id]=money(account_gross) if known else None
        channel_values['returns'][account.id]=money(account_returns) if known else None
        channel_values['marketplace_costs'][account.id]=money(-sum((v for k,v in lines.items() if k not in ('ads','compensation')),ZERO))
        channel_values['compensation'][account.id]=money(lines.get('compensation',ZERO))
        channel_values['advertising'][account.id]=money(-lines.get('ads',ZERO))
    # Two representations of the same loaded revenue must reconcile exactly.
    source_revenue = gross - returns
    control_revenue = Decimal(finance['total']['revenue'])
    reconciled = source_revenue == control_revenue
    reconciliation_amounts = {
        'reports': money(source_revenue), 'control': money(control_revenue),
        'difference': money(source_revenue - control_revenue),
    }
    revenue_complete=bool(by_account) and all(p['complete'] and not (a.provider=='wb' and p['estimate']) for a,p in by_account) and reconciled
    revenue_known=bool(count) or revenue_complete
    fee_complete=bool(by_account)
    for account,p in by_account:
        fee_complete=fee_complete and money_v2.complete(db,user['tenant_id'],account.id,'finance',since,until) and not p['unknown'] and not (account.provider=='wb' and p['estimate'])
    fees=defaultdict(Decimal)
    for provider in finance['providers']:
        for line in provider['lines']:fees[line['key']]-=Decimal(line['amount'])
    from .business_accrual import projection,category_pnl
    business=projection(db,user['tenant_id'],since,until)
    accrual=business['summary']
    payroll=cash_ledger.can_payroll(db,user)
    categories=business['categories']
    all_ledger=business['ledger'];mapped=business['mapped'];recognized=business['recognized']
    def remaining(row):return row.amount-mapped.get(row.id,ZERO)
    ledger_rows=business['valid_ledger']
    ledger_complete=settings.business_expenses_confirmed and not accrual['unresolved_out']['count']
    rows={}
    def period_href(href):
        return href+f'?from={since}&to={until}' if href in ('/finance','/finance/expenses','/sales/report') else href
    def put(code,value,complete,source,href,details=None):
        href=period_href(href)
        rows[code]={'amount':money(value),'complete':bool(complete and value is not None),'source':source,'href':href,**({'details':details} if details else {})}
    put('sales',gross if revenue_known else None,revenue_complete,'Продажи из загруженных финансовых источников','/finance')
    put('returns',returns if revenue_known else None,revenue_complete,'Возвраты из тех же финансовых источников','/finance')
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
        bank_ads=business['ledger_by_pnl'].get('advertising',ZERO)
        put('advertising',bank_ads if categories or ledger_complete else None,ledger_complete,'Выбранный источник рекламы — журнал расходов','/finance/expenses')
    elif ads_source=='both':
        # Separate spends: marketplace deductions plus journal advertising (bloggers, social media).
        bank_ads=business['ledger_by_pnl'].get('advertising',ZERO)
        bank_known=bool(categories) or ledger_complete
        known_parts=([fees['ads']] if fee_known else [])+([bank_ads] if bank_known else [])
        put('advertising',sum(known_parts,ZERO) if known_parts else None,fee_complete and ledger_complete,
            'Реклама площадок из их отчётов и реклама бизнеса из журнала расходов','/finance/expenses')
    else:
        put('advertising',fees['ads'] if fee_known else None,fee_complete and ads_source=='marketplace','Реклама из отчётов площадок'+(' — источник ещё не выбран' if ads_source=='unresolved' else ''),'/finance/expenses')
    company=business['ledger_by_pnl'].get('company_opex',ZERO)
    detail=None
    if payroll:
        from .cash_import import CATEGORIES
        parts=defaultdict(Decimal)
        for row in ledger_rows:
            if category_pnl(row,business['catalog'])=='company_opex':parts[row.category_code]+=remaining(row)
        detail=[{'label':CATEGORIES[k][0] if k in CATEGORIES else 'Прочие расходы','amount':money(v)} for k,v in sorted(parts.items())]
    put('company_opex',company if categories or ledger_complete else None,ledger_complete,'Офис, команда и сервисы из журнала по месяцу начисления; ФОТ включён в общий итог','/finance/expenses',detail)
    for code in ('fulfillment','delivery','interest'):
        value=business['ledger_by_pnl'].get(code,ZERO)
        put(code,value if categories or ledger_complete else None,ledger_complete,'Журнал расходов по месяцу начисления','/finance/expenses')
        if code in ('fulfillment','delivery'):
            if settings.delivery_treatment=='included_in_cogs':
                put(code,ZERO,True,'По подтверждённому выбору пользователя включено в себестоимость, повторно не списывается','/products/costs')
            elif settings.delivery_treatment=='unconfirmed':rows[code]['complete']=False
    for code,label in [('other_income','Прочие доходы по начислению, не банковские поступления'),('writeoffs','Списания по подтверждённым актам и стоимости'),('depreciation','Амортизация за месяц по расчёту бухгалтера'),('taxes','Начисленные налоги месяца, не сумма оплаты ЕНП'),('vat_adjustment','Корректировка НДС по расчёту бухгалтера')]:
        put(code,None,False,label,'/finance/pnl/manual')
    for code in ('other_income','writeoffs','depreciation'):
        if code in business['ledger_by_pnl']:
            put(code,business['ledger_by_pnl'][code],ledger_complete,'Подтверждённая классификация журнала по месяцу начисления','/finance/expenses')
    for code in ('sales','cogs'):
        if code in business['ledger_by_pnl']:
            rows[code]['amount']=money(Decimal(rows[code]['amount'] or ZERO)+business['ledger_by_pnl'][code])
            rows[code]['complete']=bool(rows[code]['complete'] and ledger_complete)
            rows[code]['source']+='; явное назначение статьи журнала'
    if settings.vat_status=='not_payer':put('vat_adjustment',ZERO,True,'В настройках явно указано: не плательщик НДС','/finance/pnl/manual')
    for item in recognized:
        target=rows[item.pnl_code]
        target['amount']=money(Decimal(target['amount'] or ZERO)+item.amount)
        target['source']+='; подтверждённые начисления из согласованных заявок'
        if payroll or not item.snapshot.get('is_payroll'):
            target.setdefault('details',[]).append({'label':'Начисление по согласованной заявке','amount':money(item.amount),
                'href':'/finance/requests?request='+item.request_id})
    if normalization['stale_rows'] or normalization['errors']:
        for code in ('sales','returns','cogs'):rows[code]['complete']=False
    describe(db,user,since,until,settings,finance,by_account,rows,revenue_parts,accrual,reconciled)
    if normalization['stale_rows'] or normalization['errors']:
        for code in ('sales','returns','cogs'):
            rows[code]['issues'].insert(0,{'code':'stale_normalization','title':'Сохранённые исходники требуют проверки по актуальным правилам разбора',
                'href':'/finance/pnl/readiness?month='+since.strftime('%Y-%m')+'#pnl-normalization'})
    # Fingerprints use source composition, never the reader's permissions or today's date.
    # Only opaque hashes leave this adapter, including for private payroll rows.
    def fingerprint(value):return sha256(json.dumps(value,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()
    marketplace_basis=sorted(tuple(r) for r in db.execute(select(Fact.id,Fact.payload_hash,Fact.revision).where(Fact.tenant_id==user['tenant_id'],Fact.account_id.in_(list(accounts)),Fact.kind.in_(['sales','finance']),Fact.day>=since,Fact.day<=until)))
    for code,row in rows.items():
        basis={'amount':row['amount'],'complete':row['complete'],'source':row['source'],'calculation':row['calculation'],'issues':row['issues']}
        if code in ('sales','returns'):basis['facts']=sorted(fact_basis)
        if code in ('sales','returns','cogs'):basis['self_buyouts']=settings.self_buyouts
        if code in ('taxes','vat_adjustment'):basis['tax_settings']={k:v for k,v in settings.model_dump().items() if k.startswith(('tax_','vat_'))}
        if code in ('marketplace_costs','compensation') or code=='advertising' and ads_source!='bank':basis['facts']=marketplace_basis
        if code=='advertising':basis['ads_source']=ads_source
        if code=='cogs':basis.update(facts=sorted(fact_basis),products=finance['products'])
        if code in ('sales','cogs','company_opex','fulfillment','delivery','interest','other_income','writeoffs','depreciation') or code=='advertising' and ads_source in ('bank','both'):
            def relevant(r):
                if r.review or r.kind=='unclassified':return True
                return category_pnl(r,business['catalog'])==code
            basis['ledger']=sorted((r.id,r.version,str(r.amount),r.kind,r.category_code,str(r.period),r.review,r.direction) for r in all_ledger if relevant(r))
        if code in ('company_opex','advertising','fulfillment','delivery','interest'):
            basis['expense_requests']=sorted((a.id,a.fingerprint) for a in recognized if a.pnl_code==code)
            def mapped_code(r):
                target=category_pnl(r,business['catalog'])
                if target=='advertising' and ads_source not in ('bank','both'):return None
                if target in ('fulfillment','delivery') and settings.delivery_treatment=='included_in_cogs':return None
                return target
            basis['payment_allocations']={r.id:str(mapped[r.id]) for r in all_ledger if r.id in mapped and mapped_code(r)==code}
        row['basis_hash']=fingerprint(basis)
    quality=[{'key':'source:'+a.id,'label':p['name'],'complete':p['complete'] and not (a.provider=='wb' and p['estimate']),
        'state':source_coverage[index]['state'],'description':p['source']+(' · текущий месяц ещё не завершён' if source_coverage[index]['state']=='current_partial' else ''),
        'href':'/tools/marketplace-sources'} for index,(a,p) in enumerate(by_account)]
    quality.extend([
        {'key':'costs','label':'Себестоимость','complete':rows['cogs']['complete'],'description':f"Товаров без подтверждённой стоимости: {finance['total']['cost_missing_count']}",'href':'/products/costs'},
        {'key':'expenses','label':'Расходы компании','complete':ledger_complete,'description':f"Неразнесённых операций: {accrual['unresolved_out']['count']}. Полнота журнала подтверждается в форме.",'href':'/finance/expenses'},
        {'key':'tax','label':'Налоговый режим и статус НДС','complete':bool(settings.tax_regime and settings.vat_status!='unknown'),'description':'Режим и начисленные суммы подтверждает бухгалтер; ставки не предполагаются','href':'/finance/pnl/manual'},
    ])
    for item in quality:item['href']=period_href(item['href'])
    if not reconciled:quality.append({'key':'revenue_mismatch','label':'Сверка выручки','complete':False,'description':'Выручка не сошлась с существующим расчётом; нужна проверка источника','href':'/finance'})
    if ads_source=='bank':channel_values.pop('advertising')
    if normalization['stale_rows'] or normalization['errors']:
        quality.append({'key':'normalization','label':'Актуальность разбора исходников','complete':False,
            'description':f"Устаревших строк: {normalization['stale_rows']}. Пересчёт исходников требует проверки.",'href':'/finance/pnl/readiness?month='+since.strftime('%Y-%m')+'#pnl-normalization'})
    exclusions=draft_exclusions(db,user,since,until,business)
    return {**exclusions,'rows':rows,'quality':quality,'channels':{'accounts':channel_accounts,'values':channel_values},'providers':finance['providers'],'payroll_access':payroll,'bank_tax_payments':accrual['tax_payments'] if any(r.kind=='tax' for r in all_ledger) else None,
            'revenue_reconciled':reconciled,'reconciliation_amounts':reconciliation_amounts,'source_coverage':source_coverage,'normalization':normalization,
            'account_count':len(accounts),'cost_missing_count':finance['total']['cost_missing_count']}


def describe(db,user,since,until,settings,finance,accounts,rows,revenue_parts,accrual,reconciled):
    """Explain existing values and missing inputs without loading external services."""
    source_href='/tools/marketplace-sources'
    manual_href='/finance/pnl/manual'
    ledger_href=f'/finance/expenses?from={since}&to={until}'
    def issue(code,title,href):return {'code':code,'title':title,'href':href}
    revenue_issues=[];fee_issues=[]
    if not accounts:
        empty=issue('accounts','Нет подключённых кабинетов и загруженных отчётов за месяц','/settings/integrations')
        revenue_issues.append(empty);fee_issues.append(empty)
    for account,provider in accounts:
        name=provider['name']+' · '+account.label
        kind='finance' if account.provider=='ozon' or provider['source']=='финансовый отчёт WB' else 'sales'
        if not provider['complete']:
            through=money_v2.loaded_through(db,user['tenant_id'],account.id,kind,since,until)
            title=name+(': данные загружены по '+str(through) if through else ': нет полностью загруженного периода')
            revenue_issues.append(issue('period:'+account.id,title,source_href))
        if account.provider=='wb' and provider['estimate']:
            revenue_issues.append(issue('estimate:'+account.id,name+': пока использованы оперативные продажи; нужен финансовый отчёт за месяц','/finance/wb'))
        if not money_v2.complete(db,user['tenant_id'],account.id,'finance',since,until):
            fee_issues.append(issue('finance:'+account.id,name+': финансовый отчёт загружен не за весь месяц',source_href))
        if provider['unknown']:
            fee_issues.append(issue('fees:'+account.id,name+': не подтверждены статьи — '+', '.join(p['label'] for p in provider['unknown']),source_href))
        if account.provider=='wb' and provider['estimate']:
            fee_issues.append(issue('estimate:'+account.id,name+': удержания из продаж являются оценкой, без полной разбивки','/finance/wb'))
    if not reconciled:revenue_issues.append(issue('revenue_mismatch','Контрольная сумма выручки не сошлась с действующим финансовым расчётом','/finance'))
    cost_issues=list(revenue_issues)
    for gap in finance['gaps']:
        if gap['key'] in ('cost','cost_returns','packaging'):
            cost_issues.append(issue(gap['key'],gap['title']+'. '+gap['description'],gap.get('href','/products/costs')))
    ledger_issues=[]
    if not settings.business_expenses_confirmed:
        ledger_issues.append(issue('journal_completeness','Не подтверждено, что все расходы месяца внесены в журнал',manual_href))
    if accrual['unresolved_out']['count']:
        ledger_issues.append(issue('unresolved',f"Неразнесённых или проверяемых платежей: {accrual['unresolved_out']['count']}. Они пока исключены из расчёта",ledger_href+'&tab=review'))
    pending=accrual.get('pending_import') or {}
    if pending.get('count'):
        ledger_issues.append(issue('pending_import',f"Строк реестра без даты платежа или с изменённой учтённой строкой: {pending['count']} на {pending['amount']} ₽. Они не загружены в журнал — разберите их в импорте выписки",f'/finance/expenses?from={since}&to={until}&tab=imports'))
    reasons={'sales':revenue_issues,'returns':revenue_issues,'cogs':cost_issues,'marketplace_costs':fee_issues,'compensation':fee_issues,
             'company_opex':ledger_issues,'interest':ledger_issues,'fulfillment':list(ledger_issues),'delivery':list(ledger_issues)}
    if accrual['ads_source']=='bank':reasons['advertising']=list(ledger_issues)
    elif accrual['ads_source']=='both':reasons['advertising']=list(fee_issues)+[i for i in ledger_issues if i not in fee_issues]
    else:
        reasons['advertising']=list(fee_issues)
        if accrual['ads_source']!='marketplace':reasons['advertising'].append(issue('ads_source','Не выбран источник рекламы: отчёты площадок или журнал расходов',ledger_href))
    for code in ('fulfillment','delivery'):
        if settings.delivery_treatment=='included_in_cogs':reasons[code]=[]
        elif settings.delivery_treatment=='unconfirmed':reasons[code].append(issue('delivery_policy','Не подтверждено, включён ли этот расход в себестоимость. Нужно исключить повторное списание',manual_href))
    documents={'other_income':'Нужны документы о прочих доходах по начислению либо подтверждение их отсутствия',
               'writeoffs':'Нужны акты списания, брака или утилизации с себестоимостью либо подтверждение отсутствия',
               'depreciation':'Нужен расчёт амортизации за месяц либо подтверждение её отсутствия',
               'taxes':'Нужен расчёт начисленных налогов от бухгалтера. Оплата ЕНП не заменяет начисление',
               'vat_adjustment':'Нужен расчёт корректировки НДС от бухгалтера или подтверждённый статус «Не плательщик НДС»'}
    for code,title in documents.items():reasons[code]=[] if rows[code]['complete'] else [issue('document:'+code,title,manual_href)]
    formulas={'sales':'Сумма продаж по каждому кабинету до вычета возвратов',
              'returns':'Сумма возвратов из тех же отчётов; в P&L вычитается из продаж',
              'cogs':'Сумма себестоимости проданных единиц за вычетом себестоимости возвратов, по действующим версиям стоимости на дату операции. Возврат без даты исходной продажи — по себестоимости на дату возврата',
              'marketplace_costs':'Сумма удержаний по статьям без рекламы и компенсаций. Возврат удержания уменьшает расход',
              'compensation':'Сумма компенсаций и их корректировок из отчётов площадок',
              'advertising':'Расход только из выбранного источника рекламы. Второй источник повторно не прибавляется',
              'company_opex':'Общие расходы журнала: команда, офис и сервисы. Реклама, доставка до МП и фулфилмент учитываются отдельно. Если месяц начисления не указан, используется дата платежа',
              'fulfillment':'Фулфилмент из журнала по месяцу начисления, если он не включён в себестоимость',
              'delivery':'Доставка до МП из журнала по месяцу начисления, если она не включена в себестоимость',
              'interest':'Начисленные финансовые расходы из журнала. Тело кредита не включается'}
    for code,row in rows.items():
        row['issues']=[] if row['complete'] else reasons.get(code,[])
        if not row['complete'] and not row['issues']:row['issues']=[issue('missing:'+code,'Данные источника за месяц ещё не подтверждены',row['href'])]
        row['calculation']=formulas.get(code,'Сумма за месяц по подтверждённому ручному документу; без предполагаемых ставок')
    for code in ('sales','returns'):
        rows[code]['details']=[{'label':p['label'],'amount':p[code],'note':p['note'],'href':p['href']} for p in revenue_parts]
    rows['cogs']['details']=[{'label':(p['code']+' · ' if p['code'] else '')+p['name'],'amount':money(p['cogs']),
                            'note':('Стоимость не подтверждена' if p['cogs'] is None else 'Стоимость по датам операций')+f". Единиц за вычетом возвратов: {p['units']}",
                            'href':'/products/costs'} for p in finance['products'] if not p.get('shared')]
    if rows['cogs']['amount'] is not None:
        shown=sum((Decimal(part['amount']) for part in rows['cogs']['details'] if part['amount'] is not None),ZERO)
        difference=Decimal(rows['cogs']['amount'])-shown
        if difference:
            raw_sum=sum((Decimal(p['cogs']) for p in finance['products'] if not p.get('shared') and p['cogs'] is not None),ZERO)
            rounding=raw_sum==Decimal(finance['total']['cogs'])
            rows['cogs']['details'].append({'label':'Округление разбивки до копеек' if rounding else 'Остальная сумма действующего расчёта','amount':money(difference),'note':'Сверка суммы показанных строк с итогом источника'})
    rows['cogs']['details_note']='Разбивка из действующего расчёта по товарам. При отсутствии цены часть стоимости не входит в известный итог. Суммы отображены с округлением до копеек.'
    for code,group in [('compensation','compensation'),('advertising','ads')]:
        if code=='advertising' and accrual['ads_source']=='bank':continue
        rows[code]['details']=[{'label':p['name']+' · '+a.label,'amount':money(sum((Decimal(v['amount']) for v in p['lines'] if v['key']==group),ZERO)*(1 if group=='compensation' else -1)),'note':p['source']} for a,p in accounts]
    if accrual['ads_source']=='both':
        rows['advertising']['details'].append({'label':'Журнал расходов: реклама бизнеса','amount':accrual['bank_ads'],'note':'Блогеры, соцсети и другая реклама вне удержаний площадок'})
    if not rows['company_opex'].get('details'):rows['company_opex']['details_note']='Доступен общий итог команды и офиса. Персональная детализация ФОТ требует отдельного допуска.'


def draft_exclusions(db,user,since,until,business=None):
    from .business_accrual import projection, category_pnl
    business=business or projection(db,user['tenant_id'],since,until)
    accrual=business['summary'];ads_source=accrual['ads_source'];all_ledger=business['ledger']
    excluded=[]
    unmapped=[row for row in all_ledger if row.kind=='other_income' and not row.review and category_pnl(row,business['catalog']) is None]
    if unmapped:
        excluded.append({'code':'unmapped_income','label':'Прочие поступления без назначения P&L',
                         'amount':money(sum((row.amount*(1 if row.direction=='in' else -1) for row in unmapped),ZERO)),'count':len(unmapped)})
    if ads_source not in ('bank','both') and Decimal(accrual['bank_ads']):
        excluded.append({'code':'advertising','label':'Реклама из журнала: источник не выбран' if ads_source=='unresolved' else 'Реклама из журнала: выбран источник площадок',
                         'amount':accrual['bank_ads'],'count':None})
    for code,label,key in [('unresolved','Неразнесённые платежи','unresolved_out'),('pending_import','Строки импорта, ожидающие обработки','pending_import')]:
        item=accrual[key]
        if item['count']:excluded.append({'code':code,'label':label,'amount':item['amount'],'count':item['count']})
    visible_ids={r.id for r in db.scalars(cash_ledger.visible_query(db,user))}
    hidden=sum((r.review or r.kind=='unclassified') and getattr(r,'parent_id',r.id) not in visible_ids for r in all_ledger)
    return {'excluded':excluded,'hidden_unresolved_count':hidden}


def recalculate_sales(db, user, month):
    from fastapi import HTTPException
    from . import marketplace_normalization, pnl, pnl_period_lock, platform_finance_input
    from .audit import log

    since, until = pnl.month_dates(month)
    pnl_period_lock.assert_month_open(db, user['tenant_id'], since)
    preview = marketplace_normalization.preview(db, user['tenant_id'], since, until)
    if preview['summary']['errors']:
        raise HTTPException(422, 'Часть отчёта Яндекс Маркета не читается. Проверьте загрузку отчёта за этот месяц в настройках синхронизации.')
    if preview['changes']:
        result = marketplace_normalization.apply(db, user, since, until, preview['preview_hash'])
        if not result['replayed']:
            log(db, user, 'finance.sales_recalculated', {
                'month': month, 'run_id': result['id'], 'rows': len(preview['changes']),
            })
            platform_finance_input.invalidate(db, user)
            db.expire_all()
    return pnl.report(db, user, month)
