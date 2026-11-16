"""D1: displayed monthly/pivot exports preserve cents, gaps, dates and ACLs."""
import base64
from copy import deepcopy
from io import BytesIO
from openpyxl import load_workbook
import pytest
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.security import actor
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services.platform_table_workbooks import group_id
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401

QUERY = {'source': 'system', 'dimensions': ['month', 'provider'], 'metrics': ['revenue'],
         'period': {'since': '2026-10-01', 'until': '2026-11-30'}, 'limit': 100}


def measure(amount):
    return {'value': amount, 'known_value': amount, 'complete': True, 'reason': None}


def row(dimensions, amount):
    return {'dimensions': dimensions, 'metrics': {'revenue': measure(amount)}, 'previous': {}, 'delta': {}, 'delta_percent': {}}


@pytest.fixture
def projection(monkeypatch):
    from apps.api.services import reports_v3
    data = {'rows': [row({'month': '2026-10-01', 'provider': 'wb'}, '1234.56'),
                     row({'month': '2026-10-01', 'provider': 'ozon'}, '0.00'),
                     row({'month': '2026-11-01', 'provider': 'wb'}, '2345.67'),
                     row({'month': '2026-11-01', 'provider': 'ozon'}, '3.33')],
            'totals': row({}, '3583.56'), 'marginals': {
                'rows': [row({'month': '2026-10-01'}, '1234.56'), row({'month': '2026-11-01'}, '2349.00')],
                'columns': [row({'provider': 'wb'}, '3580.23'), row({'provider': 'ozon'}, '3.33')]},
            'previous_period': None, 'row_count': 4, 'notes': []}
    catalog = {'dimensions': [{'key': 'month', 'name': 'Месяц'}, {'key': 'provider', 'name': 'Площадка'}],
               'metrics': [{'key': 'revenue', 'name': 'Выручка', 'unit': '₽'}]}
    monkeypatch.setattr(reports_v3, 'execute', lambda *_a, **_kw: deepcopy(data))
    monkeypatch.setattr(reports_v3, 'catalog', lambda *_a, **_kw: catalog)
    return data


def prefs(db, tables):
    db.add(PlatformUserPrefs(tenant_id='pa1', subject='person', prefs={'tables': tables}))
    db.commit()


def test_pivot_export_has_visible_order_marginals_money_and_month_dates(client, engine, projection):
    wb, ozon = 'group:' + group_id('WB') + ':revenue', 'group:' + group_id('Ozon') + ':revenue'
    with Session(engine) as db:
        prefs(db, {'report.preview.pivot': {'visible': {wb: False, ozon: True, 'total:revenue': True, 'month': True},
                                          'order': ['total:revenue', ozon, 'month', wb]}})
    response = client.post('/v3/reports/export?view=pivot&table_id=report.preview.pivot', json=QUERY)
    assert response.status_code == 200, response.text
    book = load_workbook(BytesIO(base64.b64decode(response.json()['content_base64'])))
    page = book.worksheets[0]
    assert [cell.value for cell in page[1]] == ['Итого · Выручка · ₽', 'Ozon · Выручка · ₽', 'Месяц']
    assert page['A2'].value == 1234.56 and '₽' in page['A2'].number_format
    assert page['B2'].value == 0 and page['B2'].data_type == 'n'
    assert page['C2'].value.date().isoformat() == '2026-10-01' and page['C2'].number_format == 'mm.yyyy'
    assert page['A4'].value == 3583.56 and page['B4'].value == 3.33
    assert book.sheetnames[-1] == 'Условия выгрузки'


def test_flat_view_keeps_a_partial_cell_explanation_instead_of_a_zero(client, engine, projection):
    projection['rows'][0]['metrics']['revenue'] = {'value': None, 'known_value': '1234.56', 'complete': False, 'reason': 'Отчёт не загружен'}
    with Session(engine) as db:
        prefs(db, {'report.preview.table': {'visible': {'month': False, 'provider': False, 'revenue': True}, 'order': ['revenue']}})
    response = client.post('/v3/reports/export?view=table', json=QUERY)
    assert response.status_code == 200
    page = load_workbook(BytesIO(base64.b64decode(response.json()['content_base64']))).worksheets[0]
    assert [cell.value for cell in page[1]] == ['Выручка · ₽']
    assert 'Отчёт не загружен' in page['A2'].value and '1234.56' in page['A2'].value
    assert page['A3'].value == 0 and page['A3'].data_type == 'n'


def test_pivot_view_exports_server_comparison_values_in_selected_order(client, engine, projection):
    projection['previous_period'] = {'since': '2026-08-01', 'until': '2026-09-30'}
    projection['rows'][0].update(previous={'revenue': measure('1200.00')},
                                 delta={'revenue': '34.56'}, delta_percent={'revenue': '2.88'})
    prefixes = ['group:' + group_id(value) + ':revenue' for value in ('WB', 'Ozon')] + ['total:revenue']
    visible = {key: False for prefix in prefixes for key in [prefix, *[prefix + ':' + suffix for suffix in ('previous', 'delta', 'delta_percent')]]}
    chosen = [prefixes[0] + ':delta_percent', prefixes[0] + ':previous', 'month']
    visible.update(dict.fromkeys(chosen, True))
    with Session(engine) as db:
        prefs(db, {'report.preview.pivot': {'visible': visible, 'order': chosen}})
    response = client.post('/v3/reports/export?view=pivot', json={**QUERY, 'compare': 'previous_period'})
    assert response.status_code == 200, response.text
    page = load_workbook(BytesIO(base64.b64decode(response.json()['content_base64']))).worksheets[0]
    assert [cell.value for cell in page[1]] == ['Изменение, %', 'Предыдущий период', 'Месяц']
    assert page['A2'].value == 2.88 and '%' in page['A2'].number_format
    assert page['B2'].value == 1200 and '₽' in page['B2'].number_format
    assert str(page['A3'].value).startswith('нет данных')


def test_monthly_pnl_view_uses_month_columns_and_never_exports_an_unknown_total_as_zero(client, engine, monkeypatch):
    from apps.api.services import platform_finance
    def month(value, amount):
        return {'month': value, 'rows': [{'code': 'rent', 'label': 'Аренда', 'amount': amount, 'complete': True,
                'issues': [], 'auto': {'source': 'Документ'}}], 'totals': [{'key': 'before_tax', 'label': 'До налогов',
                'amount': None, 'draft_amount': '0.00', 'known_count': 0}]}
    monkeypatch.setattr(platform_finance, 'screen', lambda *_a, **_kw: {'months': [month('2026-10', '0.00'), month('2026-11', '1234.56')],
        'row_deviations': [{'month': '2026-11', 'code': 'rent', 'amount': '1234.56', 'reason': None}], 'deviations': []})
    with Session(engine) as db:
        prefs(db, {'finance.pnl.1': {'visible': {'article': True, '2026-10': False, '2026-11': True,
                '2026-11:delta': False, 'status': False, 'source': False}, 'order': ['2026-11', 'article']},
                   'finance.pnl.2': {'visible': {'article': True, '2026-10': False, '2026-11': True,
                '2026-11:delta': False}, 'order': ['article', '2026-11']}})
    response = client.post('/v3/finance/export?view=table', json={'kind': 'pnl', 'months': '2026-10,2026-11'})
    assert response.status_code == 200, response.text
    book = load_workbook(BytesIO(response.content))
    assert book.sheetnames == ['Статьи P&L', 'Итоги P&L', 'Условия выгрузки']
    assert [cell.value for cell in book['Статьи P&L'][1]] == ['ноябрь 2026 г.', 'Статья']
    assert book['Статьи P&L']['A2'].value == 1234.56 and '₽' in book['Статьи P&L']['A2'].number_format
    assert str(book['Итоги P&L']['B2'].value).startswith('нет данных')


def test_displayed_export_keeps_source_authorization(client):
    app.dependency_overrides[actor] = lambda: user('designer')
    assert client.post('/v3/finance/export?view=table', json={'kind': 'pnl', 'months': '2026-11'}).status_code == 403
    assert client.post('/v3/reports/export?view=pivot', json={**QUERY, 'metrics': ['profit_known']}).status_code == 403
    app.dependency_overrides.pop(actor)
    assert client.post('/v3/reports/export?view=table', json=QUERY).status_code == 401


def test_group_ids_match_browser_unicode_and_remain_bounded():
    assert group_id('WB') == '09387407b5ca2c9c'
    assert group_id('Итого · 📦') == '5db86b053b3b0fa5'
    assert len(group_id('Очень длинное имя' * 1000)) == 16


def test_structure_view_projects_selected_months_and_share(client, engine, monkeypatch):
    from apps.api.domains.platform_v3 import finance
    monkeypatch.setattr(finance, 'structure', lambda month, *_: {'rows': [{
        'key': 'rent', 'label': 'Аренда', 'amount': '12.34' if month == '2026-11' else None,
        'share': '1.23', 'source': 'Документ'}]})
    with Session(engine) as db:
        prefs(db, {'finance.readouts.1': {'visible': {'article': True, '2026-10': False,
            '2026-11': True, 'share': True, 'source': False}, 'order': ['share', '2026-11', 'article']}})
    response = client.post('/v3/finance/export?view=table', json={'kind': 'structure', 'months': '2026-10,2026-11'})
    assert response.status_code == 200, response.text
    page = load_workbook(BytesIO(response.content)).worksheets[0]
    assert [cell.value for cell in page[1]] == ['Доля выручки, %', 'ноябрь 2026 г.', 'Статья']
    assert page['A2'].value == 1.23 and page['B2'].value == 12.34


def test_unit_table_defaults_exclude_source_month_and_keep_numeric_money(client, monkeypatch):
    from apps.api.domains.platform_v3 import finance
    monkeypatch.setattr(finance, 'unit', lambda *_: {'sources': {'items': [{
        'code': 'SKU-1', 'name': 'Товар', 'provider': 'wb', 'price': '123.45',
        'unit_cost': '12.34', 'expenses': '2.01', 'profit': '109.10', 'margin': '88.38',
        'actual': {'revenue': '1000.01', 'profit': '500.02'}}]}})
    response = client.post('/v3/finance/export?view=table', json={'kind': 'unit', 'months': '2026-11'})
    assert response.status_code == 200, response.text
    page = load_workbook(BytesIO(response.content)).worksheets[0]
    assert [cell.value for cell in page[1]] == ['SKU', 'Название', 'Площадка', 'Цена', 'Стоимость единицы', 'Расходы на единицу', 'Прибыль месяца']
    assert page['C2'].value == 'WB' and page['D2'].value == 123.45 and '₽' in page['D2'].number_format


def test_expenses_view_preserves_displayed_sign_and_visible_status(client, engine, monkeypatch):
    from apps.api.services import platform_finance
    monkeypatch.setattr(platform_finance, 'expenses', lambda *_: {'has_more': False, 'items': [{
        'paid_on': '2026-11-02', 'period': '2026-11-01', 'counterparty': 'Поставщик',
        'category': 'Аренда', 'amount': '123.45', 'note': 'Документ', 'review': True,
        'planned': False, 'direction': 'out', 'kind': 'opex'}]})
    with Session(engine) as db:
        prefs(db, {'finance.expenses.1': {'visible': {'Дата': False, 'Месяц начисления': False,
            'Контрагент': False, 'Статья расходов': False, 'Сумма': True,
            'Комментарий и основание': False, 'Статус': True, 'Направление': False, 'Назначение': False},
            'order': ['Статус', 'Сумма']}})
    response = client.post('/v3/finance/export?view=table', json={'kind': 'expenses', 'months': '2026-11'})
    assert response.status_code == 200, response.text
    page = load_workbook(BytesIO(response.content)).worksheets[0]
    assert [cell.value for cell in page[1]] == ['Статус', 'Сумма']
    assert page['A2'].value == 'Требуют проверки' and page['B2'].value == 123.45
