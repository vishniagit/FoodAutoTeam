"""Expense read model: existing accruals, Decimal money, no marketplace calls.

Amounts are costs (positive), credits/compensation negative. Unknown ledger
amounts are null. Partial-cost profit retains money_v2's known-product basis.
"""
from calendar import monthrange
from datetime import timedelta
from decimal import Decimal
from . import cash_ledger, money_v2
from .cash_import import CATEGORIES
from .opex import money
from .business_accrual import projection
from .offer_units import add_known

ZERO = Decimal(0)
OFFICE = {'services', 'subscriptions', 'administration', 'design', 'rent', 'bank'}
GROUPS = {'marketplace': 'Площадки', 'goods': 'Товар', 'promotion': 'Продвижение',
          'execution': 'Исполнение', 'team': 'Команда', 'office': 'Офис и сервисы',
          'tax': 'Налоги', 'financial': 'Финансовые', 'unclassified': 'Не разнесено'}


def ratio(value, denominator):
    return str((value/denominator).quantize(Decimal('.000001'))) if denominator is not None and denominator > 0 else None


def single_month(since,until):
    return since.day==1 and since.year==until.year and since.month==until.month and until.day==monthrange(until.year,until.month)[1]


def pnl_bridge(report):
    rows=[]
    for row in report['rows']:
        if not row.get('contributing',True):continue
        automatic=Decimal(row['auto']['amount']) if row['auto']['amount'] is not None else None
        amount=Decimal(row['amount']) if row['amount'] is not None else None
        delta=amount-automatic if amount is not None and automatic is not None else None
        if row.get('custom') or row['manual']['mode']!='auto':
            rows.append({'code':row['code'],'label':row['label'],'automatic_amount':money(automatic) if automatic is not None else None,
                'pnl_amount':money(amount) if amount is not None else None,'manual_effect':money(delta) if delta is not None else None,
                'mode':row['manual']['mode'],'complete':row['complete']})
    total=next(row for row in report['totals'] if row['key']=='net_profit')
    return {'month':report['month'],'status':report['status'],'version':report['version'],
        'basis':'closed_pnl_snapshot' if report['status']=='closed' else 'shared_business_accruals',
        'pnl_net_profit':total['amount'],'draft_net_profit':total['draft_amount'],'complete':total['complete'],'rows':rows,
        'reconciliation':report.get('readiness',{}).get('reconciliation'),
        'href':'/finance/pnl?month='+report['month'],
        'note':'Результат P&L включает ручные корректировки, начисленные налоги и прочие подтверждённые статьи. Оплата налогов показана отдельно и не заменяет начисление.'}


def closed_snapshot(db,user,since,until):
    if not single_month(since,until):return None
    from sqlalchemy import select
    from ..pnl_models import PnlMonth
    book=db.scalar(select(PnlMonth).where(PnlMonth.tenant_id==user['tenant_id'],PnlMonth.month==since,PnlMonth.status=='closed'))
    if book is None:return None
    from . import pnl
    data=pnl.report(db,user,since.strftime('%Y-%m'))
    revenue=Decimal(next(item for item in data['totals'] if item['key']=='net_revenue')['amount'])
    rows=[]
    for row in data['rows']:
        if row['group']=='revenue' or not row.get('contributing',True):continue
        group={'goods':'goods','marketplace':'marketplace','promotion':'promotion','financing':'financial','tax':'tax'}.get(row['group'],
            'execution' if row['code'] in ('delivery','fulfillment') else 'team' if row['code']=='company_opex' else 'office')
        value=-Decimal(row['amount'])*row['sign']
        rows.append({'key':'pnl:'+row['code'],'group':group,'label':row['label'],'amount':money(value),
            'share':ratio(value*100,revenue),'per_unit':None,'source':'закрытый срез P&L','complete':True,'included':True})
    total=next(item for item in data['totals'] if item['key']=='net_profit')
    amount=total['amount'];groups=[]
    for key,label in {**GROUPS,'business':'Расходы бизнеса'}.items():
        selected=[row for row in rows if row['group'] not in {'marketplace','goods'}] if key=='business' else [row for row in rows if row['group']==key]
        if not selected:continue
        value=sum((Decimal(row['amount']) for row in selected),ZERO)
        groups.append({'key':key,'label':label,'amount':money(value),'share':ratio(value*100,revenue),'complete':True,'source':'закрытый срез P&L'})
    return {'since':str(since),'until':str(until),'rows':rows,'total':{'revenue':money(revenue),'units':None,
        'profit_net':amount,'profit_net_known':amount,'profit_net_share':ratio(Decimal(amount)*100,revenue),
        'profit_net_known_share':ratio(Decimal(amount)*100,revenue),'cost_coverage':None,
        'ads_source':'closed_snapshot','profit_basis':'closed_pnl_snapshot','tax_payments_reference':None},
        'quality':[],'groups':[{'key':key,'label':label} for key,label in GROUPS.items() if any(row['group']==key for row in rows)],
        'group_totals':groups,'payroll_access':data['payroll_access'],'partial':False,'pnl_bridge':pnl_bridge(data),'frozen':True}


def closed_period_snapshot(db,user,since,until):
    """A multi-month total must not silently replace a closed month with live facts."""
    if since.day!=1 or until.day!=monthrange(until.year,until.month)[1] or since.strftime('%Y-%m')==until.strftime('%Y-%m'):return None
    from sqlalchemy import select
    from ..pnl_models import PnlMonth
    closed=list(db.scalars(select(PnlMonth.month).where(PnlMonth.tenant_id==user['tenant_id'],PnlMonth.month>=since,
        PnlMonth.month<=until,PnlMonth.status=='closed').order_by(PnlMonth.month)))
    if not closed:return None
    parts=[];cursor=since
    while cursor<=until:
        end=cursor.replace(day=monthrange(cursor.year,cursor.month)[1])
        parts.append(snapshot(db,user,cursor,end));cursor=(end+timedelta(days=1)).replace(day=1)
    revenue=sum((Decimal(part['total']['revenue']) for part in parts),ZERO)
    rows={}
    for part in parts:
        for row in part['rows']:rows.setdefault(row['key'],[]).append(row)
    combined=[]
    for key,values in rows.items():
        value=sum((Decimal(row['amount']) for row in values),ZERO) if all(row['amount'] is not None for row in values) else None
        combined.append({**values[0],'amount':money(value) if value is not None else None,
            'share':ratio(value*100,revenue) if value is not None else None,'per_unit':None,
            'complete':all(row['complete'] for row in values),'source':'месячные начисления; закрытые месяцы — из срезов P&L'})
    def total(key):return money(sum((Decimal(part['total'][key]) for part in parts),ZERO)) if all(part['total'].get(key) is not None for part in parts) else None
    net,known=total('profit_net'),total('profit_net_known');groups=[]
    for key,label in {**GROUPS,'business':'Расходы бизнеса'}.items():
        selected=[row for row in combined if row['group'] not in {'marketplace','goods','unclassified'} and row.get('included',True)] if key=='business' else [row for row in combined if row['group']==key]
        if not selected:continue
        value=sum((Decimal(row['amount']) for row in selected),ZERO) if all(row['amount'] is not None for row in selected) else None
        groups.append({'key':key,'label':label,'amount':money(value) if value is not None else None,
            'share':ratio(value*100,revenue) if value is not None else None,'complete':all(row['complete'] for row in selected),
            'source':'месячные начисления и закрытые срезы P&L'})
    return {'since':str(since),'until':str(until),'rows':combined,'group_totals':groups,
        'total':{'revenue':money(revenue),'units':sum(part['total']['units'] for part in parts) if all(part['total']['units'] is not None for part in parts) else None,
            'profit_net':net,'profit_net_known':known,'profit_net_share':ratio(Decimal(net)*100,revenue) if net is not None else None,
            'profit_net_known_share':ratio(Decimal(known)*100,revenue) if known is not None else None,'cost_coverage':None,
            'ads_source':'monthly_sources','profit_basis':'monthly_sources_with_closed_snapshots','tax_payments_reference':None},
        'quality':[{**item,'key':part['since'][:7]+':'+item['key']} for part in parts for item in part['quality']],
        'groups':[{'key':key,'label':label} for key,label in GROUPS.items() if any(row['group']==key for row in combined)],
        'payroll_access':all(part['payroll_access'] for part in parts),'partial':False,'closed_months':[str(month)[:7] for month in closed]}


def snapshot(db, user, since, until):
    combined=closed_period_snapshot(db,user,since,until)
    if combined is not None:return combined
    frozen=closed_snapshot(db,user,since,until)
    if frozen is not None:return frozen
    finance = money_v2.finance(db, user, since, until)
    t, rows = finance['total'], []
    revenue = Decimal(t['revenue'])
    quantities = [p['units'] for p in finance['products'] if not p.get('shared')]
    units = sum(quantities) if all(value is not None for value in quantities) else None
    payroll = cash_ledger.can_payroll(db, user)
    business=projection(db,user['tenant_id'],since,until,hide_payroll=not payroll)
    accrual=business['summary'];categories=business['categories']
    ledger_known = bool(categories)
    compatible = accrual['compatible_window']

    def add(key, group, label, value, source, complete=True, **extra):
        value = Decimal(value) if value is not None else None
        rows.append({'key': key, 'group': group, 'label': label,
                     'amount': money(value) if value is not None else None,
                     'share': ratio(value*100, revenue) if value is not None else None,
                     'per_unit': ratio(value, Decimal(units)) if value is not None and units is not None else None,
                     'source': source, 'complete': complete and value is not None, **extra})

    for key, label in money_v2.GROUPS.items():
        if key == 'ads': continue
        if key == 'wb_estimate' and not any(p['provider']=='wb' and p.get('estimate') for p in finance['providers']): continue
        by_provider = {}
        value = ZERO
        for p in finance['providers']:
            line = sum((Decimal(l['amount']) for l in p['lines'] if l['key'] == key), ZERO)
            estimated = bool(p['provider']=='wb' and p.get('estimate'))
            known = p['complete'] and not estimated and not any(u['key']==key for u in p.get('unknown',[]))
            part = by_provider.setdefault(p['provider'], {'provider':p['provider'], 'amount':ZERO, 'revenue':ZERO, 'units':0, 'complete':True, 'estimate':False})
            part['amount'] -= line; part['revenue'] += Decimal(p['revenue']); part['units'] = add_known(part['units'], p['units'])
            part['complete'] = part['complete'] and known; part['estimate'] = part['estimate'] or estimated
            value -= line
        providers = [{**p, 'amount':money(p['amount']), 'revenue':money(p['revenue']),
                      'share':ratio(p['amount']*100,p['revenue']), 'per_unit':ratio(p['amount'],Decimal(p['units'])) if p['units'] is not None else None} for p in by_provider.values()]
        # A missing report must not silently certify a zero commission.
        complete = bool(providers) and all(p['complete'] for p in providers) and key != 'wb_estimate'
        sources = sorted({'отчёты Яндекс Маркета' if p['provider'] == 'ym' else 'оценка WB' if p.get('estimate') else 'отчёт WB' if p['provider'] == 'wb' else 'отчёт Ozon' for p in finance['providers']})
        add(key, 'marketplace', label, value, ', '.join(sources), complete,
            providers=providers, estimate=key == 'wb_estimate' and any(p['estimate'] for p in providers),
            href='/finance/wb' if key == 'wb_estimate' else None)
    add('cogs', 'goods', 'Начисленная себестоимость', t['cogs'] if any(p['cogs'] is not None for p in finance['products']) or not t['cost_missing_count'] else None, 'себестоимость продаж',
        t['cost_missing_count']==0 and bool(finance['providers']) and all(p['complete'] for p in finance['providers']),coverage=t['cost_coverage'])
    add('ads_marketplace', 'promotion', 'Реклама площадок', t['marketplace_ads'] if t['ads_source'] != 'bank' else ZERO,
        'отчёты площадок', all(not any(u['key'] == 'ads' for u in p['unknown']) and p['complete'] for p in finance['providers']),
        included=t['ads_source'] != 'bank')
    approved_ads=business['approved_advertising']
    bank_ads=Decimal(categories.get('ads','0'))-approved_ads
    add('ads_bank','promotion','Реклама бизнеса: журнал и согласованные начисления',
        bank_ads+approved_ads if t['ads_source'] in ('bank','both') else approved_ads,
        'начисления бизнеса',ledger_known and (t['ads_source']!='unresolved' or bool(approved_ads)) and compatible,
        included=t['ads_source'] in ('bank','both') or bool(approved_ads))
    private = ZERO
    for code, (label, kind, _) in CATEGORIES.items():
        if kind not in {'opex','salary','financial_expense'} or code=='ads':continue
        value = Decimal(categories.get(code, '0'))
        if not payroll and (code in OFFICE or code == 'salary'):
            private += value
            continue
        group = 'execution' if code in {'fulfillment', 'delivery'} else 'team' if kind == 'salary' else 'tax' if kind == 'tax' else 'financial' if kind == 'financial_expense' else 'office'
        add(code if code in {'salary', 'tax', 'interest'} else 'ledger_'+code, group, label,
            value if ledger_known else None, 'журнал', ledger_known and compatible)
    # Custom categories remain visible, folded into the private aggregate for
    # actors without payroll access. Never expose names from private rows.
    custom = sum((Decimal(v) for k, v in categories.items() if k not in CATEGORIES
                  and (k != '_private_ads' or t['ads_source'] in ('bank','both'))), ZERO)
    if payroll:
        add('ledger_other', 'office', 'Прочие операционные', custom if ledger_known else None, 'журнал', ledger_known and compatible)
    else:
        add('team_other', 'team', 'Команда и прочие операционные', private+custom if ledger_known else None,
            'журнал', ledger_known and compatible)
    unresolved = accrual['unresolved_out']
    add('unclassified', 'unclassified', 'Не разнесено', unresolved['amount'] if ledger_known or unresolved['count'] else None,
        'журнал', ledger_known and not unresolved['count'], count=unresolved['count'], review_count=accrual['review_count'],
        href=f'/finance/expenses?tab=review&from={since}&to={until}',included=False)
    quality = list(finance['gaps'])
    if not ledger_known:
        quality.append({'key': 'ledger', 'title': 'Расходы бизнеса не внесены', 'href': '/finance/expenses'})
    if not compatible:
        quality.append({'key': 'partial_accrual', 'title': 'Расходы за месяцы сопоставлены с частью дней', 'estimate': accrual['opex_prorated']})
    # Retain exact equality for complete data. Known-product profit must not
    # count payouts of products whose cost is still unknown as free profit.
    # A product without cost leaves the known result whole: its revenue and its own deductions.
    uncosted = sum((Decimal(p['revenue'])+Decimal(p['fees'] or 0) for p in finance['products'] if not p.get('shared') and p['cogs'] is None), ZERO)
    known = (revenue-uncosted-sum((Decimal(r['amount']) for r in rows if r['amount'] is not None and r.get('included',True)), ZERO)
             if ledger_known and compatible and any(p['cogs'] is not None for p in finance['products']) else None)
    net = revenue-sum((Decimal(r['amount']) for r in rows if r['amount'] is not None and r.get('included',True)), ZERO) if not quality else None
    total = {'revenue': money(revenue), 'units': units, 'profit_net': money(net) if net is not None else None,
             'profit_net_known': money(known) if known is not None else None,
             'cost_coverage': t['cost_coverage'], 'ads_source': t['ads_source'],'profit_basis':'source_accruals_before_pnl_adjustments',
             'tax_payments_reference':accrual['tax_payments']}
    total['profit_net_share'] = ratio(net*100, revenue) if net is not None else None
    total['profit_net_known_share'] = ratio(known*100, revenue) if known is not None else None
    group_totals = []
    for key, label in {**GROUPS, 'business': 'Расходы бизнеса'}.items():
        selected = [r for r in rows if (r['group'] not in {'marketplace','goods','unclassified'} and r.get('included',True) if key=='business' else r['group']==key)]
        if not selected: continue
        value = sum((Decimal(r['amount']) for r in selected), ZERO) if selected and all(r['amount'] is not None for r in selected) else None
        group_totals.append({'key': key, 'label': label, 'amount': money(value) if value is not None else None,
                             'share': ratio(value*100, revenue) if value is not None else None,
                             'complete': bool(selected) and all(r['complete'] for r in selected if r.get('included', True)),
                             'source': ', '.join(sorted({r['source'] for r in selected}))})
    return {'since': str(since), 'until': str(until), 'rows': rows, 'total': total,
            'quality': quality, 'groups': [{'key': k, 'label': v} for k, v in GROUPS.items() if any(r['group'] == k for r in rows)],
            'group_totals': group_totals,
            'payroll_access': payroll, 'partial': since.day != 1 or until.day != monthrange(until.year, until.month)[1]}


def report(db, user, since, until, months=None):
    result = snapshot(db, user, since, until)
    earlier = snapshot(db, user, *money_v2.previous(since, until))
    previous = {r['key']: r for r in earlier['rows']}
    for row in result['rows']:
        row['previous_share'] = previous.get(row['key'], {}).get('share')
        old_providers = {p['provider']:p for p in previous.get(row['key'], {}).get('providers', [])}
        for p in row.get('providers', []):
            p['previous_share'] = old_providers.get(p['provider'], {}).get('share')
    old_groups = {r['key']: r for r in earlier['group_totals']}
    for group in result['group_totals']:
        group['previous_share'] = old_groups.get(group['key'], {}).get('share')
    result['previous'] = {'since': earlier['since'], 'until': earlier['until'], 'total': earlier['total']}
    if months:
        matrix = []
        month = until.replace(day=1)
        for _ in range(months):
            end = min(until, month.replace(day=monthrange(month.year, month.month)[1]))
            item = snapshot(db, user, month, end)
            matrix.append({'since': item['since'], 'until': item['until'], 'partial': item['partial'],
                           'rows': item['rows'], 'total': item['total'], 'quality': item['quality']})
            month = (month-timedelta(days=1)).replace(day=1)
        result['months'] = list(reversed(matrix))
    if single_month(since,until) and 'pnl_bridge' not in result:
        from . import pnl
        result['pnl_bridge']=pnl_bridge(pnl.report(db,user,since.strftime('%Y-%m')))
    return result
