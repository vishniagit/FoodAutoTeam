"""Synthetic financial ledgers: exact plan deltas, no external writes."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from test_api import client, login
from test_expense_structure import setup, START, END
from test_money_v2 import seed, money as source_money
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceAccount as Account, MarketplaceOffer as Offer
from apps.api.calculation_models import CalculationRecord
from apps.api.security import actor
from apps.api.services.expense_scenarios import project

ROOT = '/v2/finance/unit-economics'
PARAMS = {'since': str(START), 'until': str(END), 'provider': 'wb'}


def source(client, **options):
    identity = setup(client, marketplace_ads=True, **options)
    with Session(app.state.engine) as db:
        fact = db.scalar(select(Fact).where(Fact.kind == 'finance', Fact.raw['sellerOperName'].as_string() == 'Продажа'))
        fact.raw = {**fact.raw, 'acquiringFee': '20'}
        db.commit()
    return identity


def body(**overrides):
    return {'expected_id': None, 'request_key': str(uuid4()), 'effective_on': '2027-01-01',
            'source_ref': 'Synthetic future conditions', 'overrides': overrides}


def read(client, mode='fact'):
    response = client.get(ROOT, params={**PARAMS, 'mode': mode})
    assert response.status_code == 200, response.text
    return response.json()


def row(report, identity):
    return next(r for r in report['items'] if r['id'] == identity and r['provider'] == 'wb')


def test_current_unit_uses_all_finance_expenses_and_separates_acquiring(client):
    identity = source(client)
    data = read(client)
    item = row(data, identity)
    details = {r['key']: r for r in item['expense_details']}
    assert item['source_complete'] and item['includes_logistics']
    assert details['commission']['amount'] == '280.00'
    assert details['acquiring']['amount'] == '20.00'
    assert details['ads']['amount'] == '100.00'
    assert item['payout'] == '600.00' and item['profit'] == '500.00'
    assert item['margin'] == 50
    assert sum(Decimal(r['amount']) for r in item['expense_details']) + Decimal(item['payout']) == 1000


def test_same_saved_plan_changes_unit_and_corresponding_expenses_once(client):
    identity = source(client)
    before = row(read(client), identity)
    before_structure = client.get('/v2/finance/structure', params=PARAMS).json()
    with Session(app.state.engine) as db:
        count = db.scalar(select(func.count(Fact.id)))
        product = db.get(SKU, identity)
        price, cost = product.price, product.cost
    payload = body(commission_pct='35', acquiring_pct='2', ads_pct='10')
    saved = client.put(f'{ROOT}/{identity}/wb/plan', json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()['effective_on'] == '2027-01-01'
    after = read(client, 'plan'); item = row(after, identity)
    assert item['payout'] == '530.00' and item['profit'] == '430.00'
    assert item['margin'] == 43
    assert after['impacts']['wb']['total'] == '70.00'
    assert after['scenario'] == {'mode': 'plan', 'configured': 1, 'applied': 1, 'blocked': 0}
    projected = client.get('/v2/finance/structure', params={**PARAMS, 'mode': 'plan'}).json()
    actual_rows = {r['key']: r for r in before_structure['rows']}
    plan_rows = {r['key']: r for r in projected['rows']}
    assert Decimal(plan_rows['commission']['amount']) - Decimal(actual_rows['commission']['amount']) == 70
    assert plan_rows['acquiring']['amount'] == '20.00'
    assert plan_rows['ads_marketplace']['amount'] == '100.00'
    assert Decimal(before_structure['total']['profit_net']) - Decimal(projected['total']['profit_net']) == 70
    assert sum(Decimal(r['amount']) for r in projected['rows']) + Decimal(projected['total']['profit_net']) == 1000
    assert projected['months'] == []
    assert row(read(client), identity)['profit'] == before['profit']
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count(Fact.id))) == count
        product = db.get(SKU, identity)
        assert product.price == price and product.cost == cost


def test_idempotent_retry_conflicts_and_append_only_reset(client):
    identity = source(client); payload = body(commission_pct='35')
    url = f'{ROOT}/{identity}/wb/plan'
    first = client.put(url, json=payload)
    assert first.status_code == 200
    retry = client.put(url, json=payload)
    assert retry.status_code == 200 and retry.json()['unchanged']
    assert retry.json()['id'] == first.json()['id']
    changed = deepcopy(payload); changed['overrides']['commission_pct'] = '36'
    assert client.put(url, json=changed).status_code == 409
    assert client.put(url, json=body(commission_pct='37')).status_code == 409
    clear = body(); clear['expected_id'] = first.json()['id']
    assert client.put(url, json=clear).status_code == 200
    report = read(client, 'plan')
    assert report['scenario']['configured'] == 0 and row(report, identity)['scenario_state'] == 'fact'
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count(CalculationRecord.id)).where(CalculationRecord.kind == 'marketplace_expense_plan')) == 2


@pytest.mark.parametrize('overrides', [{'commission_pct': '101'}, {'commission_pct': '-1'}, {'ads_pct': 'NaN'},
    {'acquiring_pct': 2.5}, {'acquiring_pct': True}, {'logistics_per_unit': '-0.01'}, {'unexpected': '1'}])
def test_rejects_invalid_rates_without_mutating_facts(client, overrides):
    identity = source(client)
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(**overrides)).status_code == 422


def test_bank_advertising_cannot_be_counted_again_as_marketplace_plan(client):
    identity = source(client, source='bank')
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(ads_pct='10')).status_code == 422
    result = client.put(f'{ROOT}/{identity}/wb/plan', json=body(commission_pct='35'))
    assert result.status_code == 200
    projected = client.get('/v2/finance/structure', params={**PARAMS, 'mode': 'plan'}).json()
    rows = {r['key']: r for r in projected['rows']}
    assert rows['ads_marketplace']['amount'] == '0.00'
    assert rows['ads_bank']['amount'] == '15.16'


def test_incomplete_finance_does_not_invent_zero_expenses_or_plan_profit(client):
    identity = source(client)
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(commission_pct='35')).status_code == 200
    with Session(app.state.engine) as db:
        job = db.scalar(select(Job).join(Account, Account.id == Job.account_id).where(Job.kind == 'finance', Account.provider == 'wb'))
        job.status = 'queued'
        db.commit()
    data = read(client, 'plan')
    # The synthetic source has no operational sales to fall back to.
    assert not data['items'] or all(r['profit'] is None for r in data['items'])
    assert data['impacts']['wb']['total'] == '0.00'


def test_unknown_cost_never_becomes_free_profit_in_projection(client):
    identity = source(client)
    with Session(app.state.engine) as db:
        db.get(SKU, identity).cost = Decimal(0); db.commit()
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(commission_pct='35')).status_code == 200
    data = read(client, 'plan'); item = row(data, identity)
    assert item['profit'] is None and item['margin'] is None
    assert data['impacts']['wb']['known'] == '0.00'
    assert data['impacts']['wb']['total'] == '70.00'


def test_permission_and_tenant_boundaries(client):
    identity = source(client)
    login(client, 'designer')
    assert client.get(ROOT, params=PARAMS).status_code == 403
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(commission_pct='35')).status_code == 403
    login(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    assert client.get(ROOT, params=PARAMS).json()['items'] == []
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(commission_pct='35')).status_code == 404


def test_yandex_without_settlement_and_negative_net_units_are_not_estimable():
    item = {'revenue': '1000', 'units': 1, 'expense_groups': {'commission': '200'}, 'fees_complete': False,
            'payout_known': False, 'payout': '0', 'cogs': '100'}
    plan = {'overrides': {'commission_pct': '35'}}
    result = project(item, plan, mode='plan', complete=True, ads_allowed=True)
    assert result['state'] == 'blocked' and result['payout'] is None and result['profit'] is None
    assert all(d['amount'] is None for d in result['details'])
    item.update(revenue='-1000', units=-1, fees_complete=True, payout_known=True)
    assert project(item, plan, mode='plan', complete=True, ads_allowed=True)['state'] == 'blocked'


def test_unknown_pack_factor_does_not_default_cost_or_per_unit_profit_to_one(client):
    identity = source(client)
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).join(Account, Account.id == Offer.account_id).where(Offer.sku_id == identity, Account.provider == 'wb'))
        offer.unit_factor = None; db.commit()
    item = row(read(client), identity)
    assert item['units'] is None and item['cost'] is None
    assert item['payout'] is None and item['profit'] is None


def test_ozon_service_correction_is_classified_and_reconciles_with_its_sign():
    from apps.api.services.money_v2 import ozon_operations
    raw = {'total_amount': {'amount': '8658'}, 'non_item_fee': {'type_id': 57, 'accrued': {'amount': '8658'}}}
    total, parts, sold = ozon_operations(raw)
    assert total == 8658 and parts == [('', 'compensation', Decimal('8658'))] and sold == []
    raw['total_amount']['amount'] = '-10'; raw['non_item_fee']['accrued']['amount'] = '-10'
    assert ozon_operations(raw)[1] == [('', 'compensation', Decimal('-10'))]


def test_ozon_plan_preserves_shared_advertising_credits_and_exact_net_payout(client):
    posting = {'total_amount': source_money('1105'), 'posting': {'products': [{'sku': 456, 'quantity': 2,
        'commission': {'sale_amount': source_money('2000'), 'sale_commission': source_money('-800')},
        'delivery': {'services': [{'type_id': 32, 'accrued': source_money('-100')}]}}]}}
    acquiring = {'total_amount': source_money('-20'), 'item_fees': {'fees': [{'sku': 456, 'fees': [{'type_id': 1, 'accrued': source_money('-20')}]}]}}
    shared = {'total_amount': source_money('-50'), 'non_item_fee': {'type_id': 41, 'accrued': source_money('-50')}}
    identity = seed([('ozon', 'finance', '', END, 'unclassified', None, None, raw) for raw in [posting, acquiring, shared]], START, END)
    with Session(app.state.engine) as db:
        db.get(SKU, identity).cost = Decimal(100); db.commit()
    login(client)
    params = {**PARAMS, 'provider': 'ozon'}
    before = client.get(ROOT, params=params).json()
    item = next(r for r in before['items'] if r['id'] == identity)
    assert item['period_profit'] == '885.00' and item['units'] == 2
    payload = body(commission_pct='45', acquiring_pct='2', logistics_per_unit='60')
    response = client.put(f'{ROOT}/{identity}/ozon/plan', json=payload)
    assert response.status_code == 200, response.text
    after = client.get(ROOT, params={**params, 'mode': 'plan'}).json()
    item = next(r for r in after['items'] if r['id'] == identity)
    assert item['period_profit'] == '745.00' and item['profit'] == '372.50'
    assert after['impacts']['ozon']['total'] == '140.00'
    assert after['shared'] == before['shared']
    assert item['expense_details'][-1]['key'] != 'wb_estimate'


def test_plan_export_is_explicitly_labelled_and_uses_the_same_expense_amounts(client):
    from apps.api.services.calculation_import import read_file
    identity = source(client)
    assert client.put(f'{ROOT}/{identity}/wb/plan', json=body(commission_pct='35')).status_code == 200
    response = client.get('/v2/finance/structure.xlsx', params={**PARAMS, 'mode': 'plan'})
    assert response.status_code == 200
    assert 'expense-structure-plan.xlsx' in response.headers['content-disposition']
    book = read_file(response.content, 'plan.xlsx')
    values = [str(c.get('v')) for s in book['sheets'] for r in s['rows'] for c in r['cells']]
    assert 'Плановые расходы — расчётный сценарий' in values
    assert '350.00' in values
