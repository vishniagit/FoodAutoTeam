"""Read projections in exact cents over money_v2; no independent accounting."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone, date
from decimal import Decimal
from io import BytesIO

from fastapi import HTTPException

from . import money_v2, pnl, wb_finance_v2, calculation_center, platform_finance

MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
MONEY_FORMAT = '# ##0,00" ₽"'


def plan_fact(db, user, month):
    calculation_center.whole_workspace(user)
    report = platform_finance.source_month(db, user, month)
    for row in report['rows']:
        fact, plan = row['amount'], row['plan']
        delta = Decimal(fact)-Decimal(plan) if fact is not None and plan is not None else None
        row['plan_difference'] = pnl.money(delta)
        row['plan_difference_pct'] = pnl.money(delta/abs(Decimal(plan))*100) if delta is not None and Decimal(plan) else None
        row['favorable'] = delta * row['sign'] >= 0 if delta is not None else None
    for row in report['totals']:
        fact, plan = row['amount'] if row['amount'] is not None else row['draft_amount'] if row['known_count'] else None, row.get('plan')
        delta = Decimal(fact)-Decimal(plan) if fact is not None and plan is not None else None
        row.update(display_amount=fact,plan_difference=pnl.money(delta), favorable=delta >= 0 if delta is not None else None)
    report['tax_suggestion'] = tax_suggestion(report)
    return report


def tax_suggestion(report):
    """Arithmetic on explicitly configured rates; never books a tax automatically."""
    settings = report['settings']
    regime = settings['tax_regime'].casefold().replace('ё', 'е')
    totals = {row['key']: row for row in report['totals']}
    profit_basis = 'расход' in regime
    supported = 'усн' in regime
    basis = totals['before_tax' if profit_basis else 'net_revenue']
    rate = settings.get('tax_rate')
    effective = settings.get('tax_effective_from')
    reason = None
    if not supported: reason = 'Для этого режима нет шаблона расчёта; сумму указывает бухгалтер'
    elif rate is None: reason = 'Ставка налога не задана'
    elif effective and str(effective) > report['since']: reason = 'Настройки действуют не весь выбранный месяц'
    elif basis['amount'] is None: reason = 'База налога не подтверждена'
    amount = max(Decimal(basis['amount']), Decimal(0))*Decimal(str(rate))/100 if reason is None else None
    return {'amount': pnl.money(amount), 'reason': reason, 'basis': basis['label'], 'rate': str(rate) if rate is not None else None,
            'source_note': 'Расчёт по настройкам режима; бухгалтер проверяет базу, льготы, минимальный налог и авансы',
            'vat_amount':pnl.money(Decimal(totals['net_revenue']['amount'])*Decimal(str(settings['vat_rate']))/(100+Decimal(str(settings['vat_rate']))))
                if settings['vat_status']=='payer' and settings.get('vat_rate') is not None and totals['net_revenue']['amount'] is not None and (not effective or str(effective)<=report['since']) else None,
            'requires_confirmation': True}


def plan_fact_period(db, user, month, mode):
    start, end = pnl.month_dates(month)
    first = start.replace(month=((start.month-1)//3)*3+1 if mode == 'quarter' else 1)
    if mode=='quarter':
        from calendar import monthrange
        last_month=first.month+2
        end=end.replace(month=last_month,day=monthrange(end.year,last_month)[1])
    data = pnl.period(db, user, first.strftime('%Y-%m'), end.strftime('%Y-%m'))
    return data


def supplier_aging(db, user):
    from . import supplier_payments_v2
    from .marketplace_reports import today
    result = []
    buckets = {code: Decimal(0) for code in ('current', '1_30', '31_60', '61_90', '91_plus', 'unknown')}
    offset = 0
    order_count=0
    while True:
        page = supplier_payments_v2.listing(db,user,offset=offset,limit=100)
        order_count+=len(page['items'])
        for item in page['items']:
            if item['state'] in ('paid','cancelled'):continue
            stages = item['plan']['stages'] if item['plan'] and item['state']=='ready' else []
            if not stages:
                buckets['unknown'] += Decimal(item['remaining'])
            for stage in stages:
                left = Decimal(stage['remaining'])
                overdue = max(0, (today()-date.fromisoformat(stage['due_on'])).days)
                code = 'current' if not overdue else '1_30' if overdue<=30 else '31_60' if overdue<=60 else '61_90' if overdue<=90 else '91_plus'
                buckets[code] += left
                if left:result.append({'supplier':item['supplier'],'order_id':item['order_id'],'due_on':stage['due_on'],
                                       'days_overdue':overdue,'remaining':pnl.money(left),'bucket':code})
        if not page['pagination']['has_more']:break
        offset += 100
    return {'items':result,'buckets':{k:pnl.money(v) for k,v in buckets.items()},'as_of':str(today()),
            'order_count':order_count,'reason':None if order_count else 'Нет заказов поставщикам для расчёта задолженности',
            'unknown_reason':'Остатки заказов без подтверждённого графика; срок долга неизвестен'}


def fees(db, user, month, provider, q='', category=''):
    q = q.strip()
    calculation_center.whole_workspace(user)
    since, until = pnl.month_dates(month)
    if category and category not in money_v2.GROUPS:
        raise HTTPException(422, 'Неизвестный вид удержания')
    data = money_v2.finance(db, user, since, until, provider=provider)
    providers = data['providers']
    complete = bool(providers) and all(p['complete'] and not p['estimate'] and not p['unknown'] for p in providers)
    known = complete or any(p['lines'] for p in providers)
    groups = defaultdict(Decimal)
    for account in providers:
        for line in account['lines']:
            groups[line['key']] -= Decimal(line['amount'])
    lines = [{'code': code, 'label': label, 'amount': pnl.money(groups[code]) if known else None}
             for code, label in money_v2.GROUPS.items() if not category or category == code]
    rows = []
    for item in data['products']:
        if q.casefold() not in (item['code'] + ' ' + item['name']).casefold():
            continue
        for code, amount in item.get('expense_groups', {}).items():
            if category and category != code:
                continue
            rows.append({'id': item['id'], 'code': item['code'], 'name': item['name'], 'kind': code,
                         'label': money_v2.GROUPS.get(code, code), 'amount': pnl.money(Decimal(amount)),
                         'shared': bool(item.get('shared'))})
    report = platform_finance.source_month(db, user, month)
    cost_row = next(r for r in report['rows'] if r['code'] == 'marketplace_costs')
    channel_rows = report['channels']['rows']
    cost_channel = next((r for r in channel_rows if r['code'] == 'marketplace_costs'), {'values': {}})
    account_ids = {p['account_id'] for p in providers}
    channel_values = [v for key, v in cost_channel['values'].items() if key in account_ids]
    channel_total = sum((Decimal(v) for v in channel_values if v is not None), Decimal(0)) if channel_values and all(v is not None for v in channel_values) else None
    amount = sum((value for key, value in groups.items() if key not in ('ads', 'compensation')), Decimal(0)) if known else None
    return {'month': month, 'provider': provider, 'since': str(since), 'until': str(until), 'complete': complete,
            'reason': None if complete else 'Нет данных за все дни: суммы предварительные' if known else 'Нет загруженного финансового отчёта',
            'lines': lines, 'items': rows, 'total': pnl.money(sum((Decimal(r['amount']) for r in rows), Decimal(0))) if known else None,
            'marketplace_costs': pnl.money(amount), 'pnl_channel_amount': pnl.money(channel_total),
            'difference': pnl.money(amount-channel_total) if amount is not None and channel_total is not None else None,
            'pnl_month_amount': cost_row['amount'], 'pnl_auto_amount': cost_row['auto']['amount'],
            'categories': [{'value': code, 'label': label} for code, label in money_v2.GROUPS.items()]}


def filter_fees(data, q='', category=''):
    if category and category not in money_v2.GROUPS:
        raise HTTPException(422, 'Неизвестный вид удержания')
    result = deepcopy(data)
    result['items'] = [row for row in result['items'] if
                       q.strip().casefold() in (row['code']+' '+row['name']).casefold()
                       and (not category or row['kind'] == category)]
    result['lines'] = [row for row in result['lines'] if not category or row['code'] == category]
    result['total'] = pnl.money(sum((Decimal(row['amount']) for row in result['items']), Decimal(0))) if result['total'] is not None else None
    return result


def workbook(db, user, body):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    calculation_center.whole_workspace(user)
    since, until = pnl.month_dates(body.month)
    if body.kind == 'fees':
        data = fees(db, user, body.month, body.provider, body.q, body.category)
        rows = data['items']
        columns = [('code', 'SKU'), ('name', 'Товар'), ('label', 'Вид удержания'), ('amount', 'Сумма, ₽')]
        totals = data['lines']
        complete, reason = data['complete'], data['reason']
    else:
        if body.provider != 'wb':
            raise HTTPException(422, 'Детализация отчётов доступна для WB')
        if body.category and body.category not in wb_finance_v2.GROUPS:
            raise HTTPException(422, 'Неизвестный вид операции WB')
        data, operations = wb_finance_v2.report_data(db, user, since, until, body.report, 'RUB', body.account_id, operations=body.kind == 'operations')
        since, until = date.fromisoformat(data['since']), date.fromisoformat(data['until'])
        # Use the core journal's own filters, including operation-name search.
        if body.kind == 'operations':
            rows = [r for r in operations if (not body.category or Decimal(r['components'].get(body.category, '0'))) and
                    (not body.q or body.q.casefold() in ' '.join(str(r.get(k) or '') for k in ('code', 'name', 'operation', 'external_sku', 'id')).casefold())]
        else:
            rows = [({**r, **r['total']} if body.kind == 'reports' else r) for r in data[body.kind]
                    if not body.q or body.q.casefold() in (r['id']+' '+r['account'] if body.kind == 'reports' else r['name']+' '+r['code']).casefold()]
        columns = [('code', 'SKU'), ('name', 'Товар'), ('day', 'Дата'), ('id', 'Отчёт / операция'), ('revenue', 'Выручка, ₽'), ('payout', 'К выплате, ₽')]
        totals = data['lines']
        complete, reason = data['ready'], '; '.join(data['quality']) or 'Нет полного финансового отчёта'
    book = Workbook()
    sheet = book.active
    sheet.title = 'Финансы'
    sheet.append([title for _, title in columns])
    money_keys = {'amount', 'revenue', 'payout'}
    for row in rows:
        sheet.append([Decimal(str(row[key])) if key in money_keys and row.get(key) is not None else
                      date.fromisoformat(str(row[key])[:10]) if key == 'day' and row.get(key) else row.get(key) for key, _ in columns])
    for index, (key, _) in enumerate(columns, 1):
        if key in money_keys:
            for cells in sheet.iter_rows(min_row=2, min_col=index, max_col=index):
                cells[0].number_format = MONEY_FORMAT
        if key == 'day':
            for cells in sheet.iter_rows(min_row=2, min_col=index, max_col=index):
                cells[0].number_format = 'DD.MM.YYYY'
    summary = book.create_sheet('Итоги')
    summary.append(['Статья', 'Сумма, ₽'])
    for row in totals:
        summary.append([row.get('label'), Decimal(str(row['amount'])) if row.get('amount') is not None else None])
        summary.cell(summary.max_row, 2).number_format = MONEY_FORMAT
    conditions = book.create_sheet('Условия выгрузки')
    for key, value in [('Период с', since), ('Период по', until), ('Площадка', body.provider), ('Вид', body.kind),
                       ('Поиск', body.q), ('Вид удержания', body.category), ('Отчёт', body.report), ('Кабинет', body.account_id),
                       ('Время UTC', datetime.now(timezone.utc).isoformat()), ('Автор', user['id']),
                       ('Полные данные', 'Да' if complete else 'Нет'), ('Причина', None if complete else reason)]:
        conditions.append([key, value])
    for page in book:
        page.freeze_panes = 'A2'
        for cell in page[1]:
            cell.font = Font(bold=True)
        for row in page:
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = 's'  # Imported labels must never become formulas.
                elif isinstance(cell.value, date):
                    cell.number_format = 'DD.MM.YYYY'
    output = BytesIO()
    book.save(output)
    return output.getvalue()
