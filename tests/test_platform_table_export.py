"""D1: export projection preserves source ACLs, cell types and personal scope."""
import base64
from datetime import date
from decimal import Decimal
from io import BytesIO
from openpyxl import load_workbook
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.platform_models import PlatformUserPrefs
from apps.api.security import actor
from apps.api.services.platform_table_export import columns
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401


def store(db, table_id, visible, order):
    db.add(PlatformUserPrefs(tenant_id='pa1', subject='person', prefs={'tables': {
        table_id: {'visible': visible, 'order': order},
    }}))
    db.commit()


def test_product_export_uses_visible_columns_and_order(client, populated, engine):
    with Session(engine) as db:
        store(db, 'products.registry', {'name': True, 'stock': True, 'status': True, 'revenue': False, 'change': False, 'trend': False, 'channels': False}, ['stock', 'name', 'status'])
    response = client.post('/v3/products/export', json={'ids': ['sku']})
    assert response.status_code == 200, response.text
    book = load_workbook(BytesIO(base64.b64decode(response.json()['content_base64'])))
    assert [c.value for c in book.active[1]] == ['Остаток', 'Название', 'Статус']
    assert book.active.max_row == 2


def test_preferences_cannot_add_financial_columns_to_designer_export(client, populated, engine):
    with Session(engine) as db:
        store(db, 'products.registry', {'name': True, 'cost': True, 'revenue': True}, ['cost', 'revenue', 'name'])
    app.dependency_overrides[actor] = lambda: user('designer')
    response = client.post('/v3/products/export', json={'ids': ['sku']})
    assert response.status_code == 200
    book = load_workbook(BytesIO(base64.b64decode(response.json()['content_base64'])))
    headers = [c.value for c in book.active[1]]
    assert 'Себестоимость' not in headers and not any('Выручка' in h for h in headers)
    assert headers[0] == 'Название'


def test_finance_projection_keeps_numeric_money_dates_and_conditions(engine, populated):
    from apps.api.services.platform_finance_input import workbook
    with Session(engine) as db:
        store(db, 'finance.expenses.1', {'Дата платежа': True, 'Статья': False, 'Сумма': True}, ['Сумма', 'Дата платежа'])
        result = workbook(db, user(), 'Расходы', ['Дата платежа', 'Статья', 'Сумма'],
                          [[date(2026, 11, 1), 'Аренда', Decimal('1234.56')]], {3},
                          {'Период': '2026-11'}, filename='расходы.xlsx', filters={'kind': 'expenses'})
    book = load_workbook(BytesIO(result.content))
    page = book.worksheets[0]
    assert [c.value for c in page[1]] == ['Сумма', 'Дата платежа']
    assert page['A2'].value == 1234.56 and '₽' in page['A2'].number_format
    assert page['B2'].value.date() == date(2026, 11, 1)
    assert book.sheetnames[-1] == 'Условия выгрузки'


def test_export_preferences_are_scoped_and_new_columns_are_kept(engine):
    with Session(engine) as db:
        store(db, 'sales.abc', {'revenue': False, 'name': True}, ['name', 'revenue'])
        assert columns(db, user(), 'sales.abc', ['revenue', 'name', 'new']) == ['name', 'new']
        assert columns(db, user(identity='someone-else'), 'sales.abc', ['revenue', 'name']) == ['revenue', 'name']
        assert columns(db, user(tenant='other'), 'sales.abc', ['revenue', 'name']) == ['revenue', 'name']


def test_sales_export_matches_the_table_view(client, populated, engine):
    with Session(engine) as db:
        store(db, 'sales.abc', {'name': True, 'units': True, 'revenue': False, 'abc': False, 'profit': False, 'profit_abc': False}, ['units', 'name'])
    response = client.post('/v3/sales/export', json={'tab': 'abc', 'period': '2026-11', 'provider': 'all'})
    assert response.status_code == 200, response.text
    book = load_workbook(BytesIO(base64.b64decode(response.json()['content_base64'])))
    assert [c.value for c in book['ABC'][1]] == ['Продано, шт.', 'Название']
    assert book.sheetnames[-1] == 'Условия выгрузки'


def test_buyer_price_alias_and_default_preset(engine):
    with Session(engine) as db:
        assert columns(db, user(), 'products.registry', ['name', 'revenue', 'stock'], default_visible=['name', 'stock']) == ['name', 'stock']
        store(db, 'sales.prices.1', {'buyer': False, 'price': True}, ['price', 'buyer'])
        assert columns(db, user(), 'sales.prices.1', ['buyer_price', 'price'], aliases={'buyer_price': ['buyer']}) == ['price']
