"""Offline acceptance of the private bank-statement import and payout allocation."""
from base64 import b64encode
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.domains.platform_v3 import bank_statements as bank_api, imports
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact
from apps.api.models import Audit
from apps.api.opex_models import CashImport, OpexEntry
from apps.api.payout_reconciliation_models import BankReceipt, PayoutReconciliationEvent
from apps.api.services import bank_payouts, bank_statement_reader, bank_statements, payouts_v2, platform_myday_inputs
from test_platform_finance_f2 import api
from test_platform_finance_input import client, offline

FIXTURE = Path('apps/platform/e2e/fixtures/bank1-statement.txt')
FIRST = '40702810000000001001'
SECOND = '40702810000000002002'
OTHER = '40702810000000003104'
ACCOUNTS = '/v3/finance/bank-accounts'
PREVIEW = '/v3/finance/bank-statements/preview'


def encoded(data):
    return b64encode(data).decode()


@pytest.fixture
def bank_api_client(api, monkeypatch):
    for router in (bank_api.router, imports.router):
        api.app.include_router(router, prefix='/v3')
    monkeypatch.setattr(bank_statements, 'today', lambda: date(2026, 12, 6))
    return api


def setup_accounts(api):
    accounts = []
    for index, number in enumerate((FIRST, SECOND), 1):
        response = api.post(ACCOUNTS, json={
            'name': f'Счёт {index}', 'bank_name': 'Учебный банк', 'number': number,
            'bank_bic': '000000001', 'currency': 'RUB', 'is_primary': index == 1,
        })
        assert response.status_code == 201, response.text
        assert number not in response.text
        accounts.append(response.json())
    return accounts


def preview(api, content=None):
    value = api.post(PREVIEW, json={'content': encoded(FIXTURE.read_bytes() if content is None else content)})
    assert value.status_code == 200, value.text
    return value.json()


def apply(api, preview):
    return api.post(f'/v3/finance/bank-statements/{preview["id"]}/apply', json={'version': preview['version']})


@pytest.mark.parametrize('encoding', ['utf-8-sig', 'cp1251'])
def test_reader_handles_both_encodings_and_transfer_legs(encoding):
    rows, issues, sections = bank_statement_reader.read(FIXTURE.read_text().encode(encoding))
    assert not issues and len(rows) == 8
    assert set(sections) == {FIRST, SECOND}
    assert [row['direction'] for row in rows if row['number'] == '7'] == ['out', 'in']
    assert [row['day'] for row in rows if row['number'] == '2'] == ['2026-11-17']


def test_bad_files_and_required_fields(bank_api_client):
    api = bank_api_client
    data = FIXTURE.read_text().replace('Номер=1\n', '').encode()
    review = preview(api, data)
    assert any('номер платёжного документа' in row['reason'] for row in review['rows'] if row['reason'])
    for data in (b'garbage', FIXTURE.read_bytes()[:-25]):
        assert api.post(PREVIEW, json={'content': encoded(data)}).status_code == 422
    assert apply(api, review).status_code == 422


@pytest.mark.parametrize('inn,name,purpose,expected', [
    ('7721546864', 'ООО Вайлдберриз', '', 'wb'),
    ('9714053621', 'ООО РВБ', 'Выручка', 'wb'),
    ('7704217370', 'Учебное сокращение', 'Оплата по договору', 'ozon'),
    ('9704254424', 'ООО Яндекс Маркет', 'Выплата', 'ym'),
    ('7736207543', 'ООО Яндекс', 'Выплата', 'ym'),
    ('', 'ООО «Интернет Решения»', 'Перечисление выручки', 'ozon'),
    ('', 'ООО Яндекс Маркет', 'Оплата подписки', None),
    ('0000000000', 'ООО Озон', 'Выплата', None),
    ('9714053621', 'ООО РВБ', 'Возврат займа', None),
])
def test_provider_identity(inn, name, purpose, expected):
    assert bank_statements.provider(inn, name, purpose) == expected


def seed_periods(api, monkeypatch):
    def item(provider, since, until, amount):
        return dict(provider=provider, since=since, until=until, amount=amount,
                    account_id=f'{provider}-main', complete=True, closed=True, without=[])
    rows = [
        item('wb', '2026-10-26', '2026-11-01', '101.11'),
        item('wb', '2026-11-02', '2026-11-08', '200.10'),
        item('wb', '2026-11-09', '2026-11-15', '300.15'),
        item('ozon', '2026-11-01', '2026-11-15', '400.30'),
        item('ozon', '2026-11-16', '2026-11-30', '540.00'),
    ]
    monkeypatch.setattr(payouts_v2, 'overview', lambda *args: {'items': rows})
    with Session(api.app.state.engine) as db:
        db.add(MarketplaceAccount(id='ym-main', tenant_id='p14', provider='ym', account_key='main',
                                  label='Маркет', secret_ref='fixture'))
        db.add(MarketplaceFact(id='ym-order', tenant_id='p14', account_id='ym-main', kind='payments',
            source_id='fixture', external_sku='1', day=date(2026, 11, 18), category='payment',
            raw={'bankOrderId': 'BANK1-YM', 'bankOrderDate': '2026-11-18', 'bankSum': '600.40'},
            amount=Decimal('600.40'), quantity=0, payload_hash=sha256(b'BANK1-YM').hexdigest(), job_id='fixture'))
        db.commit()


def test_statement_reuses_workbook_expense_and_allocates_real_payout_receipts(bank_api_client, monkeypatch):
    api = bank_api_client
    first, second = setup_accounts(api)
    seed_periods(api, monkeypatch)
    assert api.get('/v3/finance/payouts').json()['bank_data_missing'] is True
    with Session(api.app.state.engine) as db:
        db.add(OpexEntry(id='tonya', tenant_id='p14', created_by='owner', account=first['code'],
            day=date(2026, 11, 18), period=date(2026, 11, 1), amount=Decimal('270.50'),
            direction='out', kind='opex', category='Услуги', category_code='services',
            counterparty='Подрядчик по таблице', source_key='tonya-operation', source={'document': 'ТОНЯ ПП'}))
        db.commit()
    review = preview(api)
    assert (review['new'], review['existing'], review['unclear']) == (7, 1, 0)
    assert OTHER not in str(review) and '•••• 3104' in str(review)
    assert api.get('/v3/finance/imports/' + review['id']).status_code == 404
    assert not api.get('/v3/finance/imports').json()['items']
    posted = apply(api, review)
    assert posted.status_code == 200, posted.text
    assert posted.json() == {'created': 7, 'existing': 1, 'unclear': 0, 'matched': 5, 'unchanged': False}
    assert apply(api, review).json()['unchanged']
    assert preview(api)['existing'] == 8
    assert apply(api, preview(api, FIXTURE.read_text().encode('cp1251'))).json()['created'] == 0
    data = api.get('/v3/finance/payouts').json()
    assert data == api.get('/v3/finance/advanced/payouts').json()
    assert data['bank_data_missing'] is False
    matched = [row for row in data['items'] if row['state'] == 'matched']
    assert len(matched) == 5
    assert all(row['receipts'][0]['document'] == bank_payouts.AUTOMATIC for row in matched)
    assert {row['receipts'][0]['amount'] for row in matched if row['provider'] == 'wb'} == {'101.11', '200.10', '300.15'}
    difference = next(row for row in data['items'] if row['amount'] == '540.00')
    suggestion, = difference['suggestions']
    assert suggestion['difference'] == '10.50' and suggestion['bank_review']
    confirmed = api.post(f'/v3/finance/advanced/payouts/ozon/{difference["reconcile_ref"]}/match', json={
        'operation_id': suggestion['id'], 'operation_version': suggestion['version'], 'request_key': str(uuid4()),
    })
    assert confirmed.status_code == 200 and confirmed.json()['state'] == 'mismatch', confirmed.text
    with Session(api.app.state.engine) as db:
        ledger = list(db.scalars(select(OpexEntry).where(OpexEntry.account.in_([first['code'], second['code']]))))
        assert len(ledger) == 8
        assert sorted((row.direction, row.amount) for row in ledger if row.kind == 'transfer') == [
            ('in', Decimal('300')), ('out', Decimal('300'))]
        group = db.scalar(select(BankReceipt).where(BankReceipt.amount_minor == 50025))
        assert group.allocated_minor == 50025
        assert len(db.scalars(select(PayoutReconciliationEvent.id).where(PayoutReconciliationEvent.receipt_id == group.id)).all()) == 2
        audit = list(db.scalars(select(Audit).where(Audit.action.like('cash.bank%'))))
        assert audit
        assert all(FIRST not in str(event.detail) and 'Перечисление выручки' not in str(event.detail) for event in audit)
        assert db.get(CashImport, review['id']).snapshot['bank_statement']['private_file']
        alerts = platform_myday_inputs.collect(db, api.app.state.user, date(2026, 12, 6))['items']
        assert [(row['detail'], row['count']) for row in alerts if row['key'] == 'bank_statement_stale'] == [('Счёт 1', 17)]
    calendar = api.get('/v3/finance/calendar?months=2026-11,2026-12').json()
    assert calendar['forecast']['marketplace_total'] == '0.00'
    rows = {row['code']: row for row in calendar['cashflow']}
    assert rows[first['code']]['months'][0]['income'] == '1201.76'
    assert rows[first['code']]['months'][0]['payments'] == '270.50'


def test_ambiguous_equal_dates_wait_for_manual_match(bank_api_client, monkeypatch):
    api = bank_api_client
    setup_accounts(api)
    seed_periods(api, monkeypatch)
    data = FIXTURE.read_text()
    duplicate_receipt = data[data.index('СекцияДокумент'):data.index('КонецДокумента') + len('КонецДокумента')]
    duplicate_receipt = duplicate_receipt.replace('Номер=1', 'Номер=211')
    duplicate_group = data.split('КонецДокумента\n')[1] + 'КонецДокумента'
    duplicate_group = duplicate_group.replace('Номер=2', 'Номер=212')
    data = data.replace('КонецФайла', duplicate_receipt + '\n' + duplicate_group + '\nКонецФайла')
    result = apply(api, preview(api, data.encode()))
    assert result.status_code == 200, result.text
    row = next(item for item in api.get('/v3/finance/payouts').json()['items'] if item['amount'] == '101.11')
    assert row['state'] == 'unreconciled'
    assert len(row['suggestions']) == 2
    assert all(item['bank_review'] and item['difference'] == '0.00' for item in row['suggestions'])
    first_group = next(item for item in api.get('/v3/finance/payouts').json()['items'] if item['amount'] == '200.10')
    groups = [item for item in first_group['suggestions'] if item.get('periods')]
    assert len(groups) == 2
    suggestion = groups[0]
    request = {'operation_id': suggestion['id'], 'operation_version': suggestion['version'],
               'request_key': str(uuid4()), 'periods': suggestion['periods']}
    path = f'/v3/finance/advanced/payouts/wb/{first_group["reconcile_ref"]}/match'
    confirmed = api.post(path, json=request)
    assert confirmed.status_code == 200 and confirmed.json()['state'] == 'matched', confirmed.text
    assert api.post(path, json=request).json()['unchanged']


@pytest.mark.parametrize('extension', ['csv', 'xlsx'])
def test_tabular_wizard_hides_samples_and_applies_using_same_ledger(bank_api_client, extension):
    api = bank_api_client
    setup_accounts(api)
    headings = ['Дата', 'Сумма', 'Номер счёта', 'Номер платежа', 'Контрагент', 'Счёт контрагента']
    values = ['18.11.2026', '-35,05', FIRST, '0012', f'Подрядчик {OTHER}', OTHER]
    if extension == 'csv':
        content = encoded((';'.join(headings) + '\n' + ';'.join(values)).encode('cp1251'))
    else:
        from apps.api.services.import_wizard import workbook
        content = encoded(workbook([headings, values]))
    file = {'filename': 'bank.' + extension, 'content': content, 'target': 'bank_statement'}
    inspection = api.post('/v3/imports/inspect', json=file)
    assert inspection.status_code == 200, inspection.text
    inspected = inspection.json()
    assert all(not column['samples'] for column in inspected['columns'])
    body = {**file, 'sheet': inspected['sheet'], 'header_row': inspected['header_row'], 'columns': inspected['mapping']}
    review = api.post('/v3/imports/preview', json=body)
    assert review.status_code == 200, review.text
    assert OTHER not in review.text and FIRST not in review.text and review.json()['content'] == ''
    assert review.json()['preview']['rows'][0]['direction'] == 'out'
    assert review.json()['preview']['rows'][0]['number'] == '0012'
    assert apply(api, review.json()['preview']).json()['created'] == 1
    assert api.post('/v3/imports/mapping', json={**body, 'idempotency_key': str(uuid4())}).status_code == 422


def test_permissions_empty_mask_and_account_version(bank_api_client):
    api = bank_api_client
    assert api.get(ACCOUNTS).json() == {'items': []}
    first, second = setup_accounts(api)
    payload = {'name': 'Учебный счёт', 'bank_name': 'Учебный банк', 'bank_bic': '000000002',
               'is_primary': True, 'version': second['version']}
    assert api.patch(ACCOUNTS + '/' + second['code'], json=payload).status_code == 200
    assert api.patch(ACCOUNTS + '/' + second['code'], json=payload).status_code == 409
    items = api.get(ACCOUNTS).json()['items']
    assert [item['number'] for item in items if item['is_primary']] == ['•••• 2002']
    assert api.post(ACCOUNTS, json={**payload, 'number': 'private-validation-string'}).status_code == 422
    assert 'private-validation-string' not in api.post(ACCOUNTS, json={**payload, 'number': 'private-validation-string'}).text
    api.app.state.user['roles'] = ['marketplace_manager']
    assert api.get(ACCOUNTS).status_code == 403
    assert api.post(PREVIEW, json={'content': encoded(FIXTURE.read_bytes())}).status_code == 403
    assert api.post(ACCOUNTS, json={key: value for key, value in payload.items() if key != 'version'}).status_code == 403
    api.app.state.user['roles'] = ['analyst']
    assert api.get(ACCOUNTS).status_code == 200
    assert api.patch(ACCOUNTS + '/' + first['code'], json=payload).status_code == 403
    assert api.post('/v3/finance/bank-statements/none/apply', json={'version': 1}).status_code == 403
