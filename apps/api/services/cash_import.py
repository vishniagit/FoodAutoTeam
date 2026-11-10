"""Pure bank reader. Source text stays in private storage, never diagnostics/logs."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json
import re
from zoneinfo import ZoneInfo
from .calculation_import import read_file, read_linked_file, semantic_errors

KINDS = {'opex', 'salary', 'tax', 'cogs_payment', 'transfer', 'financing', 'financial_expense', 'marketplace_income', 'other_income', 'unclassified'}
CATEGORIES = {
    'production': ('Производство и сырьё', 'cogs_payment', ['производство', 'произодство', 'закуп продуктов']),
    'income': ('Поступления', 'marketplace_income', ['поступления', 'поступление']),
    'ads': ('Реклама', 'opex', ['реклама']),
    'services': ('Услуги', 'opex', ['услуги']),
    'fulfillment': ('Фулфилмент', 'opex', ['фф']),
    'delivery': ('Логистика до склада', 'opex', ['логистика']),
    'tax': ('Налоги', 'tax', ['налоги']),
    'salary': ('Зарплата', 'salary', ['зп', 'зп команда 2', 'зарплата']),
    'transfer': ('Между счетами', 'transfer', ['перевод между счетами', 'перевод']),
    'administration': ('Администрирование', 'opex', ['бухгалтерия', 'юрист', 'финансист']),
    'bank': ('Обслуживание банка', 'opex', ['комиссия', 'т-банк обслуживание', 'тбанк', 'банк', 'альфа банк']),
    'design': ('Дизайн', 'opex', ['дизайн']),
    'rent': ('Аренда', 'opex', ['аренда']),
    'interest': ('Проценты и комиссии кредита', 'financial_expense', ['кредит проценты', 'комиссия % по кредиту', 'комиссия за неисп лимит', 'комиссия вб кредит']),
    'financing': ('Кредиты и займы', 'financing', ['кредит', 'кредит поступление', 'овернайт', 'займ учредителей', 'взнос учредителей', 'займы']),
    'wholesale': ('Оптовая выручка', 'other_income', ['продажа опт', 'опт']),
    'subscriptions': ('Подписки', 'opex', ['подписки']),
}


def normalize(text):
    return ' '.join(str(text or '').casefold().replace('ё', 'е').split())


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(',', ':')).encode()).hexdigest()


def classify(label):
    label = normalize(label)
    for code, (name, kind, aliases) in CATEGORIES.items():
        # The fill-in template names rows by the application's own article titles.
        if label in aliases or label == normalize(name): return code, kind
    return '', 'unclassified'


# A plan sheet names rows freely ("ЗП гд", "фф общий", "про-во ... батончики").
# Ordered: the first matching prefix wins, so specific prefixes come first.
PLAN_PREFIXES = [('зп', 'salary'), ('зарплат', 'salary'), ('фф', 'fulfillment'), ('фулфилмент', 'fulfillment'),
                 ('реклама', 'ads'), ('% по кредит', 'interest'), ('проценты по кредит', 'interest'),
                 ('комиссия банк', 'bank'), ('банк обслуживание', 'bank'), ('обслуживание банк', 'bank'),
                 ('пр-во', 'production'), ('про-во', 'production'), ('производств', 'production'),
                 ('логистика', 'delivery'), ('бухгалтер', 'administration'), ('юрист', 'administration')]
# The expense block ends here; rows below are sales, balances and investor notes.
PLAN_END = ('общие затраты', 'общие продажи', 'итого затрат', 'всего затрат', 'итого расход', 'всего расход')
# Report rows that are never a payment, wherever they appear.
PLAN_NOT_PAYMENT = ('продаж', 'выручк', 'поступлен', 'остат', 'осток', 'доля ', 'план/факт', 'баланс', 'разрыв')
PLAN_MARKERS = ('прогноз', 'план', 'forecast', 'plan')


def classify_plan(label):
    code, kind = classify(label)
    if code: return code, kind
    label = normalize(label)
    for prefix, code in PLAN_PREFIXES:
        if label.startswith(prefix): return code, CATEGORIES[code][1]
    return '', 'unclassified'


def serial_date(value):
    if isinstance(value, date): return value.date() if isinstance(value, datetime) else value
    text = str(value or '').strip()
    for fmt in ('%Y-%m-%d', '%d.%m.%Y', '%d/%m/%Y', '%d.%m.%y'):
        try: return datetime.strptime(text[:10], fmt).date()
        except ValueError: pass
    try:
        number = Decimal(text)
        if number.is_finite() and 36526 <= number <= 73415:
            return date(1899, 12, 30) + timedelta(days=int(number))
    except InvalidOperation: pass
    raise ValueError('Неверная дата платежа')


def statement_date(value, period):
    """A hand-typed payment day: "16.09,2026", a mistyped year or no year at all.

    Returns (day, issue_code | None). Only separators differing is not an issue.
    A missing or contradicting year is taken from the row's accrual month (the
    nearest day within one month of it) and flagged for review; anything else
    stays an unreadable date.
    """
    try:
        stated=serial_date(value)
        distance=abs((stated.year-period.year)*12+stated.month-period.month) if period else 0
        return stated,'date_period_mismatch' if distance>1 else None
    except ValueError: pass
    match = re.fullmatch(r'(\d{1,2})\s*[.,/]\s*(\d{1,2})(?:\s*[.,/]\s*(\d{4}|\d{2}))?\.?', str(value or '').strip())
    if not match: raise ValueError('Неверная дата платежа')
    day, number, typed = int(match[1]), int(match[2]), match[3]
    def distance(item): return abs((item.year-period.year)*12+item.month-period.month)
    if typed:
        year = int(typed) + (2000 if len(typed) == 2 else 0)
        try: stated = date(year, number, day)
        except ValueError: raise ValueError('Неверная дата платежа') from None
        if period is None or distance(stated) <= 1: return stated, None
    if period is None: raise ValueError('Неверная дата платежа')
    candidates = []
    for year in (period.year-1, period.year, period.year+1):
        try: candidates.append(date(year, number, day))
        except ValueError: pass
    best = min(candidates, key=distance, default=None)
    if best is None or distance(best) > 1: raise ValueError('Неверная дата платежа')
    return best, 'date_year_corrected' if typed else 'date_year_inferred'


MONTHS = ['январ', 'феврал', 'март', 'апрел', 'май', 'июн', 'июл', 'август', 'сентябр', 'октябр', 'ноябр', 'декабр']


def month(value):
    try: return serial_date(value).replace(day=1)
    except ValueError: pass
    text = normalize(value)
    year = re.search(r'20\d{2}', text)
    for i, name in enumerate(MONTHS, 1):
        if text.startswith(name) and year: return date(int(year.group()), i, 1)
    raise ValueError('Не указан месяц начисления')


def money_cell(value, *, balance=False):
    if value is None or str(value).strip() in ('', '-', '—'): return None
    try:
        number = Decimal(str(value).replace('\u00a0', '').replace(' ', '').replace(',', '.'))
        if not number.is_finite() or abs(number) > Decimal('9999999999999999.99'):
            raise InvalidOperation()
        rounded = number.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        # Balances can carry cached formula tails. Payment amounts stay exact:
        # even a fractional kopeck requires review, never silent rounding.
        if not balance and number != rounded: raise InvalidOperation()
        return rounded
    except (InvalidOperation, ValueError): raise ValueError('Нечисловое значение в денежной колонке') from None


def cells(row):
    return {re.sub(r'\d', '', c['cell']): c.get('v') for c in row.get('cells', [])}


def bank_columns(header):
    """Recognize the multi-account statement by headings, never by filename."""
    result = []
    for col, label in header.items():
        text = normalize(label)
        if 'остаток' not in text: continue
        idx = column_index(col)
        if idx < 3: continue
        out, incoming, credit = [column_name(idx - n) for n in (3, 2, 1)]
        headings = ' '.join(normalize(header.get(c)) for c in (out, incoming, credit, col))
        name = 'ВБ банк' if 'вб' in headings else 'Оzon банк' if 'озон' in headings or 'ozon' in headings else 'Т-банк' if 'т-банк' in headings or 'т банк' in headings else None
        if not name: continue
        if not any(key in normalize(header.get(out)) for key in ('расход', 'выбыт')): continue
        result.append({'code': {'Т-банк': 't-bank', 'ВБ банк': 'wb-bank', 'Оzon банк': 'ozon-bank'}[name],
                       'name': name, 'out': out, 'in': incoming, 'credit': credit, 'balance': col})
    if not result: raise ValueError('Не распознаны заголовки счетов и денежных колонок')
    return result


def column_index(label):
    result = 0
    for c in label: result = result * 26 + ord(c) - 64
    return result - 1


def column_name(index):
    from .calculation_import import column_name as name
    return name(index)


def source_identity(document, sheet_name, row):
    values = cells(row)
    # Cached monetary values define the bank event. Calculation-source storage
    # preserves those values even when workbook formula metadata is unavailable.
    return {'document': document, 'sheet': sheet_name, 'line': row['r'],
            'hash': digest({'values': values})}


def plan_layout(sheet, *, strict=False):
    """Detect the article column independently of amount/month columns."""
    headers={normalize(value):column for row in sheet['rows'][:3] for column,value in cells(row).items()
             if normalize(value) in ('затраты','статья','статья расходов','наименование статьи')}
    candidates={column for column in headers.values() if column in ('A','B')}
    stops=[]
    for row in sheet['rows']:
        for column in ('A','B'):
            label=normalize(cells(row).get(column))
            if any(label.startswith(marker) for marker in PLAN_END):stops.append((row['r'],column,label))
    if not candidates:candidates={column for _,column,_ in stops}
    if len(candidates)>1:raise ValueError('Неоднозначная колонка статей плана')
    column=next(iter(candidates),'A')
    stop=next((line for line,col,_ in stops if col==column),None)
    if strict and (not candidates or stop is None):raise ValueError('Не распознаны заголовок и граница блока расходов плана')
    return {'article_column':column,'expense_stop_row':stop,'reader_version':'team-finance-v2'}


def statement_money(value, *, balance=False):
    # Without a cell number format a date such as "25.02" cannot safely be
    # distinguished from an amount. Leave this rare ambiguity for review.
    text = str(value or '').strip()
    if re.fullmatch(r'(?:0?[1-9]|[12]\d|3[01])\.(?:0[1-9]|1[0-2])', text):
        raise ValueError('Дата или неоднозначное значение в денежной колонке')
    return money_cell(value, balance=balance)


def monthly_subtotal(row, periods, sheet_name):
    """A vertical monthly SUM duplicates detail rows; annual totals do not."""
    for cell in row.get('cells', []):
        column = re.sub(r'\d', '', cell['cell'])
        if column not in periods: continue
        formula = str(cell.get('formula') or cell.get('f') or '')
        for expression in re.findall(r'\bSUM\s*\(([^()]*)\)', formula, re.I):
            # Cross-sheet sums may be the only available source of a payment
            # plan, so they are not an aggregate of this sheet's detail rows.
            referenced_sheets = re.findall(r"(?:'([^']+)'|([A-Za-zА-Яа-я_][A-Za-zА-Яа-я_0-9 ]*))!", expression)
            if any(normalize(quoted or plain) != normalize(sheet_name) for quoted, plain in referenced_sheets):
                continue
            clean = re.sub(r"(?:'[^']+'|[A-Za-zА-Яа-я_][A-Za-zА-Яа-я_0-9 ]*)!", '', expression)
            ranges = re.findall(r'\$?([A-Z]+)\$?(\d+)\s*:\s*\$?([A-Z]+)\$?(\d+)', clean, re.I)
            if any(first.upper() == column == last.upper() and (int(start) != row['r'] or int(end) != row['r'])
                   for first, start, last, end in ranges): return True
            references = re.findall(r'\$?([A-Z]+)\$?(\d+)', clean, re.I)
            vertical = {int(number) for name, number in references if name.upper() == column}
            if len(vertical) > 1 and any(number != row['r'] for number in vertical): return True
        # "=T32+T35+T36" adds rows of this sheet without SUM: also a subtotal.
        local = re.sub(r"(?:'[^']+'|[A-Za-zА-Яа-я_][A-Za-zА-Яа-я_0-9 ]*)!\$?[A-Z]+\$?\d+(?:\s*:\s*\$?[A-Z]+\$?\d+)?", '', formula)
        rows_added = {int(number) for name, number in re.findall(r'\$?([A-Z]+)\$?(\d+)', local) if name == column and int(number) != row['r']}
        if len(rows_added) > 1: return True
    return False


def next_month(value):
    return date(value.year + value.month // 12, value.month % 12 + 1, 1)


def plan_periods(header):
    """Resolve hand-typed month headers along the column order.

    A header is trusted when it continues the sequence (a gap of up to a year).
    A repeated month (a dragged "август 2028") is a duplicate, never a period;
    a wrong or missing year on the expected next month is corrected and flagged.
    Returns {column: (period | None, code | None)}.
    """
    result, previous = {}, None
    for column in sorted(header, key=column_index):
        value = header[column]; text = normalize(value)
        if column == 'A' or 'приоритет' in text: continue
        name = next((i for i, prefix in enumerate(MONTHS, 1) if text.startswith(prefix)), None)
        try: stated = month(value)
        except ValueError: stated = None
        if stated is None and name is None: continue  # annual totals and notes are not periods
        if previous is None:
            result[column] = (stated, None if stated else 'invalid_period')
            previous = stated or previous
            continue
        expected = next_month(previous)
        number = stated.month if stated else name
        if stated and 0 < (stated.year-previous.year)*12+stated.month-previous.month <= 12:
            result[column] = (stated, None); previous = stated
        elif number == expected.month:
            result[column] = (expected, 'year_corrected' if stated else 'year_inferred'); previous = expected
        elif number == previous.month:
            result[column] = (None, 'duplicate_period')
        else:
            result[column] = (None, 'suspicious_year' if stated else 'invalid_period')
    return result


def parse_monthly_plan(sheet, document, result, *, strict=False):
    rows = sheet['rows']
    if len(rows) < 2: return
    markers = cells(rows[0])
    layout=plan_layout(sheet,strict=strict)
    article_column=layout['article_column']
    resolved = plan_periods(cells(rows[1]))
    periods = {column: period for column, (period, _) in resolved.items()}
    marked = any(normalize(markers.get(column)) for column in periods)
    def posted(column):
        # Historical fact columns are reconciliation material. Posting them
        # as a forecast would duplicate actual bank operations. When the sheet
        # marks columns, only forecast columns are payment plans.
        marker = normalize(markers.get(column))
        return marker in PLAN_MARKERS if marked else marker not in ('факт', 'actual')
    skipped_columns = [{'column': column, 'code': code} for column, (period, code) in resolved.items()
                       if period is None and posted(column)]
    report = {'sheet': sheet['name'], 'rows': len(rows), 'posting': 'monthly_plan_only',
              'skipped_columns': skipped_columns, 'not_payment_rows': 0, 'rows_after_expenses': 0,**layout}
    result['reports'].append(report)
    section, finished = '', False
    first_operation=len(result['operations'])
    for row in rows[2:]:
        values = cells(row)
        raw_label=values.get(article_column)
        label = normalize(raw_label)
        if not label: continue
        if finished:
            report['rows_after_expenses'] += 1; continue
        if any(label.startswith(marker) for marker in PLAN_END):
            finished = True; continue
        formula_total = monthly_subtotal(row, periods, sheet['name'])
        if formula_total or any(word in label for word in ('итого', 'всего', 'общая сумма')):
            continue
        category, kind = classify_plan(label)
        inferred = False
        if not category and any(word in label for word in PLAN_NOT_PAYMENT):
            report['not_payment_rows'] += 1; continue
        if category: section = category if category == 'production' else ''
        elif section:
            # Rows under the production block are purchases of named products.
            category, kind, inferred = section, CATEGORIES[section][1], True
        base = source_identity(document, sheet['name'], row)
        row_problems = []
        for column, (period, code) in resolved.items():
            if not posted(column) or period is None: continue
            raw = values.get(column)
            try: amount = money_cell(raw)
            except ValueError:
                row_problems.append({'column': column, 'code': 'invalid_money'}); continue
            if amount is None or amount == 0: continue
            problems = [{'code': 'payment_day_unknown'}]
            if amount < 0:
                row_problems.append({'column': column, 'code': 'negative_movement'})
                continue
            if code: problems.append({'column': column, 'code': code})
            if inferred: problems.append({'code': 'category_from_section'})
            identity={**base,'account':'manual','column':column,'date_precision':'month'}
            source={**identity,'label':str(raw_label or ''),'purpose':'plan','reader_version':'team-finance-v2'}
            result['operations'].append({'paid_on': None, 'period': str(period), 'account': 'manual',
                'amount': str(amount), 'direction': 'out', 'category_code': category,
                'category': CATEGORIES[category][0] if category else 'Без статьи', 'kind': kind,
                'counterparty': '', 'note': '', 'planned': True, 'review': True,
                'source_key': digest(identity), 'source': source, 'issues': problems})
            row_problems.extend(problems)
        if row_problems: result['issues'].append({**base, 'account': 'manual', 'problems': row_problems})
    totals=[]
    stop=next((row for row in rows if row['r']==layout['expense_stop_row']),None)
    if stop and normalize(cells(stop).get(article_column)).startswith(('общие затраты','итого затрат','всего затрат','итого расход','всего расход')):
        control=cells(stop)
        for column,(period,_) in resolved.items():
            if not posted(column) or period is None:continue
            amount=sum((Decimal(operation['amount']) for operation in result['operations'][first_operation:]
                        if operation['source']['column']==column),Decimal(0))
            try:reported=money_cell(control.get(column),balance=True)
            except ValueError:reported=None
            difference=amount-reported if reported is not None else None
            totals.append({'period':str(period),'column':column,'calculated':str(amount),
                'reported':str(reported) if reported is not None else None,'difference':str(difference) if difference is not None else None,
                'complete':difference is not None and abs(difference)<=Decimal('.01')})
    report['control_totals']=totals


def parse_statement(book, document, as_of=None, profile=None):
    as_of = as_of or datetime.now(ZoneInfo('Europe/Moscow')).date()
    if profile not in (None,'auto','team_finance_v1'):raise ValueError('Неизвестный профиль финансового документа')
    result = {'operations': [], 'issues': [], 'balances': [], 'accounts': [], 'reports': [], 'pending_accounts': []}
    result.update(profile='team_finance_v1',profile_metadata={'reader_version':'team-finance-v2'},semantic_errors=semantic_errors(book))
    sheet_lookup={sheet['name']:sheet for sheet in book['sheets']}
    for error in result['semantic_errors']:
        sheet=sheet_lookup[error['sheet']];column=re.sub(r'\d','',error['cell']);line=int(re.sub(r'\D','',error['cell']))
        error.update(blocking=False,scope='auxiliary')
        if normalize(sheet['name']) in ('затраты факт','csv') and sheet['rows']:
            columns=bank_columns(cells(sheet['rows'][0]))
            if any(column in (account['out'],account['in'],account['credit']) for account in columns):error.update(blocking=True,scope='payment')
            elif any(column==account['balance'] for account in columns):error['scope']='balance'
        elif normalize(sheet['name'])=='план затрат':
            layout=plan_layout(sheet)
            if layout['expense_stop_row'] and 2<line<layout['expense_stop_row']:
                error.update(blocking=True,scope='expense_plan')
    for sheet in book['sheets']:
        sheet_name = sheet['name']
        if normalize(sheet_name) == 'ддс':
            result['reports'].append({'sheet': sheet_name, 'rows': len(sheet['rows']), 'posting': False})
            continue
        if normalize(sheet_name) == 'план затрат':
            parse_monthly_plan(sheet, document, result,strict=profile=='team_finance_v1')
            report=result['reports'][-1] if result['reports'] else {}
            result['profile_metadata'].update(plan_article_column=report.get('article_column'),expense_stop_row=report.get('expense_stop_row'))
            continue
        if normalize(sheet_name) not in ('затраты факт', 'csv'): continue
        if not sheet['rows']: continue
        columns = bank_columns(cells(sheet['rows'][0]))
        balances, current_month = {}, None
        recorded, uncertain, movement_seen = set(), set(), set()
        first_dates = {}
        # Only explicit payment dates may anchor an account. A month name is
        # never silently promoted to an exact bank payment date.
        candidate_period=None
        for candidate in sheet['rows'][1:]:
            values = cells(candidate)
            if values.get('A'):
                try:candidate_period=month(values['A'])
                except ValueError:candidate_period=None
            try: paid,date_issue = statement_date(values.get('E'),candidate_period)
            except ValueError: continue
            if date_issue:continue
            for account in columns:
                try: movement = any((statement_money(values.get(account[key])) or 0) != 0 for key in ('out', 'in', 'credit'))
                except ValueError: continue
                if movement:
                    code = account['code']
                    first_dates[code] = min(first_dates.get(code, paid), paid)
        for row in sheet['rows'][1:]:
            values = cells(row)
            base = source_identity(document, sheet_name, row)
            if values.get('A'):
                try: current_month = month(values['A'])
                except ValueError: current_month = None
            for account in columns:
                code = account['code']
                raw_amounts = [values.get(account[k]) for k in ('out', 'in', 'credit', 'balance')]
                if not any(v is not None and str(v).strip() for v in raw_amounts): continue
                problems, amounts = [], []
                for key, raw in zip(('out', 'in', 'credit', 'balance'), raw_amounts):
                    try: amounts.append(statement_money(raw, balance=key == 'balance'))
                    except ValueError:
                        amounts.append(None); problems.append({'column': account[key], 'code': 'invalid_money'})
                out, incoming, credit, observed = amounts
                if any(v is not None and v < 0 for v in (out, incoming, credit)):
                    problems.append({'code': 'negative_movement'})
                movements = [(key, value) for key, value in [('out', out), ('in', incoming), ('credit', credit)] if value is not None and value > 0]
                invalid_movement = any(problem.get('column') in (account['out'], account['in'], account['credit']) for problem in problems)
                if problems: uncertain.add(code)
                try: paid_on, date_issue = statement_date(values.get('E'), current_month)
                except ValueError: paid_on, date_issue = None, None
                if date_issue:
                    uncertain.add(code)
                    if movements:problems.append({'column':'E','code':date_issue})
                if movements:
                    if paid_on is None: problems.append({'column': 'E', 'code': 'invalid_date'}); uncertain.add(code)
                    if current_month is None: problems.append({'column': 'A', 'code': 'invalid_period'})
                    elif current_month>as_of.replace(day=1):problems.append({'column':'A','code':'future_accrual_period'})
                    if len(movements) > 1: problems.append({'code': 'multiple_movements'}); uncertain.add(code)
                net = (incoming or 0) + (credit or 0) - (out or 0)
                previous = balances.get(code)
                if code not in recorded and observed is not None:
                    opening_on = paid_on or first_dates.get(code)
                    if opening_on:
                        verified = code not in uncertain and code not in movement_seen and opening_on <= as_of and (not movements or paid_on is not None)
                        opening = observed-net if movements and not invalid_movement else observed
                        result['accounts'].append({'code': code, 'name': account['name'], 'opening_on': str(opening_on),
                            'opening_balance': str(opening) if verified else '0.00', 'opening_verified': verified,
                            'basis': 'future_opening_needs_confirmation' if opening_on > as_of else
                                     'statement_opening_balance' if not movements else 'derived_from_first_statement_balance'})
                        recorded.add(code)
                    if previous is None and not invalid_movement: previous = observed-net
                expected = previous + net if previous is not None and not invalid_movement else None
                if expected is not None and observed is not None and expected != observed:
                    result['balances'].append({**base, 'account': code, 'expected': str(expected), 'observed': str(observed), 'difference': str(observed-expected)})
                # An unreadable movement breaks the chain. A later bank balance
                # starts a fresh comparison, never treating the gap as zero.
                balances[code] = observed if observed is not None else expected
                if movements: movement_seen.add(code)
                category, kind = classify(values.get('B'))
                future_payment = paid_on is not None and paid_on > as_of
                if future_payment: problems.append({'code': 'future_payment_needs_confirmation'})
                if kind == 'salary' and any(direction != 'out' for direction, _ in movements):
                    problems.append({'code': 'salary_income_requires_review'})
                for direction, amount in movements:
                    actual_kind = 'financing' if direction == 'credit' and kind != 'salary' else kind
                    if direction == 'in' and actual_kind in ('opex', 'tax', 'cogs_payment', 'financial_expense'):
                        actual_kind = 'unclassified'
                    source = {**base, 'account': code, 'column': account['credit' if direction == 'credit' else direction],
                              'label':str(values.get('B') or ''),'raw_payment_date':str(values['E']) if values.get('E') is not None else None,
                              'purpose':'plan' if future_payment else 'actual','reader_version':'team-finance-v2'}
                    # Review status changes with the clock; event identity does
                    # not. A later reimport cannot duplicate the same payment.
                    source_key = digest({**base,'account':code,'column':account['credit' if direction=='credit' else direction]})
                    if future_payment: source = {**source, 'future_payment_needs_confirmation': True}
                    result['operations'].append({'paid_on': str(paid_on) if paid_on else None,
                        'period': str(current_month) if current_month else None, 'account': code,
                        'amount': str(amount), 'direction': 'in' if direction == 'credit' else direction,
                        'category_code': category, 'category': str(values.get('B') or '')[:60], 'kind': actual_kind,
                        'counterparty': str(values.get('D') or '')[:300], 'note': str(values.get('J') or '')[:500],
                        'planned': future_payment, 'review': bool(problems or actual_kind == 'unclassified'),
                        'source_key': source_key, 'source': source, 'issues': problems})
                if problems: result['issues'].append({**base, 'account': code, 'problems': problems})
        for account in columns:
            code = account['code']
            if code not in recorded:
                if code in first_dates:
                    result['accounts'].append({'code': code, 'name': account['name'], 'opening_on': str(first_dates[code]),
                        'opening_balance': '0.00', 'opening_verified': False, 'basis': 'opening_balance_unknown'})
                else:
                    result['pending_accounts'].append({'code': code, 'name': account['name'], 'code_issue': 'opening_date_unknown'})
    return result


def read_statement(content, filename, document, as_of=None):
    return parse_statement(read_file(content, filename), document, as_of=as_of)


def read_linked_statement(path, document, profile=None, as_of=None, selected_sheets=None):
    return parse_statement(read_linked_file(path,selected_sheets=selected_sheets),document,as_of=as_of,profile=profile or 'team_finance_v1')
