"""Synthetic-only expense amounts; no payroll or statement fixtures from users."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
import pytest
from sqlalchemy.orm import Session
from test_api import client, login
from test_money_v2 import seed, wb_rows
from test_cash_ledger import create
from apps.api.main import app
from apps.api.models import SKU
from apps.api.opex_models import CashPolicy, CashPayrollGrant, OpexEntry
from apps.api.security import actor

START, END = date(2026, 1, 1), date(2026, 1, 31)
URL = f'/v2/finance/structure?since={START}&until={END}'


def setup(client, *, ledger=True, source='marketplace', estimate=False, missing=False, marketplace_ads=False):
    rows = [('wb', 'sales', '123', END, 'sale', Decimal('1000'), 1, {'forPay': '700'})] if estimate else wb_rows(END)[:1]
    if missing: rows.append(('wb', 'sales', 'unknown', END, 'sale', Decimal('200'), 1, {'forPay': '150'}))
    if marketplace_ads: rows.append(wb_rows(END)[-1])
    sku = seed(rows, START, END, wb_finance=not estimate)
    with Session(app.state.engine) as db:
        db.get(SKU, sku).cost = Decimal('100')
        db.add(CashPolicy(tenant_id='demo', ads_source=source))
        if ledger:
            # Every value and label in this file is synthetic.
            for code, kind, value in [('rent', 'opex', '50.11'), ('salary', 'salary', '30.12'), ('delivery', 'opex', '20.13'),
                                      ('tax', 'tax', '10.14'), ('interest', 'financial_expense', '5.15'), ('ads', 'opex', '15.16'),
                                      ('production', 'cogs_payment', '2000'), ('transfer', 'transfer', '3000'), ('financing', 'financing', '4000')]:
                db.add(OpexEntry(id=str(uuid4()), tenant_id='demo', day=END, period=START,
                    amount=Decimal(value), direction='out', kind=kind, category_code=code, category='Synthetic', created_by='test'))
        db.commit()
    login(client)
    return sku


def get(client, suffix=''):
    response = client.get(URL+suffix)
    assert response.status_code == 200, response.text
    return response.json()


def test_complete_structure_balances_to_kopeck_and_omits_cash_movements(client):
    setup(client)
    report = get(client)
    assert report['quality'] == []
    assert sum(Decimal(r['amount']) for r in report['rows'])+Decimal(report['total']['profit_net']) == Decimal('1000.00')
    assert Decimal(report['total']['profit_net']) == Decimal('494.49')
    # With every source complete, the known result is the same full result.
    assert report['total']['profit_net_known'] == report['total']['profit_net']
    assert not {'production', 'transfer', 'financing', 'cogs_payment'} & {r['key'] for r in report['rows']}
    assert report['total']['tax_payments_reference']=='10.14'
    assert not any(r['key']=='tax' for r in report['rows'])
    assert not report['partial']
    assert report['previous']['until'] == '2025-12-31'
    assert all('previous_share' in r for r in report['rows'])


def test_payroll_combined_without_grant_but_total_identical_with_personal_grant(client):
    setup(client)
    public = get(client)
    assert not any('salary' in r['key'] or 'Зарплат' in r['label'] for r in public['rows'])
    assert next(r for r in public['rows'] if r['key'] == 'team_other')['amount'] == '80.23'
    with Session(app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='demo', subject_hash=sha256(b'synthetic-owner').hexdigest(), source_ref='synthetic'))
        db.commit()
    app.dependency_overrides[actor] = lambda: {'id': 'synthetic-owner', 'tenant_id': 'demo', 'roles': ['admin'], 'demo': False}
    private = get(client)
    assert private['payroll_access'] and any('salary' in r['key'] for r in private['rows'])
    assert private['total'] == public['total']


@pytest.mark.parametrize('code,source,private_total,net', [
    ('delivery', 'marketplace', '100.36', '494.49'),
    ('ads', 'marketplace', '80.23', '494.49'),
    ('ads', 'bank', '95.39', '479.33'),
])
def test_historically_private_salary_stays_combined_after_reclassification(client, code, source, private_total, net):
    from sqlalchemy import select
    from apps.api.cash_audit_models import CashEntryRevision
    setup(client, source=source)
    with Session(app.state.engine) as db:
        row = db.scalar(select(OpexEntry).where(OpexEntry.tenant_id == 'demo', OpexEntry.category_code == code))
        db.add(CashEntryRevision(tenant_id='demo', entry_id=row.id, entry_version=1,
            snapshot={'kind':'salary','category_code':'salary'}, actor_hash='0'*64))
        db.commit()
    data = get(client)
    key = 'ledger_delivery' if code == 'delivery' else 'ads_bank'
    assert next(r for r in data['rows'] if r['key'] == key)['amount'] == '0.00'
    assert next(r for r in data['rows'] if r['key'] == 'team_other')['amount'] == private_total
    assert data['total']['profit_net'] == net


@pytest.mark.parametrize('source', ['bank', 'marketplace', 'both', 'unresolved'])
def test_advertising_policy_deducts_only_selected_source(client, source):
    setup(client, source=source, marketplace_ads=True)
    data = get(client)
    ads = {r['key']: r for r in data['rows'] if r['group'] == 'promotion'}
    journal = source in ('bank', 'both')
    assert ads['ads_bank']['amount'] == ('15.16' if journal else '0.00')
    assert ads['ads_bank']['included'] is journal
    assert ads['ads_marketplace']['amount'] == ('0.00' if source == 'bank' else '100.00')
    assert data['total']['profit_net_known'] == {'bank': '479.33', 'both': '379.33'}.get(source, '394.49')
    assert ('ads_source' in {q['key'] for q in data['quality']}) is (source == 'unresolved')


def test_empty_journal_unknown_and_foreign_rows_are_never_counted(client):
    setup(client, ledger=False)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(id=str(uuid4()), tenant_id='other', day=END, period=START, amount=Decimal('99.99'),
                        category_code='rent', kind='opex', category='Foreign', created_by='test'))
        db.commit()
    data = get(client)
    assert data['total']['profit_net'] is None
    assert all(r['amount'] is None for r in data['rows'] if r['source'] == 'журнал')
    app.dependency_overrides[actor] = lambda: {'id': 'foreign', 'tenant_id': 'other-empty', 'roles': ['head'], 'demo': False}
    foreign = get(client)
    assert foreign['total']['revenue'] == '0.00' and not any(r['amount'] not in (None, '0.00') for r in foreign['rows'])


def test_partial_month_matrix_missing_cost_and_wb_estimate(client):
    setup(client, estimate=True, missing=True)
    data = get(client, '&months=6')
    assert len(data['months']) == 6
    rows = {r['key']: r for r in data['rows']}
    assert rows['commission']['amount'] == '0.00' and rows['wb_estimate']['amount'] == '350.00'
    assert rows['wb_estimate']['estimate'] and not rows['wb_estimate']['complete']
    assert not rows['cogs']['complete'] and data['total']['profit_net'] is None
    assert Decimal(data['total']['profit_net_known']) == Decimal('494.49')
    partial = client.get('/v2/finance/structure?since=2026-01-01&until=2026-01-21&months=6').json()
    assert partial['partial'] and partial['months'][-1]['partial']
    assert 'partial_accrual' in {q['key'] for q in partial['quality']}


def test_known_profit_after_opex_keeps_missing_product_and_partial_month_unknown(client):
    setup(client, estimate=True, missing=True)
    data = client.get(f'/v2/finance/overview?since={START}&until={END}').json()['total']
    assert data['profit_after_opex'] is None
    assert Decimal(data['profit_after_opex_known']) == Decimal(data['profit_known'])-Decimal(data['opex']) == Decimal('499.64')
    assert data['cost_missing_count'] == 1
    data = client.get('/v2/finance/overview?since=2026-01-01&until=2026-01-21').json()['total']
    assert data['profit_after_opex_known'] is None and data['accrual_compatible_window'] is False
    assert data['opex_prorated'] == '67.99'


def test_unclassified_review_union_is_not_counted_twice_and_plans_ignored(client):
    setup(client)
    create(client, paid_on=str(END), period=str(START), kind='unclassified', category_code='', amount='12.34')
    create(client, paid_on=str(END), period=str(START), amount='987.65', planned=True)
    data = get(client)
    row = next(r for r in data['rows'] if r['key'] == 'unclassified')
    assert row['amount'] == '12.34' and row['count'] == row['review_count'] == 1
    assert data['total']['profit_net'] is None
    assert data['total']['profit_net_known']=='494.49'  # Unknown cash is a gap, never a made-up expense.
    assert row['included'] is False
    gap = next(q for q in data['quality'] if q['key'] == 'unclassified')
    assert gap['count'] == 1 and 'tab=review' in gap['href']
    login(client, 'buyer')
    assert client.get(URL).status_code == 403
    login(client)
    assert client.get(URL+'&months=13').status_code == 422
    assert client.get('/v2/finance/structure?since=0001-01-01&until=0001-01-02').status_code == 422


def test_structure_xlsx_contains_literal_table_matrix_and_no_hidden_payroll(client):
    from io import BytesIO
    from zipfile import ZipFile
    from xml.etree import ElementTree as ET
    setup(client)
    response=client.get('/v2/finance/structure.xlsx?since=2026-01-01&until=2026-01-31&months=6')
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    with ZipFile(BytesIO(response.content)) as book:
        text=' '.join(book.read(name).decode() for name in book.namelist() if name.endswith('.xml'))
        assert 'Месяцы' in text and 'Команда и прочие операционные' in text and '80.23' in text
        assert 'Зарплата' not in text and 'salary' not in text
        for name in book.namelist():
            if name.endswith('.xml'):
                assert not ET.fromstring(book.read(name)).findall('.//{*}f')
    login(client,'buyer')
    assert client.get('/v2/finance/structure.xlsx').status_code==403


def test_group_shares_with_net_add_to_one_hundred_and_provider_comparison_exists(client):
    setup(client)
    data=get(client)
    groups=[g for g in data['group_totals'] if g['key']!='business']
    assert abs(sum(Decimal(g['share']) for g in groups)+Decimal(data['total']['profit_net_share'])-100)<Decimal('.00001')
    assert 'office' not in {g['key'] for g in groups}
    p=next(p for p in next(r for r in data['rows'] if r['key']=='commission')['providers'] if p['provider']=='wb')
    assert Decimal(p['per_unit'])==300 and 'previous_share' in p


def test_both_advertising_sources_are_separate_spends_in_pnl_and_overview(client):
    # Marketplace deductions (100.00) and journal advertising (15.16) are different money.
    from apps.api.services import pnl_sources, money_v2
    from apps.api.pnl_schemas import PnlSettings
    setup(client, source='both', marketplace_ads=True)
    user = {'id': 'synthetic', 'tenant_id': 'demo', 'roles': ['admin']}
    with Session(app.state.engine) as db:
        rows = pnl_sources.automatic(db, user, START, END, PnlSettings(business_expenses_confirmed=True))['rows']
        ads = rows['advertising']
        assert ads['amount'] == '115.16' and ads['complete']
        assert ads['details'][-1] == {'label': 'Журнал расходов: реклама бизнеса', 'amount': '15.16',
                                      'note': 'Блогеры, соцсети и другая реклама вне удержаний площадок'}
        assert not any(i['code'] == 'ads_source' for i in ads['issues'])
        total = money_v2.finance(db, user, START, END)['total']
        assert total['ads_adjustment'] == '0.00' and total['opex'] == '115.52'
