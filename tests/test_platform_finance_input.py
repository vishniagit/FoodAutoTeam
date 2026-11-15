from tests.xlsx_golden import golden
"""P14 offline acceptance: real ledger, CAS, payroll, source matching and XLSX."""
import base64
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import socket
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session

from apps.api.main import app as registered_models
from apps.api.domains.platform_v3 import finance, finance_input
from apps.api.security import actor
from apps.api.models import Base, SKU, Audit
from apps.api.opex_models import OpexEntry, CashPayrollGrant, CashMonthlyPlan
from apps.api.services import cash_ledger, platform_snapshots
from apps.api.calculation_models import ProductCostVersion


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **kw):
        raise AssertionError('P14 forbids external connections')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + str(tmp_path / 'p14.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.state.engine = engine
    app.state.user = {'id': 'owner', 'roles': ['head'], 'tenant_id': 'p14', 'demo': False}
    app.dependency_overrides[actor] = lambda: app.state.user
    monkeypatch.setattr(platform_snapshots, 'current_actor', lambda *_: app.state.user)
    app.include_router(finance.router, prefix='/v3')
    app.include_router(finance_input.router, prefix='/v3')
    with Session(engine) as db:
        cash_ledger.seed(db, 'p14')
        from apps.api.workspace_models import Employee
        db.add(Employee(tenant_id='p14', name='P14 Owner', subject='owner', roles=['head']))
        db.add(SKU(id='sku', tenant_id='p14', name='Гранола', code='P14-SKU', category='Еда', cost=Decimal('25.01'), price=100, stock=10))
        db.add(OpexEntry(id='legacy', tenant_id='p14', day=date(2026, 11, 2), amount=Decimal('12.34'), category='Аренда', created_by='owner'))
        db.commit()
    with TestClient(app) as c:
        yield c
    engine.dispose()


def expense(**kw):
    return {'id': str(uuid4()), 'paid_on': '2026-11-02', 'period': '2026-11-01', 'amount': '123.45',
            'account': 'manual', 'kind': 'opex', 'category_code': 'rent', 'counterparty': 'Тест', **kw}


def grant(client):
    with Session(client.app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='p14', subject_hash=sha256(b'owner').hexdigest(), source_ref='test'))
        db.commit()


def test_expenses_crud_cas_confirmation_search_audit(client):
    result = client.get('/v3/expenses?period=2026-11&q=Аренда')
    assert result.status_code == 200 and result.json()['items'][0]['id'] == 'legacy'
    assert client.get('/v3/expenses?period=2000-01').json()['items'] == []
    body = expense()
    created = client.post('/v3/expenses', json=body)
    assert created.status_code == 201, created.text
    row = created.json()
    assert client.post('/v3/expenses', json=body).json()['id'] == row['id']
    updated = client.patch('/v3/expenses/' + row['id'], json={'version': 1, 'amount': '234.56', 'note': 'Исправлено'})
    assert updated.status_code == 200, updated.text
    assert updated.json()['amount'] == '234.56'
    assert client.patch('/v3/expenses/' + row['id'], json={'version': 1, 'note': 'stale'}).status_code == 409
    assert client.delete('/v3/expenses/' + row['id'] + '?version=2').status_code == 422
    assert client.delete('/v3/expenses/' + row['id'] + '?version=1&confirm=true').status_code == 409
    assert client.delete('/v3/expenses/' + row['id'] + '?version=2&confirm=true').status_code == 200
    assert client.get('/v3/expenses?period=2026-11&q=Исправлено').json()['items'] == []
    with Session(client.app.state.engine) as db:
        assert {'cash.created', 'cash.updated', 'cash.deleted'} <= set(db.scalars(select(Audit.action)))


def test_bulk_is_atomic_and_tenant_scoped(client):
    rows = [client.post('/v3/expenses', json=expense()).json() for _ in range(2)]
    body = {'items': [{'id': r['id'], 'version': r['version']} for r in rows], 'category_code': 'services'}
    body['items'][1]['version'] = 9
    assert client.post('/v3/expenses/bulk-category', json=body).status_code == 409
    data = client.get('/v3/expenses?period=2026-11').json()['items']
    assert all(r['version'] == 1 for r in data)
    body['items'][1]['version'] = 1
    result = client.post('/v3/expenses/bulk-category', json=body)
    assert result.status_code == 200, result.text
    assert all(r['category_code'] == 'services' for r in result.json()['items'])
    client.app.state.user = {**client.app.state.user, 'tenant_id': 'other'}
    assert client.delete('/v3/expenses/' + rows[0]['id'] + '?confirm=true&version=2').status_code == 404


def test_plan_cas_payroll_calendar(client):
    identity = str(uuid4())
    body = {'version': 0, 'month': '2026-11', 'category_code': 'rent', 'amount': '1000.01'}
    assert client.put('/v3/finance/plans/' + identity, json=body).status_code == 200
    result = client.get('/v3/finance/calendar?months=2026-11').json()
    assert result['matrix'][0]['plan'] == '1000.01'
    assert result['matrix'][0]['actual'] == '12.34'
    body.update(version=1, amount='1200.02')
    assert client.put('/v3/finance/plans/' + identity, json=body).json()['version'] == 2
    assert client.put('/v3/finance/plans/' + identity, json=body).status_code == 409
    body.update(version=0, category_code='salary')
    assert client.put('/v3/finance/plans/' + str(uuid4()), json=body).status_code == 403
    grant(client)
    salary_id = str(uuid4())
    assert client.put('/v3/finance/plans/' + salary_id, json=body).status_code == 200
    assert client.put('/v3/finance/plans/' + salary_id,
        json={**body, 'version': 1, 'category_code': 'rent'}).status_code == 422
    client.app.state.user = {**client.app.state.user, 'id': 'no-grant'}
    result = client.get('/v3/finance/calendar?months=2026-11').json()
    assert not result['payroll_access'] and all(r['kind'] != 'salary' for r in result['items'])
    assert client.get('/v3/finance/calendar?months=bad').status_code == 422


def cost_payload(**kw):
    return {'expected_version': 0, 'effective_on': '2026-10-01', 'state': 'confirmed', 'unit': 'ед.',
            'source_ref': 'Ручной ввод P14', 'request_key': str(uuid4()),
            'lines': [{'kind': 'product', 'label': 'Закупка', 'quantity': '1', 'unit_price': '30.12', 'unit': 'ед.', 'source_ref': 'Чек P14'}], **kw}


def test_cost_versions_idempotency_stale_and_history(client):
    body = cost_payload()
    result = client.post('/v3/costs/sku/versions', json=body)
    assert result.status_code == 200, result.text
    assert result.json()['unit_cost'] == '30.120000'
    assert client.post('/v3/costs/sku/versions', json=body).json()['unchanged']
    assert client.post('/v3/costs/sku/versions', json=cost_payload()).status_code == 409
    assert client.get('/v3/costs/sku/history').json()['items'][0]['version'] == 1
    assert client.get('/v3/costs/unknown/history').status_code == 404


def cost_file(rows):
    book = Workbook(); sheet = book.active
    sheet.append(['SKU', 'Себестоимость'])
    for r in rows: sheet.append(r)
    out = BytesIO(); book.save(out)
    return {'filename': 'costs.xlsx', 'content': base64.b64encode(out.getvalue()).decode()}


def test_cost_file_preview_atomic_apply_and_retry(client):
    file = cost_file([['P14-SKU', 31.25]])
    preview = client.post('/v3/finance/cost-import/preview', json=file)
    assert preview.status_code == 200, preview.text
    body = {**file, 'preview_hash': preview.json()['preview_hash'], 'request_key': str(uuid4()), 'effective_on': '2026-10-01', 'note': 'Файл P14'}
    result = client.post('/v3/finance/cost-import/apply', json=body)
    assert result.status_code == 200, result.text
    assert client.post('/v3/finance/cost-import/apply', json=body).status_code == 200
    invalid = client.post('/v3/finance/cost-import/preview', json=cost_file([['P14-SKU', '=1+2'], ['unknown', 10]]))
    assert all(r['error'] for r in invalid.json()['items'])
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(ProductCostVersion)) == 1


def statement():
    book = Workbook(); sheet = book.active; sheet.title = 'затраты факт'
    sheet.append(['Месяц', 'Статья', '', 'Контрагент', 'Дата', 'Т-банк расход', 'Т-банк поступления', 'Т-банк кредиты', 'Т-банк остаток'])
    sheet.append(['Ноябрь 2026', '', '', '', '2026-11-01', None, None, None, 1000])
    sheet.append(['Ноябрь 2026', 'аренда', '', 'Тест P14', '2026-11-02', 123.45, None, None, 876.55])
    out = BytesIO(); book.save(out)
    return {'filename': 'statement.xlsx', 'content': base64.b64encode(out.getvalue()).decode()}


def test_statement_preview_apply_dedup_and_history(client):
    grant(client)
    file = statement()
    result = client.post('/v3/finance/imports/preview', json=file)
    assert result.status_code == 200, result.text
    preview = result.json()
    assert preview['operations'] == 1
    path = '/v3/finance/imports/' + preview['id']
    assert client.get(path).json()['rows']
    applied = client.post(path + '/apply', json={'version': preview['version']})
    assert applied.status_code == 200 and applied.json()['created'] == 1, applied.text
    repeat = client.post('/v3/finance/imports/preview', json=file)
    assert repeat.status_code == 200
    p = repeat.json()
    result = client.post('/v3/finance/imports/' + p['id'] + '/apply', json={'version': p['version']})
    assert result.status_code == 200 and result.json().get('created', 0) == 0
    assert client.get('/v3/finance/imports').json()['items']
    client.app.state.user = {**client.app.state.user, 'id': 'no-grant'}
    assert client.get(path).json()['rows'] == []


@pytest.mark.parametrize('role', ['marketplace_manager', 'designer'])
@pytest.mark.parametrize('method,path,body', [
    ('get', '/v3/finance/calendar?months=2026-11', None),
    ('post', '/v3/expenses', expense()),
    ('get', '/v3/costs/sku/history', None),
    ('post', '/v3/finance/imports/preview', {'filename': 'a.xlsx', 'content': 'QQ=='}),
    ('post', '/v3/finance/cost-import/preview', {'filename': 'a.xlsx', 'content': 'QQ=='}),
    ('post', '/v3/finance/export', {'kind': 'expenses', 'months': '2026-11'}),
])
def test_permissions(client, role, method, path, body):
    client.app.state.user['roles'] = [role]
    assert client.request(method, path, json=body).status_code == 403


@pytest.mark.parametrize('kind', ['pnl', 'structure', 'unit', 'expenses', 'calendar'])
def test_exports_numeric_money_dates_conditions(client, kind):
    result = client.post('/v3/finance/export', json={'kind': kind, 'months': '2026-11'})
    assert result.status_code == 200, result.text[:1000]
    book = golden(result, client.app.state.engine, 'platform.finance.exported')
    assert 'Условия выгрузки' in book.sheetnames
    if kind == 'expenses':
        sheet = book.worksheets[0]
        assert sheet.cell(2, 1).is_date
        assert sheet.cell(2, 5).value == -12.34
        assert sheet.cell(2, 5).data_type == 'n' and '₽' in sheet.cell(2, 5).number_format


def test_financial_snapshot_refreshes_after_each_expense_write(client):
    def report():
        response = client.get('/v3/pnl?months=2026-11')
        assert response.status_code == 200, response.text
        return next(r['amount'] for r in response.json()['months'][0]['rows'] if r['code'] == 'company_opex')
    before = Decimal(report())
    created = client.post('/v3/expenses', json=expense()).json()
    assert Decimal(report()) == before + Decimal('123.45')
    client.patch('/v3/expenses/' + created['id'], json={'version':1,'amount':'200.01'})
    assert Decimal(report()) == before + Decimal('200.01')
    client.delete('/v3/expenses/' + created['id'] + '?version=2&confirm=true')
    assert Decimal(report()) == before


def test_linked_source_queue_uses_core_and_no_network(client):
    from apps.api.finance_source_models import FinancialSourceJob
    body = {'name':'Google P14', 'url':'https://docs.google.com/spreadsheets/d/' + 'a'*44 + '/edit'}
    assert client.post('/v3/finance/sources',json=body).status_code == 403
    grant(client)
    result = client.post('/v3/finance/sources',json=body)
    assert result.status_code == 201, result.text
    source = result.json()
    result = client.post('/v3/finance/sources/' + source['id'] + '/sync',json={'version':source['version'],'request_key':str(uuid4())})
    assert result.status_code == 202, result.text
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(FinancialSourceJob)) == 1
    assert client.get('/v3/finance/source-runs/missing/preview').status_code == 404
    assert client.post('/v3/finance/source-runs/missing/apply',json={'source_version':1,'preview_hash':'a'*64,'selected_rows':[],'request_key':str(uuid4())}).status_code == 404


def test_empty_and_invalid_imports_do_not_write(client):
    assert client.get('/v3/costs/sku/history').json()['items'] == []
    assert client.get('/v3/finance/imports/missing').status_code == 404
    assert client.post('/v3/finance/imports/missing/apply',json={'version':1}).status_code == 404
    assert client.post('/v3/finance/cost-import/preview',json={'filename':'bad.xlsx','content':'a???'}).status_code == 422
    assert client.post('/v3/finance/imports/preview',json={'filename':'bad.xlsx','content':'a???'}).status_code == 422
    assert client.post('/v3/expenses/bulk-category',json={'items':[],'category_code':'rent'}).status_code == 422
    assert client.post('/v3/finance/export',json={'kind':'pnl','months':'2026-99'}).status_code == 422


def test_cost_version_updates_unit_margin_and_snapshot(client, monkeypatch):
    from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
    from apps.api.opex_models import CashPolicy
    from apps.api.models import now
    from apps.api.services import calculation_center, pnl
    monkeypatch.setattr(calculation_center, 'business_today', lambda *_: date(2026,10,30))
    monkeypatch.setattr(pnl, 'today', lambda: date(2026,10,30))
    with Session(client.app.state.engine) as db:
        account = Account(tenant_id='p14',provider='wb',account_key='synthetic',label='WB тест',secret_ref='synthetic')
        db.add(account);db.flush()
        offer = Offer(tenant_id='p14',account_id=account.id,external_sku='123',sku_id='sku',unit_factor=1,confirmed_by='owner',article='P14-SKU')
        job = Job(tenant_id='p14',account_id=account.id,stream_id='synthetic',kind='finance',since=date(2026,10,1),until=date(2026,10,29),status='done',next_attempt_at=now())
        db.add_all([offer,job]);db.flush()
        db.add(Fact(tenant_id='p14',account_id=account.id,kind='finance',source_id='sale',external_sku='123',day=date(2026,10,10),category='sale',amount=None,quantity=1,payload_hash='f'*64,job_id=job.id,
                    raw={'nmId':123,'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'retailPriceWithDisc':'1000','forPay':'700','deliveryService':'80'}))
        db.add(Fact(tenant_id='p14',account_id=account.id,kind='prices',source_id='price',external_sku='123',day=date(2026,10,30),category='price',amount=Decimal(1000),quantity=None,raw={},payload_hash='a'*64,job_id='synthetic'))
        db.add(CashPolicy(tenant_id='p14',ads_source='marketplace'));db.commit()
    before = client.get('/v3/finance/unit?month=2026-10').json()['sources']['items'][0]
    assert before['margin'] is not None
    assert client.post('/v3/costs/sku/versions',json=cost_payload()).status_code == 200
    after = client.get('/v3/finance/unit?month=2026-10').json()['sources']['items'][0]
    assert after['unit_cost'] == '30.12' and before['unit_cost'] == '25.01'
    assert Decimal(after['profit']) == Decimal(before['profit']) - Decimal('5.11')
    assert after['margin'] != before['margin']
    exported = client.post('/v3/finance/export',json={'kind':'unit','months':'2026-10'})
    sheet = load_workbook(BytesIO(exported.content)).worksheets[0]
    assert sheet.cell(2,6).value == 30.12
    assert sheet.cell(2,8).value == float(after['profit'])
    assert sheet.cell(2,11).value == (float(after['actual']['profit']) if after['actual']['profit'] is not None else 'нет данных')


def test_export_literal_text_and_filter_exactly_match_journal(client):
    client.post('/v3/expenses',json=expense(note='=SUM(A1:A2)',counterparty='Тест XLSX'))
    body={'kind':'expenses','months':'2026-11','q':'Тест XLSX','category':'rent','review':False}
    screen=client.get('/v3/expenses',params={'period':'2026-11','q':body['q'],'category':'rent','review':'false'}).json()
    result=client.post('/v3/finance/export',json=body)
    assert result.status_code==200
    sheet=load_workbook(BytesIO(result.content)).worksheets[0]
    assert sheet.max_row-1==screen['count']==1
    assert sheet.cell(2,6).value=='=SUM(A1:A2)' and sheet.cell(2,6).data_type=='s'
    assert Decimal(str(sheet.cell(2,5).value))==-Decimal(screen['items'][0]['amount'])
    assert sheet.cell(2, 8).value == 'Расход' and sheet.cell(2, 9).value == 'Операционные расходы'


@pytest.mark.parametrize('method,path,body', [
    ('delete','/v3/expenses/missing?version=1&confirm=true',None),
    ('post','/v3/expenses/bulk-category',{'items':[{'id':'missing','version':1}],'category_code':'rent'}),
    ('get','/v3/finance/imports/missing',None),
    ('post','/v3/finance/imports/missing/apply',{'version':1}),
    ('post','/v3/finance/sources',{'name':'Test P14','url':'https://docs.google.com/spreadsheets/d/'+'a'*44+'/edit'}),
    ('post','/v3/finance/sources/missing/sync',{'version':1}),
    ('get','/v3/finance/source-runs/missing/preview',None),
    ('post','/v3/finance/source-runs/missing/apply',{'source_version':1,'preview_hash':'a'*64,'selected_rows':[],'request_key':str(uuid4())}),
    ('put','/v3/finance/plans/'+str(uuid4()),{'version':0,'month':'2026-11','category_code':'rent','amount':'10'}),
    ('post','/v3/costs/sku/versions',cost_payload()),
    ('post','/v3/finance/cost-import/apply',{'filename':'a.xlsx','content':'QQ==','preview_hash':'a'*64,'request_key':str(uuid4()),'effective_on':'2026-10-01','note':'Test P14'}),
])
def test_write_and_detail_permissions(client,method,path,body):
    client.app.state.user['roles']=['marketplace_manager']
    assert client.request(method,path,json=body).status_code==403


def test_journal_export_sign_direction_purpose_and_pnl_row_types(client):
    with Session(client.app.state.engine) as db:
        db.add(OpexEntry(id='incoming', tenant_id='p14', day=date(2026, 11, 3), period=date(2026, 11, 1),
                         direction='in', kind='other_income', amount=Decimal('1367416.32'),
                         category='Прочие доходы', note='=Формула', counterparty='Покупатель', created_by='owner'))
        db.commit()
    book = golden(client.post('/v3/finance/export', json={'kind': 'expenses', 'months': '2026-11', 'direction': ''}),
                  client.app.state.engine, 'platform.finance.exported')
    rows = list(book.worksheets[0].values)
    assert rows[0][-2:] == ('Направление', 'Назначение')
    incoming = next(r for r in rows[1:] if r[2] == 'Покупатель')
    assert incoming[4] == 1367416.32 and incoming[-2:] == ('Приход', 'Прочие доходы')
    pnl = golden(client.post('/v3/finance/export', json={'kind': 'pnl', 'months': '2026-11'}),
                 client.app.state.engine, 'platform.finance.exported')
    values = list(pnl.worksheets[0].values)
    assert values[0][-2:] == ('Знак', 'Тип строки')
    assert any(r[-2:] == (-1, 'Статья') for r in values[1:])
    assert any(r[-1] == 'Итог' for r in values[1:])
