"""Current read calculations must not certify unknown marketplace pack sizes."""
import csv
from decimal import Decimal
from io import StringIO

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from test_api import client, login
from test_stock_signals_v2 import seed as prices_source
from test_today_metrics import END, test_stock_history_uses_only_successful_captures_of_that_day as stock_source
from test_wb_finance_v2 import request as wb_request, row, source as wb_source
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer


@pytest.mark.parametrize('factor', [None, 2])
def test_daily_stock_risk_is_unknown_for_unconfirmed_pack(client, factor):
    stock_source(client)
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = factor, None
        db.commit()
    result = client.get('/v2/me/metrics', params={'until': str(END)}).json()['stock']['daily'][-1]
    assert result['value'] is None and result['unknown_products'] == 1


def test_calculation_actuals_do_not_fill_unknown_pack_with_zero_or_a_rate(client):
    sku = prices_source([], [('wb', 1, 1, {'priceWithDisc': 100, 'forPay': 80})])
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = 2, None
        db.commit()
    login(client)
    result = client.get(f'/calculation-center/products/{sku}/facts?channel=wb').json()
    assert not result['complete'] and result['units'] is None and result['calendar_daily_average'] is None
    assert all(p['units'] is None for p in result['observations'])
    assert result['next_action']['label'] == 'Проверить комплектацию'


@pytest.mark.parametrize('factor', [None, 2])
def test_procurement_document_stock_check_requires_confirmed_units(client, factor):
    from test_procurement_parameters import facts, evidence, capture, today, timedelta
    sku, _, ozon = facts(client)
    day = today()-timedelta(days=1)
    evidence(sku, day); capture(ozon, day, 8)
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.sku_id == sku, Offer.external_sku == '456'))
        offer.unit_factor, offer.confirmed_by = factor, None
        db.commit()
    login(client)
    response = client.get('/v2/supply/parameters/stock-check')
    assert response.status_code == 200, response.text
    item = response.json()['items'][0]
    assert item['state'] == 'unknown' and item['api_stock'] is item['difference'] is None
    assert 'Не подтверждены единицы' in item['reason']


def test_positive_unconfirmed_factor_remains_a_gap_in_all_quality_views(client):
    from apps.api.services.attention_v2 import gaps
    from apps.api.services.marketplace_work import account_key
    sku = prices_source([], [('wb', 1, 1, {})])
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = 2, None
        account = Account(tenant_id='demo', provider='ym', account_key=account_key('ym'), label='Маркет', secret_ref='env:synthetic')
        db.add(account); db.flush()
        db.add(Offer(tenant_id='demo', account_id=account.id, external_sku='A', sku_id=sku, unit_factor=2, confirmed_by=None))
        db.commit()
        assert any('упаковка в карточке площадки' in g.get('detail', '') for g in gaps(db, {'tenant_id': 'demo', 'roles': ['head']})[sku])
    login(client)
    quality = client.get('/marketplace-work/analytics?kind=quality&provider=wb')
    assert quality.status_code == 200, quality.text
    assert quality.json()['rows'][0]['packaging'] == 'Требует проверки'
    yandex = client.get('/marketplace-work/yandex/overview')
    assert yandex.status_code == 200, yandex.text
    assert not yandex.json()['products'][0]['unit_factor_confirmed']


@pytest.mark.parametrize('factor', [None, 2])
def test_prices_keep_reported_amounts_but_hide_unconfirmed_derived_profit(client, factor):
    sku = prices_source([], [('wb', 1, 1, {'priceWithDisc': 100, 'finishedPrice': 90, 'forPay': 80})])
    with Session(app.state.engine) as db:
        db.get(SKU, sku).cost = Decimal(20)
        offer = db.scalar(select(Offer).where(Offer.sku_id == sku, Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = factor, None
        db.commit()
    login(client)
    result = next(p for p in client.get('/v2/sales/prices').json()['items'] if p['id'] == sku)
    assert (result['seller_price'], result['buyer_price'], result['payout']) == ('100', '90', '80')
    assert result['unit_cost'] == '20.00'
    assert result['cost'] is result['profit'] is result['margin'] is None
    assert not result['unit_factor_confirmed']
    assert result['next_action'] == {'label': 'Проверить комплектацию', 'href': f'/products/{sku}/channels'}


def test_legacy_reconciled_ledger_keeps_raw_count_separate_from_unknown_conversion(client):
    from apps.api.services.marketplace_reports import today
    from datetime import timedelta
    sku = prices_source([], [('wb', 1, 1, {})])
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = 2, None
        db.commit()
    login(client)
    day = str(today()-timedelta(days=1))
    response = client.get('/marketplace-work/profit', params={'since': day, 'until': day})
    assert response.status_code == 200, response.text
    item = next(p for p in response.json()['products'] if p['sku_id'] == sku)
    assert item['units'] is None and item['offer_units'] == 1 and not item['unit_basis_known']
    assert item['units_basis'] == 'internal_product_units'


@pytest.mark.parametrize('different_account', [False, True])
def test_price_rows_keep_each_cabinet_and_pack_cost_separate(client, different_account):
    sku = prices_source([], [('wb', 1, 1, {'priceWithDisc': 100, 'finishedPrice': 100, 'forPay': 80})])
    with Session(app.state.engine) as db:
        db.get(SKU, sku).cost = Decimal(20)
        first = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        first.unit_factor, first.confirmed_by = 1, 'synthetic-confirmation'
        account_id = first.account_id
        if different_account:
            account = Account(tenant_id='demo', provider='wb', account_key='second', label='Второй кабинет', secret_ref='env:synthetic')
            db.add(account); db.flush(); account_id = account.id
        second = Offer(tenant_id='demo', account_id=account_id, external_sku='321', sku_id=sku,
                       unit_factor=2, confirmed_by='synthetic-confirmation')
        db.add(second)
        fact = db.scalar(select(Fact).where(Fact.kind == 'sales'))
        db.add(Fact(tenant_id='demo', account_id=account_id, kind='sales', source_id='second-pack', external_sku='321',
                    day=fact.day, category='sale', quantity=1, amount=200, raw={'priceWithDisc': 200, 'finishedPrice': 200, 'forPay': 160},
                    payload_hash='2'*64, job_id=fact.job_id))
        db.commit()
    login(client)
    results = [p for p in client.get('/v2/sales/prices').json()['items'] if p['id'] == sku]
    assert len(results) == 2 and len({p['offer_id'] for p in results}) == 2
    by_external = {p['external_sku']: p for p in results}
    assert [(by_external[e]['seller_price'], by_external[e]['cost'], by_external[e]['profit']) for e in ('123', '321')] == [
        ('100', '20.00', '60'), ('200', '40.00', '120')]
    assert all(p['unit_cost'] == '20.00' and p['unit_factor_confirmed'] for p in results)
    assert len({p['account_id'] for p in results}) == (2 if different_account else 1)


@pytest.mark.parametrize('factor', [None, 2])
def test_wb_settlement_keeps_raw_money_and_unknown_cost_across_all_views(client, factor):
    sku, _, _ = wb_source([row()])
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.sku_id == sku, Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = factor, None
        original = [(f.id, f.raw, f.amount, f.quantity, f.payload_hash) for f in db.scalars(select(Fact))]
        db.commit()
    data = wb_request(client).json()
    assert data['ready'] and data['quality']
    assert (data['total']['revenue'], data['total']['payout'], data['total']['sold']) == ('1000.00', '700.00', 1)
    for value in [data['total'], *data['daily'], *data['weeks'], *data['products'], data['reports'][0]['total']]:
        assert value['cogs'] is value['profit'] is value['margin'] is None
        assert not value['cost_complete'] and not value['unit_basis_known']
    exported = wb_request(client, '/v2/finance/wb/export', kind='products')
    values = list(csv.reader(StringIO(exported.text.lstrip('\ufeff')), delimiter=';'))[1]
    assert values[7:10] == ['', '', '']
    with Session(app.state.engine) as db:
        assert [(f.id, f.raw, f.amount, f.quantity, f.payload_hash) for f in db.scalars(select(Fact))] == original


def test_financial_unknown_quantity_propagates_to_expense_structure_and_scenario(client):
    from test_expense_scenarios import source, body, PARAMS, ROOT
    sku = source(client)
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.sku_id == sku, Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = 2, None
        db.commit()
    structure = client.get('/v2/finance/structure', params=PARAMS)
    assert structure.status_code == 200, structure.text
    actual = structure.json()
    assert actual['total']['units'] is None and all(r['per_unit'] is None for r in actual['rows'])
    for row_value in actual['rows']:
        for part in row_value.get('providers', []):
            if part['provider'] == 'wb': assert part['units'] is None and part['per_unit'] is None
    saved = client.put(f'{ROOT}/{sku}/wb/plan', json=body(logistics_per_unit='30'))
    assert saved.status_code == 200, saved.text
    scenario = client.get(ROOT, params={**PARAMS, 'mode': 'plan'})
    assert scenario.status_code == 200, scenario.text
    item = next(p for p in scenario.json()['items'] if p['id'] == sku)
    assert item['units'] is item['profit'] is None and item['scenario_state'] == 'blocked'
    planned_structure = client.get('/v2/finance/structure', params={**PARAMS, 'mode': 'plan'})
    assert planned_structure.status_code == 200, planned_structure.text
    assert planned_structure.json()['total']['units'] is None


@pytest.mark.parametrize('second_confirmed', [True, False])
def test_financial_mixed_pack_conversion_precedes_aggregation(client, second_confirmed):
    sku, account, job = wb_source([row()])
    with Session(app.state.engine) as db:
        first = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        first.unit_factor, first.confirmed_by = 1, 'synthetic-confirmation'
        db.add(Offer(tenant_id='demo', account_id=account, external_sku='321', sku_id=sku, unit_factor=2,
                     confirmed_by='synthetic-confirmation' if second_confirmed else None))
        fact = db.scalar(select(Fact).where(Fact.kind == 'finance'))
        db.add(Fact(tenant_id='demo', account_id=account, kind='finance', source_id='second-pack', external_sku='321', day=fact.day,
                    category='unclassified', raw=row(2, nmId=321, retailPriceWithDisc=2000, forPay=1400),
                    payload_hash='2'*64, job_id=job))
        day = str(fact.day); db.commit()
    login(client)
    response = client.get('/v2/finance/overview', params={'since': day, 'until': day})
    assert response.status_code == 200, response.text
    data = response.json(); item = next(p for p in data['products'] if p['id'] == sku)
    assert item['offer_units'] == 2 and Decimal(item['revenue']) == 3000 and Decimal(item['payout']) == 2100
    if second_confirmed:
        assert item['units'] == 3 and Decimal(item['cogs']) == 300 and Decimal(item['profit']) == 1800
    else:
        assert item['units'] is item['cogs'] is item['profit'] is None and not item['unit_basis_known']
        assert next(p for p in data['providers'] if p['provider'] == 'wb')['units'] is None
