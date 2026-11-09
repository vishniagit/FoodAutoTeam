"""P&L for reports: marketplace split, plan vs fact, several months, exports and documents."""
import base64
from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.pnl_models import PnlBudgetLine
from apps.api.security import actor
from apps.api.services import pnl
from test_api import client, login
from test_money_v2 import seed, money
from test_pnl import MONTH, PATH, get, values, saved


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch): monkeypatch.setattr(pnl, 'today', lambda: date(2026, 10, 24))


def sources():
    day = date(2026, 9, 15)
    sold = {'docTypeName': 'Продажа', 'sellerOperName': 'Продажа', 'quantity': 1, 'nmId': 123, 'retailPriceWithDisc': 1000, 'forPay': 800}
    posting = {'total_amount': money(180), 'posting': {'products': [{'sku': 456, 'quantity': 1, 'commission': {'sale_amount': money(200), 'sale_commission': money(-20)}}]}}
    seed([('wb', 'finance', '123', day, 'unclassified', None, None, sold), ('ozon', 'finance', '456', day, 'unclassified', None, None, posting)],
         date(2026, 9, 1), date(2026, 9, 30), wb_finance=True)


def test_marketplace_split_shows_source_values_manual_splits_and_the_rest(client):
    sources(); data = get(client)
    channels = data['channels']; accounts = {a['provider']: a['id'] for a in channels['accounts']}
    sales = next(r for r in channels['rows'] if r['code'] == 'sales')
    assert sales['values'] == {accounts['wb']: '1000.00', accounts['ozon']: '200.00'} and sales['unallocated'] == '0.00'
    fees = next(r for r in channels['rows'] if r['code'] == 'marketplace_costs')
    assert fees['values'][accounts['ozon']] == '20.00' and fees['values'][accounts['wb']] == '200.00'
    body = values(data)
    for line in body['lines']:
        if line['code'] == 'cogs': line['allocation'] = {accounts['wb']: '200.00', accounts['ozon']: '100.01'}
    split = saved(client, body)
    cogs = next(r for r in split['channels']['rows'] if r['code'] == 'cogs')
    assert cogs['values'] == {accounts['wb']: '200.00', accounts['ozon']: '100.01'} and cogs['unallocated'] == '0.00'
    assert 'Себестоимость проданного товара' not in split['channels']['missing']
    # Replaced rows without a split stay unallocated instead of borrowing source values.
    opex = next((r for r in split['channels']['rows'] if r['code'] == 'company_opex'), None)
    assert opex is None and 'Команда, офис и сервисы — общая сумма' in split['channels']['missing']
    result = split['channels']['result']
    # Replaced sales (1000.12) have no split: only cogs counts per account; the rest is unallocated.
    assert Decimal(result[accounts['wb']]) == Decimal('-200.00') - Decimal('0') and Decimal(result[accounts['ozon']]) == Decimal('-100.01')
    assert next(r for r in split['channels']['rows'] if r['code'] == 'sales')['unallocated'] == '1000.12'


@pytest.mark.parametrize('allocation,status', [({'unknown-account': '300.01'}, 422), ('mismatch', 422), ('float', 422)])
def test_split_must_add_up_use_own_accounts_and_exact_decimals(client, allocation, status):
    sources(); data = get(client); accounts = [a['id'] for a in data['channels']['accounts']]
    if allocation == 'mismatch': allocation = {accounts[0]: '300.00'}
    if allocation == 'float': allocation = {accounts[0]: 300.01}
    body = values(data)
    for line in body['lines']:
        if line['code'] == 'cogs': line['allocation'] = allocation
    assert client.put(PATH, json=body).status_code == status


def test_split_requires_a_manual_amount(client):
    sources(); data = get(client); account = data['channels']['accounts'][0]['id']
    body = values(data); body['lines'] = [{'code': 'cogs', 'mode': 'auto', 'amount': None, 'source_note': '', 'verified': False, 'allocation': {account: '1.00'}}]
    assert client.put(PATH, json=body).status_code == 422


def test_plan_versions_totals_rights_and_tenants(client):
    data = get(client)
    plan = {'budget_version': 0, 'lines': [{'code': 'sales', 'amount': '2000.00'}, {'code': 'cogs', 'amount': '500.00'}, {'code': 'advertising', 'amount': '100.50'}]}
    response = client.put(PATH+'/budget', json=plan); assert response.status_code == 200, response.text
    result = response.json(); totals = {t['key']: t for t in result['totals']}
    assert result['budget'] == {'version': 1, 'lines': {'sales': '2000.00', 'cogs': '500.00', 'advertising': '100.50'}}
    assert totals['net_revenue']['plan'] == '2000.00' and totals['gross_profit']['plan'] == '1500.00' and totals['contribution']['plan'] == '1399.50'
    assert next(r for r in result['rows'] if r['code'] == 'cogs')['plan'] == '500.00'
    assert client.put(PATH+'/budget', json=plan).status_code == 409
    assert client.put(PATH+'/budget', json={'budget_version': 1, 'lines': [{'code': 'nope', 'amount': '1'}]}).status_code == 422
    assert client.put(PATH+'/budget', json={'budget_version': 1, 'lines': [{'code': 'sales', 'amount': 1.5}]}).status_code == 422
    # Replacing the plan removes omitted lines; the fact version is not touched by plans.
    again = client.put(PATH+'/budget', json={'budget_version': 1, 'lines': [{'code': 'sales', 'amount': '1.00'}]}).json()
    assert again['budget']['lines'] == {'sales': '1.00'} and again['version'] == result['version']
    with Session(app.state.engine) as db: assert db.scalar(select(PnlBudgetLine.amount).where(PnlBudgetLine.code == 'sales')) == Decimal('1.00')
    login(client, 'viewer'); assert client.put(PATH+'/budget', json={'budget_version': 2, 'lines': []}).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['finance']}
    assert client.get(PATH).json()['budget'] == {'version': 0, 'lines': {}}


def test_plan_stays_editable_and_visible_for_a_closed_month(client):
    data = saved(client, values(get(client)))
    closed = client.post(PATH+'/close', json={'version': data['version'], 'source_hash': data['source_hash'], 'reason': 'Сверено'})
    assert closed.status_code == 200, closed.text
    result = client.put(PATH+'/budget', json={'budget_version': 0, 'lines': [{'code': 'sales', 'amount': '900.00'}]}).json()
    assert result['status'] == 'closed' and next(r for r in result['rows'] if r['code'] == 'sales')['plan'] == '900.00'
    assert client.get(PATH).json()['budget']['lines'] == {'sales': '900.00'}


def test_period_puts_months_side_by_side_and_sums_confirmed_and_preliminary_values(client):
    data = saved(client, values(get(client)))
    response = client.get('/pnl/period?since=2026-08&until=2026-09'); assert response.status_code == 200, response.text
    period = response.json()
    assert [m['month'] for m in period['months']] == ['2026-08', MONTH]
    assert period['months'][1]['rows']['sales']['amount'] == '1000.12' and period['months'][0]['rows']['sales']['amount'] is None
    assert period['total']['rows']['sales'] == {'amount': None, 'draft_amount': '1000.12', 'complete': False, 'known_count': 1, 'forecast': '1000.12'}
    net = next(t for t in data['totals'] if t['key'] == 'net_profit')
    assert period['total']['totals']['net_profit']['draft_amount'] == net['draft_amount']
    assert client.get('/pnl/period?since=2026-09&until=2026-08').status_code == 422
    assert client.get('/pnl/period?since=2025-01&until=2026-09').status_code == 422
    login(client, 'viewer'); assert client.get('/pnl/period?since=2026-09&until=2026-09').status_code == 403


def cells(content, name):
    with ZipFile(BytesIO(content)) as archive:
        workbook = archive.read('xl/workbook.xml').decode()
        index = workbook.split('name="'+name+'"')[0].count('<sheet ') if 'name="'+name+'"' in workbook else None
        assert index, workbook
        return archive.read(f'xl/worksheets/sheet{index}.xml').decode()


def test_exports_are_numeric_workbooks_and_a_pdf_with_finance_rights(client):
    sources(); saved(client, values(get(client)))
    xlsx = client.get(PATH+'/export.xlsx'); assert xlsx.status_code == 200 and xlsx.headers['content-type'].startswith('application/vnd.openxmlformats')
    sheet = cells(xlsx.content, 'P&amp;L')
    assert '<v>1000.12</v>' in sheet and '<v>-300.01</v>' in sheet and 'Чистая прибыль' in sheet
    assert 'Wildberries' in cells(xlsx.content, 'По площадкам') and 'Налоговый режим' in cells(xlsx.content, 'Основание')
    assert 'Внешняя сверка ожидается' in cells(xlsx.content, 'Основание')
    assert 'Итоговый внешний документ не предоставлен' in cells(xlsx.content, 'Основание')
    period = client.get('/pnl/period/export.xlsx?since=2026-08&until=2026-09'); assert period.status_code == 200
    assert '2026-09' in cells(period.content, 'Динамика')
    assert 'Внешняя сверка ожидается' in cells(period.content, 'Готовность')
    pdf = client.get(PATH+'/export.pdf'); assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF') and pdf.headers['content-type'] == 'application/pdf'
    login(client, 'viewer')
    for path in (PATH+'/export.xlsx', PATH+'/export.pdf', '/pnl/period/export.xlsx?since=2026-09&until=2026-09'): assert client.get(path).status_code == 403


def upload(client, data, note='line:taxes', name='akt.txt'):
    return client.post('/attachments/pnl_month/'+data['id'], json={'object_version': data['version'], 'file_name': name, 'mime_type': 'text/plain',
                       'content_base64': base64.b64encode(('Акт '+name).encode()).decode(), 'note': note})


def test_documents_attach_to_lines_without_changing_the_editor_version(client):
    data = saved(client, values(get(client)))
    response = upload(client, data); assert response.status_code == 201, response.text
    report = client.get(PATH).json()
    assert report['version'] == data['version'] and report['source_hash'] == data['source_hash']
    assert [(a['code'], a['file_name']) for a in report['attachments']] == [('taxes', 'akt.txt')]
    file = report['attachments'][0]['id']
    assert client.get('/attachments/'+file+'/download').content == 'Акт akt.txt'.encode()
    closed = client.post(PATH+'/close', json={'version': report['version'], 'source_hash': report['source_hash'], 'reason': 'Сверено'}).json()
    assert [a['file_name'] for a in closed['attachments']] == ['akt.txt']
    assert upload(client, closed, name='late.txt').status_code == 422
    login(client, 'viewer')
    assert client.get('/attachments/'+file+'/download').status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['finance']}
    assert client.get('/attachments/'+file+'/download').status_code == 404
