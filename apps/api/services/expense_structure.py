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

ZERO = Decimal(0)
OFFICE = {'services', 'subscriptions', 'administration', 'design', 'rent', 'bank'}
GROUPS = {'marketplace': 'Площадки', 'goods': 'Товар', 'promotion': 'Продвижение',
          'execution': 'Исполнение', 'team': 'Команда', 'office': 'Офис и сервисы',
          'tax': 'Налоги', 'financial': 'Финансовые', 'unclassified': 'Не разнесено'}


def ratio(value, denominator):
    return str((value/denominator).quantize(Decimal('.000001'))) if denominator > 0 else None


def snapshot(db, user, since, until):
    finance = money_v2.finance(db, user, since, until)
    t, rows = finance['total'], []
    revenue = Decimal(t['revenue'])
    units = sum(p['units'] for p in finance['products'] if not p.get('shared'))
    accrual = cash_ledger.accrual_totals(db, user['tenant_id'], since, until)
    payroll = cash_ledger.can_payroll(db, user)
    categories = cash_ledger.accrual_by_category(db, user['tenant_id'], since, until, hide_payroll=not payroll)
    ledger_known = bool(categories)
    compatible = accrual['compatible_window']

    def add(key, group, label, value, source, complete=True, **extra):
        value = Decimal(value) if value is not None else None
        rows.append({'key': key, 'group': group, 'label': label,
                     'amount': money(value) if value is not None else None,
                     'share': ratio(value*100, revenue) if value is not None else None,
                     'per_unit': ratio(value, Decimal(units)) if value is not None else None,
                     'source': source, 'complete': complete and value is not None, **extra})

    for key, label in money_v2.GROUPS.items():
        if key == 'ads': continue
        if key == 'wb_estimate' and not any(p.get('estimate') for p in finance['providers']): continue
        by_provider = {}
        value = ZERO
        for p in finance['providers']:
            line = sum((Decimal(l['amount']) for l in p['lines'] if l['key'] == key), ZERO)
            estimated = bool(p.get('estimate'))
            known = p['complete'] and not estimated
            part = by_provider.setdefault(p['provider'], {'provider':p['provider'], 'amount':ZERO, 'revenue':ZERO, 'units':0, 'complete':True, 'estimate':False})
            part['amount'] -= line; part['revenue'] += Decimal(p['revenue']); part['units'] += p['units']
            part['complete'] = part['complete'] and known; part['estimate'] = part['estimate'] or estimated
            value -= line
        providers = [{**p, 'amount':money(p['amount']), 'revenue':money(p['revenue']),
                      'share':ratio(p['amount']*100,p['revenue']), 'per_unit':ratio(p['amount'],Decimal(p['units']))} for p in by_provider.values()]
        # A missing report must not silently certify a zero commission.
        complete = bool(providers) and all(p['complete'] for p in providers) and key != 'wb_estimate'
        sources = sorted({'отчёты Яндекс Маркета' if p['provider'] == 'ym' else 'оценка WB' if p.get('estimate') else 'отчёт WB' if p['provider'] == 'wb' else 'отчёт Ozon' for p in finance['providers']})
        add(key, 'marketplace', label, value, ', '.join(sources), complete,
            providers=providers, estimate=key == 'wb_estimate' and any(p['estimate'] for p in providers),
            href='/finance/wb' if key == 'wb_estimate' else None)
    add('cogs', 'goods', 'Начисленная себестоимость', t['cogs'] if any(p['cogs'] is not None for p in finance['products']) or not t['cost_missing_count'] else None, 'себестоимость продаж',
        t['profit'] is not None, coverage=t['cost_coverage'])
    add('ads_marketplace', 'promotion', 'Реклама площадок', t['marketplace_ads'] if t['ads_source'] != 'bank' else ZERO,
        'отчёты площадок', all(not any(u['key'] == 'ads' for u in p['unknown']) and p['complete'] for p in finance['providers']),
        included=t['ads_source'] != 'bank')
    add('ads_bank', 'promotion', 'Реклама из выписки', categories.get('ads', '0') if t['ads_source'] == 'bank' else ZERO,
        'выписка', ledger_known and t['ads_source'] != 'unresolved' and compatible,
        included=t['ads_source'] == 'bank')
    private = ZERO
    for code, (label, kind, _) in CATEGORIES.items():
        if kind not in {'opex', 'salary', 'tax', 'financial_expense'} or code == 'ads': continue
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
                  and (k != '_private_ads' or t['ads_source'] == 'bank')), ZERO)
    if payroll:
        add('ledger_other', 'office', 'Прочие операционные', custom if ledger_known else None, 'журнал', ledger_known and compatible)
    else:
        add('team_other', 'team', 'Команда и прочие операционные', private+custom if ledger_known else None,
            'журнал', ledger_known and compatible)
    unresolved = accrual['unresolved_out']
    add('unclassified', 'unclassified', 'Не разнесено', unresolved['amount'] if ledger_known or unresolved['count'] else None,
        'журнал', ledger_known and not unresolved['count'], count=unresolved['count'], review_count=accrual['review_count'],
        href=f'/finance/expenses?tab=review&from={since}&to={until}')
    quality = list(finance['gaps'])
    if not ledger_known:
        quality.append({'key': 'ledger', 'title': 'Расходы бизнеса не внесены', 'href': '/finance/expenses'})
    if not compatible:
        quality.append({'key': 'partial_accrual', 'title': 'Расходы за месяцы сопоставлены с частью дней', 'estimate': accrual['opex_prorated']})
    # Retain exact equality for complete data. Known-product profit must not
    # count payouts of products whose cost is still unknown as free profit.
    known = (Decimal(t['profit_known'])+Decimal(t['ads_adjustment'])-Decimal(accrual['opex'])
             -Decimal(accrual['financial_expense'])-Decimal(unresolved['amount'])) if ledger_known and compatible and any(p['cogs'] is not None for p in finance['products']) else None
    net = revenue-sum((Decimal(r['amount']) for r in rows if r['amount'] is not None), ZERO) if not quality else None
    total = {'revenue': money(revenue), 'units': units, 'profit_net': money(net) if net is not None else None,
             'profit_net_known': money(known) if known is not None else None,
             'cost_coverage': t['cost_coverage'], 'ads_source': t['ads_source']}
    total['profit_net_share'] = ratio(net*100, revenue) if net is not None else None
    total['profit_net_known_share'] = ratio(known*100, revenue) if known is not None else None
    group_totals = []
    for key, label in {**GROUPS, 'business': 'Расходы бизнеса'}.items():
        selected = [r for r in rows if (r['group'] not in {'marketplace', 'goods'} if key == 'business' else r['group'] == key)]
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
    return result
