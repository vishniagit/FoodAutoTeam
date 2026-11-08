"""Synthetic statement/plan fixtures only; private bank evidence never belongs here."""
from datetime import date
from decimal import Decimal
import pytest
from apps.api.services.cash_import import bank_columns, classify, money_cell, month, parse_statement, serial_date, read_statement
from apps.api.services.calculation_import import normalize as normalize_workbook


def row(number, **values):
    return {'r': number, 'cells': [{'cell': column+str(number), 'v': value} for column, value in values.items()]}


def header():
    return row(1, A='Месяц', B='Статья', D='Контрагент', E='Дата',
        F='Выбытия', G='Т-банк поступления', H='Т-банк кредиты', I='Т-банк остаток',
        K='ВБ банк расход', L='ВБ банк поступления', M='ВБ кредитование', N='Остаток ДС',
        Q='ОЗОН банк расход', R='ОЗОН банк поступления', S='ОЗОН кредит', T='остаток ДС')


def book(*rows):
    return {'sheets': [{'name': 'затраты факт', 'rows': [header(), *rows]}]}


def test_dates_months_decimal_precision_and_unknown_category():
    assert serial_date('45963') == date(2025, 11, 2)
    assert serial_date('45964') == date(2025, 11, 3)
    assert serial_date('39448') == date(2008, 1, 1)
    assert month('Ноябрь 2025') == date(2025, 11, 1)
    assert month('46016') == date(2025, 12, 1)
    assert money_cell('1 234,56') == Decimal('1234.56')
    assert money_cell('100.005', balance=True) == Decimal('100.01')
    for value in ['100.001', '100.0000001', 'согласовано', '25.02.2026', 'NaN']:
        with pytest.raises(ValueError): money_cell(value)
    with pytest.raises(ValueError): month('ноябрь')
    assert classify('  ПРОИЗОДСТВО  ') == ('production', 'cogs_payment')
    assert classify('спец вб') == ('', 'unclassified')
    assert classify('неизвестная статья') == ('', 'unclassified')


def test_three_accounts_are_recognized_from_their_group_headings():
    assert [account['code'] for account in bank_columns({c['cell'][:-1]: c['v'] for c in header()['cells']})] == ['t-bank', 'wb-bank', 'ozon-bank']
    parsed = parse_statement(book(
        row(2, A='Ноябрь 2025', E='2025-11-01', I='1000', N='500', T='200'),
        row(3, B='аренда', E='45963', F='100', I='900', K='50', N='450', Q='20', T='180'),
    ), 'synthetic-document')
    assert len(parsed['operations']) == 3
    assert {item['code'] for item in parsed['accounts']} == {'t-bank', 'wb-bank', 'ozon-bank'}
    assert all(item['opening_verified'] for item in parsed['accounts'])
    assert parsed['balances'] == [] and parsed['issues'] == []


def test_unknown_opening_stays_unknown_after_an_unreadable_first_row():
    parsed = parse_statement(book(
        row(2, A='Декабрь 2025', E='2025-12-01', K='согласовано на два месяца'),
        row(3, B='услуги', E='2025-12-02', K='100', N='900'),
    ), 'synthetic-document')
    account = next(item for item in parsed['accounts'] if item['code'] == 'wb-bank')
    assert account['opening_verified'] is False
    assert account['opening_balance'] == '0.00'  # Internal placeholder, never a bank fact.
    assert account['opening_on'] == '2025-12-02'
    assert parsed['issues'][0]['problems'][0]['code'] == 'invalid_money'
    assert parsed['balances'] == []


def test_missing_balance_or_date_never_becomes_a_verified_zero_or_guessed_day():
    parsed = parse_statement(book(row(2, A='Ноябрь 2025', E='2025-11-03', F='100', B='услуги')), 'synthetic-document')
    account = next(item for item in parsed['accounts'] if item['code'] == 't-bank')
    assert not account['opening_verified'] and account['basis'] == 'opening_balance_unknown'
    parsed = parse_statement(book(row(2, A='Ноябрь 2025', I='1000')), 'synthetic-document')
    assert not parsed['accounts']
    assert any(item['code_issue'] == 'opening_date_unknown' for item in parsed['pending_accounts'])


def test_bad_balance_and_balance_only_corrections_are_reported():
    parsed = parse_statement(book(
        row(2, A='Ноябрь 2025', E='2025-11-01', I='1000'),
        row(3, B='услуги', E='2025-11-03', F='100', I='850'),
        row(4, E='2025-11-04', I='800'),
    ), 'synthetic-document')
    assert [(item['line'], item['expected'], item['observed']) for item in parsed['balances']] == [(3, '900.00', '850.00'), (4, '850.00', '800.00')]
    penny = parse_statement(book(row(2, A='Ноябрь 2025', E='2025-11-01', I='1000'),
        row(3, B='услуги', E='2025-11-03', F='100', I='899.99')), 'doc')
    assert penny['balances'][0]['difference'] == '-0.01'


def test_comment_or_ambiguous_date_does_not_turn_into_zero_and_breaks_unknown_chain():
    parsed = parse_statement(book(
        row(2, A='Ноябрь 2025', E='2025-11-01', I='1000'),
        row(3, E='2025-11-02', F='согласовано'),
        row(4, B='услуги', E='2025-11-03', F='100', I='700'),
        row(5, E='2025-11-04', K='25.02', N='25.02'),
    ), 'synthetic-document')
    assert not any(item['line'] == 4 for item in parsed['balances'])
    assert [item['line'] for item in parsed['issues']] == [3, 5]
    assert not any(item['source']['line'] == 5 for item in parsed['operations'])


def test_idempotency_is_stable_for_cell_order_but_tracks_content_document_and_line():
    original = book(row(2, A='Ноябрь 2025', B='услуги', E='2025-11-03', F='100', I='900'))
    reordered = book(row(2, I='900', F='100', E='2025-11-03', B='услуги', A='Ноябрь 2025'))
    key = parse_statement(original, 'doc')['operations'][0]['source_key']
    assert parse_statement(reordered, 'doc')['operations'][0]['source_key'] == key
    assert parse_statement(original, 'other-doc')['operations'][0]['source_key'] != key
    assert parse_statement(book(row(3, A='Ноябрь 2025', B='услуги', E='2025-11-03', F='100', I='900')), 'doc')['operations'][0]['source_key'] != key
    assert parse_statement(book(row(2, A='Ноябрь 2025', B='услуги', E='2025-11-03', F='101', I='900')), 'doc')['operations'][0]['source_key'] != key
    original['sheets'][0]['rows'][1]['cells'][-1]['formula'] = '1000-100'
    assert parse_statement(original, 'doc')['operations'][0]['source_key'] == key


def test_csv_file_loader_preserves_serial_dates_and_queues_comments():
    header_values = {cell['cell'][:-1]: cell['v'] for cell in header()['cells']}
    column_names = list('ABCDEFGHIJKLMNOPQRST')
    lines = [';'.join(header_values.get(column, '') for column in column_names)]
    for values in [{'A': 'Ноябрь 2025', 'B': 'услуги', 'E': '45964', 'F': '100', 'I': '900'},
                   {'A': 'Ноябрь 2025', 'E': '45965', 'F': 'согласовано'}]:
        lines.append(';'.join(values.get(column, '') for column in column_names))
    parsed = read_statement(('\n'.join(lines)).encode('utf-8-sig'), 'synthetic.csv', 'doc')
    assert parsed['operations'][0]['paid_on'] == '2025-11-03'
    assert len(parsed['operations']) == 1
    assert parsed['issues'][0]['problems'][0]['code'] == 'invalid_money'


def test_transfer_and_credit_remain_cash_movement_outside_operating_expenses():
    parsed = parse_statement(book(
        row(2, A='Ноябрь 2025', B='перевод между счетами', E='2025-11-03', F='100', L='100'),
        row(3, B='кредит поступление', E='2025-11-04', H='200'),
        row(4, B='кредит проценты', E='2025-11-05', F='10'),
    ), 'doc')
    assert [operation['kind'] for operation in parsed['operations']] == ['transfer', 'transfer', 'financing', 'financial_expense']
    assert sum(Decimal(operation['amount'])*(1 if operation['direction']=='in' else -1) for operation in parsed['operations'] if operation['kind']=='transfer') == 0


def test_incoming_payroll_never_loses_its_private_kind():
    parsed = parse_statement(book(row(2, A='Ноябрь 2025', B='зп', D='Synthetic employee', E='2025-11-03', G='100', H='200')), 'doc')
    assert all(operation['kind'] == 'salary' and operation['review'] for operation in parsed['operations'])
    assert all(any(issue['code'] == 'salary_income_requires_review' for issue in operation['issues']) for operation in parsed['operations'])


def test_future_payment_is_unconfirmed_plan_without_changing_event_identity():
    source = book(row(2, A='Октябрь 2026', E='2026-10-01', I='1000'),
        row(3, B='аренда', E='2026-10-21', F='100', I='900'),
        row(4, B='аренда', E='2026-10-23', F='200', I='700'))
    before = parse_statement(source, 'doc', as_of=date(2026, 10, 22))
    past, future = before['operations']
    assert not past['planned'] and not past['review']
    assert future['planned'] and future['review'] and future['paid_on'] == '2026-10-23'
    assert future['source']['future_payment_needs_confirmation'] is True
    assert any(issue['code'] == 'future_payment_needs_confirmation' for issue in future['issues'])
    assert sum(Decimal(item['amount']) for item in before['operations'] if not item['planned'] and not item['review']) == Decimal('100')
    after = parse_statement(source, 'doc', as_of=date(2026, 10, 24))
    assert not after['operations'][1]['planned']
    assert after['operations'][1]['source_key'] == future['source_key']
    future_only = parse_statement(book(row(2, A='Ноябрь 2026', E='2026-11-01', F='100', I='900')), 'future-doc', as_of=date(2026, 10, 22))
    account = future_only['accounts'][0]
    assert account['opening_verified'] is False and account['basis'] == 'future_opening_needs_confirmation'


def test_monthly_plan_keeps_only_explicit_periods_never_invents_payment_dates():
    plan = {'name': 'план затрат', 'rows': [
        row(1, B='ФАКТ', C='ПРОГНОЗ', D='ПРОГНОЗ', E='ПРОГНОЗ'),
        row(2, A='Затраты', B='январь 2026', C='февраль 2026', D='март', E='апрель 2033'),
        row(3, A='аренда', B='10', C='20', D='30', E='40'),
        row(4, A='итого', B='10', C='20', D='30', E='40'),
        row(5, A='неизвестная частная подпись', C='50'),
        row(6, A='услуги', C='-10'),
    ]}
    report = {'name': 'ДДС', 'rows': [row(1, A='Сводный отчёт'), row(2, A='1000')]}
    parsed = parse_statement({'sheets': [plan, report]}, 'synthetic-plan')
    assert len(parsed['operations']) == 4
    assert all(operation['paid_on'] is None and operation['planned'] and operation['review'] for operation in parsed['operations'])
    # "март" continues February 2026; "апрель 2033" is the expected April with a mistyped year.
    assert {operation['period'] for operation in parsed['operations']} == {'2026-02-01', '2026-03-01', '2026-04-01'}
    assert all(operation['source']['date_precision'] == 'month' for operation in parsed['operations'])
    assert parsed['operations'][-1]['category'] == 'Без статьи' and parsed['operations'][-1]['counterparty'] == ''
    assert not any(operation['source']['line'] == 4 for operation in parsed['operations'])
    codes = {problem['code'] for item in parsed['issues'] for problem in item['problems']}
    assert {'year_inferred', 'year_corrected', 'payment_day_unknown', 'negative_movement'} <= codes
    assert parsed['reports'][-1]['posting'] is False


def test_article_titles_from_the_fill_in_template_classify_like_their_aliases():
    assert classify('Фулфилмент') == classify('ФФ') == ('fulfillment', 'opex')
    assert classify('Логистика до склада') == ('delivery', 'opex')
    assert classify('Проценты и комиссии кредита') == ('interest', 'financial_expense')
    assert classify('Производство и сырьё') == ('production', 'cogs_payment')
    assert classify('▸ Офис и сервисы') == ('', 'unclassified')


def test_plan_across_new_year_is_not_a_suspicious_year_but_a_jump_is():
    plan = {'name': 'План затрат', 'rows': [
        row(1, B='факт', C='план', D='план', E='план', F='план'),
        row(2, A='Статья', B='Факт, в среднем за месяц', C='Ноябрь 2026', D='Декабрь 2026', E='Январь 2027', F='Ноябрь 2029'),
        row(3, A='Аренда', B='5', C='10', D='10', E='10', F='10'),
    ]}
    parsed = parse_statement({'sheets': [plan]}, 'synthetic-plan')
    # A jump that is neither the next month nor within a year is never posted.
    assert [o['period'] for o in parsed['operations']] == ['2026-11-01', '2026-12-01', '2027-01-01']
    assert all(o['category_code'] == 'rent' for o in parsed['operations'])
    assert parsed['reports'][-1]['skipped_columns'] == [{'column': 'F', 'code': 'suspicious_year'}]


def test_monthly_plan_yearly_and_horizontal_sums_keep_details_and_reconstruction_preserves_vertical_subtotals():
    detail = row(3, A='аренда', C='100', D='200', E='300', AF='600')
    detail['cells'][-1]['formula'] = 'SUM(C3:E3)'  # Annual total outside payment periods.
    horizontal = row(4, A='услуги', C='40', D='50')
    horizontal['cells'][1]['formula'] = 'SUM($A4:$B4)'  # A same-row calculation, not a category subtotal.
    subtotal = row(5, A='Синтетическая группа', C='140', D='250')
    subtotal['cells'][1]['formula'] = 'SUM($C$3:$C$4)'
    external = row(6, A='дизайн', C='70')
    external['cells'][1]['formula'] = "SUM('Other sheet'!C2:C4)"
    source = {'sheets': [{'name': 'план затрат', 'rows': [
        row(1, C='ПРОГНОЗ', D='ПРОГНОЗ', E='ПРОГНОЗ'),
        row(2, A='Статья', C='январь 2026', D='февраль 2026', E='март 2026', AF='Итого за год'),
        detail, horizontal, subtotal, external]}]}
    normalized = normalize_workbook(source)
    rebuilt = {'sheets': [{'name': 'план затрат', 'rows': [
        {'r': item['source_line'], 'cells': [
            {'cell': column+str(item['source_line']), 'v': value,
             **({'formula': item['formulas'][column+str(item['source_line'])]} if column+str(item['source_line']) in item['formulas'] else {})}
            for column, value in item['raw'].items()]}
        for item in normalized]}]}
    original = parse_statement(source, 'doc')
    restored = parse_statement(rebuilt, 'doc')
    assert original == restored
    assert len(original['operations']) == 6
    assert {operation['source']['line'] for operation in original['operations']} == {3, 4, 6}
    assert not any(operation['source']['column'] == 'AF' for operation in original['operations'])


def test_owner_plan_layout_drops_dragged_years_sales_rows_and_subtotals():
    """Synthetic copy of the owner's layout: fact/forecast markers, dragged August headers, report block below."""
    markers = row(1, B='ФАКТ', C='ПРОГНОЗ', D='ПРОГНОЗ', E='ПРОГНОЗ', F='ПРОГНОЗ', G='ПРОГНОЗ', H='ПРОГНОЗ')
    heading = row(2, A='Затраты', B='июль 2026', C='август 2026', D='август 2028', E='август 2029',
                  F='сентябрь 2026', G='октябрь 2026', H='ноябрь 2027')
    subtotal = row(9, A='топы', C='300')
    subtotal['cells'][1]['formula'] = 'C6+C7'
    parsed = parse_statement({'sheets': [{'name': 'план затрат', 'rows': [markers, heading,
        row(3, A='ЗП гд', B='1', C='10', D='10', E='10', F='10', G='10', H='10'),
        row(4, A='фф общий', C='20'),
        row(5, A='про-во батончики', C='100'),
        row(6, A='пастила', C='200'),
        row(7, A='реклама и соц сети', C='5'),
        row(8, A='спец вб', C='7'),
        subtotal,
        row(10, A='Общие затраты факт', C='342'),
        row(11, A='ОБЩИЕ ПРОДАЖИ факт/прогноз', C='15000'),
        row(12, A='остаток на счете', C='600'),
    ]}]}, 'synthetic-owner-plan')
    operations = parsed['operations']
    assert {o['period'] for o in operations} == {'2026-08-01', '2026-09-01', '2026-10-01', '2026-11-01'}
    assert sorted(o['period'] for o in operations if o['source']['line'] == 3) == ['2026-08-01', '2026-09-01', '2026-10-01', '2026-11-01']
    assert {o['source']['line']: o['category_code'] for o in operations} == {
        3: 'salary', 4: 'fulfillment', 5: 'production', 6: 'production', 7: 'ads', 8: ''}
    pastila = next(o for o in operations if o['source']['line'] == 6)
    assert {'code': 'category_from_section'} in pastila['issues']
    november = next(o for o in operations if o['period'] == '2026-11-01')
    assert {'column': 'H', 'code': 'year_corrected'} in november['issues']
    assert sum(Decimal(o['amount']) for o in operations if o['period'] == '2026-08-01') == Decimal('342')
    report = parsed['reports'][-1]
    assert report['skipped_columns'] == [{'column': 'D', 'code': 'duplicate_period'}, {'column': 'E', 'code': 'duplicate_period'}]
    assert report['rows_after_expenses'] == 2


def test_hand_typed_payment_days_use_the_row_month_for_a_missing_or_mistyped_year():
    parsed = parse_statement(book(
        row(2, A='Сентябрь 2026', B='услуги', E='16.09,2026', F='10'),
        row(3, A='Сентябрь 2026', B='услуги', E='17.09,2027', F='20'),
        row(4, A='Январь 2026', B='услуги', E='26.01', F='30'),
        row(5, A='Январь 2026', B='услуги', E='31.12', F='40'),
        row(6, A='Январь 2026', B='услуги', E='15.06', F='50'),
    ), 'doc', as_of=date(2026, 11, 1))
    days = {o['source']['line']: (o['paid_on'], [i['code'] for i in o['issues']]) for o in parsed['operations']}
    assert days[2] == ('2026-09-16', [])
    assert days[3] == ('2026-09-17', ['date_year_corrected'])
    assert days[4] == ('2026-01-26', ['date_year_inferred'])
    assert days[5] == ('2025-12-31', ['date_year_inferred'])
    assert days[6][0] is None and 'invalid_date' in days[6][1]  # five months from the row month: never guessed
    assert next(o for o in parsed['operations'] if o['source']['line'] == 3)['review']

