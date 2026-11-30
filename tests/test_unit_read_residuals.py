"""Current read calculations must not certify unknown marketplace pack sizes."""
import csv
from decimal import Decimal
from io import StringIO

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from test_api import client, login
from test_stock_signals_v2 import seed as prices_source
from test_wb_finance_v2 import request as wb_request, row, source as wb_source
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer


def test_calculation_actuals_do_not_fill_unknown_pack_with_zero_or_a_rate(client):
    sku = prices_source([], [('wb', 1, 1, {'priceWithDisc': 100, 'forPay': 80})])
    with Session(app.state.engine) as db:
        offer = db.scalar(select(Offer).where(Offer.external_sku == '123'))
        offer.unit_factor, offer.confirmed_by = 2, None
        db.commit()
    login(client)
    result = client.get(f'/v3/finance/advanced/calculations/products/{sku}/facts?channel=wb').json()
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
    response = client.get('/v3/supply/procurement/parameters/stock-check')
    assert response.status_code == 200, response.text
    item = response.json()['items'][0]
    assert item['state'] == 'unknown' and item['api_stock'] is item['difference'] is None
    assert 'Не подтверждены единицы' in item['reason']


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
    with Session(app.state.engine) as db:
        assert [(f.id, f.raw, f.amount, f.quantity, f.payload_hash) for f in db.scalars(select(Fact))] == original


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
