"""Offer packs must be confirmed before inventory or recommendations claim product units."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from test_api import client, login
from test_stock_signals_v2 import seed
from test_pipeline_launch_v2 import history
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceAccount as Account
from apps.api.services.marketplace_reports import today as today
from apps.api.services import money_v2, turnover_v2, workspace_signals


def unset(db, sku, factor=None):
    for offer in db.scalars(select(Offer).where(Offer.sku_id == sku)):
        offer.unit_factor = factor
        offer.confirmed_by = None


@pytest.mark.parametrize('factor', [None, 0, 2])
def test_unconfirmed_pack_keeps_raw_stock_but_not_converted_totals_or_days(client, factor):
    sku = seed([('W1', 'Москва', 'POPULAR', 100)], [('ozon', d, 1, {}) for d in range(1, 29)])
    with Session(app.state.engine) as db:
        unset(db, sku, factor)
        db.commit()
    login(client)
    stock = client.get('/v2/supply/stock').json()
    row = next(p for p in stock['products'] if p['id'] == sku)
    assert row['available'] is None and row['daily'] is None and row['days'] is None
    assert row['status'] == 'unknown' and not row['quantity_complete'] and not row['unit_factor_confirmed']
    assert row['offers'][0]['available_offer_units'] == 100
    assert row['next_action']['label'] == 'Проверить комплектацию'
    assert row['regions'][0]['available'] is None and stock['clusters'][0]['available'] is None
    result = client.get('/v2/supply/turnover').json()
    value = next(i for i in result['items'] if i['id'] == sku)
    assert value['band'] == 'unknown' and value['price'] is None and value['value'] is None
    assert result['units'] is None and result['value'] is None and not result['value_known']
    assert result['can_value'] and result['known_value'] == '0'
    assert client.get('/v2/sales/signals').json()['stockouts'] == []


def mixed(db, sku, *, separate_account=False):
    first = db.scalar(select(Offer).join(Account, Account.id == Offer.account_id).where(Offer.sku_id == sku, Account.provider == 'ozon'))
    account_id = first.account_id
    if separate_account:
        account = Account(tenant_id='demo', provider='ozon', account_key='second', label='Другой кабинет', secret_ref='test')
        db.add(account); db.flush(); account_id = account.id
    first.unit_factor = 1; first.confirmed_by = 'local:owner'
    for fact in db.scalars(select(Fact).where(Fact.account_id == first.account_id, Fact.kind == 'sales')):
        fact.amount = Decimal(100)
    second = Offer(tenant_id='demo', account_id=account_id, external_sku='second-pack', sku_id=sku,
                   unit_factor=2, confirmed_by='local:owner', name='Набор из двух')
    db.add(second); db.flush()
    for kind, category, amount, quantity in [('stocks', 'available_stock_count', None, 1), ('sales', 'sale', Decimal(200), 1)]:
        db.add(Fact(tenant_id='demo', account_id=account_id, external_sku=second.external_sku, kind=kind,
                    category=category, amount=amount, quantity=quantity, day=today()-timedelta(days=1) if kind == 'sales' else today(),
                    source_id=str(uuid4()), warehouse='W2', raw={'cluster_name': 'Москва'}, payload_hash='0'*64, job_id='synthetic'))
    db.commit()
    return second.id


@pytest.mark.parametrize('separate_account', [False, True])
def test_stock_sale_price_uses_each_offer_before_aggregation_and_not_offer_order(client, monkeypatch, separate_account):
    sku = seed([('W1', 'Москва', 'POPULAR', 1)], [('ozon', 1, 1, {})])
    with Session(app.state.engine) as db:
        mixed(db, sku, separate_account=separate_account)
    login(client)
    result = client.get('/v2/supply/turnover').json()
    row = next(i for i in result['items'] if i['id'] == sku and i['provider'] == 'ozon')
    assert row['available'] == 3 and row['price'] == '100' and row['value'] == '300'
    original = money_v2.catalog
    def reversed_catalog(db, tenant):
        offers, skus, photos = original(db, tenant)
        return dict(reversed(list(offers.items()))), skus, photos
    monkeypatch.setattr(money_v2, 'catalog', reversed_catalog)
    again = client.get('/v2/supply/turnover').json()
    second = next(i for i in again['items'] if i['id'] == sku and i['provider'] == 'ozon')
    assert second['price'] == row['price'] and second['value'] == row['value']


def test_return_converts_the_returned_pack_before_net_average(client):
    sku = seed([('W1', 'Москва', 'POPULAR', 1)], [('ozon', 1, 1, {})])
    with Session(app.state.engine) as db:
        second_id = mixed(db, sku)
        second = db.get(Offer, second_id)
        db.add(Fact(tenant_id='demo', account_id=second.account_id, external_sku=second.external_sku,
                    kind='sales', category='return', amount=Decimal(200), quantity=1, day=today()-timedelta(days=1),
                    source_id='returned-pack', warehouse='', raw={}, payload_hash='0'*64, job_id='synthetic'))
        db.commit()
        price = turnover_v2.prices(db, {'tenant_id': 'demo'})
        assert price[sku, 'ozon'] == Decimal(100)  # (100+200-200)/(1+2-2)


def test_unknown_offer_makes_mixed_product_total_unknown_instead_of_known_subtotal(client):
    sku = seed([('W1', 'Москва', 'POPULAR', 1)], [('ozon', 1, 1, {})])
    with Session(app.state.engine) as db:
        second = db.get(Offer, mixed(db, sku))
        second.confirmed_by = None
        db.commit()
    login(client)
    data = client.get('/v2/supply/turnover').json()
    row = next(i for i in data['items'] if i['id'] == sku)
    assert row['available'] is None and row['value'] is None and data['value'] is None
    assert data['bands'][0]['band'] == 'unknown' and data['bands'][0]['units'] is None


def test_unknown_conversion_does_not_raise_or_resolve_stockout_and_sales_drop_signals(client):
    sku = seed([('W1', 'Москва', 'WAS_DEFICIT', 0)], [('ozon', d, 4, {}) for d in range(8, 29)])
    with Session(app.state.engine) as db:
        unset(db, sku); db.commit()
        for code, config in [('S2', {'min_sold': 1}), ('S3', {'drop_percent': 30, 'min_units': 1})]:
            active, known = workspace_signals.candidates(db, SimpleNamespace(tenant_id='demo', code=code, config=config), now())
            assert not active and sku not in known and not any(str(k).startswith(sku+':') for k in known)


def test_new_product_with_unknown_conversion_has_action_not_confident_stock_advice(client):
    sku = seed([('W1', 'Москва', 'POPULAR', 10)], [('ozon', 2, 1, {})]); history()
    with Session(app.state.engine) as db:
        unset(db, sku); db.commit()
    login(client)
    row = next(i for i in client.get('/v2/products/pipeline').json()['items'] if i['id'] == sku and i['stage'] == 'selling')
    assert row['status'] == 'unknown' and not row['quantity_complete']
    assert 'комплектацию' in row['next'] and all('None' not in f['value'] for f in row['facts'])


def test_unknown_conversion_reaches_product_summary_tabs_and_replenishment(client):
    sku = seed([('W1', 'Москва', 'POPULAR', 100)], [('ozon', d, 1, {}) for d in range(1, 29)])
    with Session(app.state.engine) as db:
        unset(db, sku); db.commit()
    login(client)
    summary = client.get('/v2/products/'+sku+'/summary')
    assert summary.status_code == 200, summary.text
    product = summary.json()
    assert product['units'] is None and product['stock'] is None and product['days_stock'] is None
    assert not product['unit_factor_confirmed'] and Decimal(product['revenue']) == Decimal(28000)
    assert product['channels']['ozon']['units'] is None and product['channels']['ozon']['stock'] is None
    stock = client.get('/v2/products/'+sku+'/stock').json()
    assert stock['providers'][0]['total'] is None and stock['providers'][0]['warehouses'][0]['units'] is None
    sales = client.get('/v2/products/'+sku+'/sales').json()
    assert sales['daily'] and all(day['units'] is None for day in sales['daily'])
    assert all(channel['units'] is None for week in sales['weeks'] for channel in week['channels'].values())
    recommendation = client.get('/v2/supply/recommendations').json()
    row = next(r for r in recommendation['items'] if r['id'] == sku)
    assert row['quantity'] is None


def test_problem_stock_unknown_pack_has_no_confirmed_quantity_or_valuation(client):
    from test_stuck_funnel_v2 import seed_stuck
    sku=seed_stuck()
    with Session(app.state.engine) as db:
        unset(db,sku);db.commit()
        active,known=workspace_signals.candidates(db,SimpleNamespace(tenant_id='demo',code='S16',config={}),now())
        assert sku not in active and sku not in known
    login(client);data=client.get('/v2/supply/stuck').json()
    row=next(i for i in data['items'] if i['id']==sku)
    assert row['units'] is None and row['value'] is None and data['units'] is None
    assert row['kinds']['expiring'] is None and row['offers'][0]['offer_units']>0


def test_raw_wb_offer_report_labels_units_and_blocks_unconfirmed_recommendation(client):
    from test_stock_wb_fbs_v2 import wb_stock,OWN
    sku=seed([], [('wb',d,2,OWN) for d in range(1,29)]);wb_stock(40)
    with Session(app.state.engine) as db:
        unset(db,sku);db.commit()
    login(client);data=client.get('/v2/supply/wb').json()
    row=next(i for i in data['items'] if i['id']==sku)
    assert row['stock']==40 and row['units_basis']=='marketplace_offer_units'
    assert row['unit_factor'] is None and row['status']=='unknown' and row['ship'] is None
    assert row['cover_days'] is None and data['totals']['ship_units'] is None and not data['quantity_complete']


def test_raw_ozon_plan_does_not_publish_ship_quantity_when_pack_unknown(client):
    sku=seed([('W1','Москва','POPULAR',0)], [('ozon',d,2,{}) for d in range(1,29)])
    with Session(app.state.engine) as db:
        unset(db,sku)
        for fact in db.scalars(select(Fact).where(Fact.kind=='stocks')):
            fact.raw={**fact.raw,'ads_cluster':2}
        db.commit()
    login(client);data=client.get('/v2/supply/ozon-plan').json()
    row=next(i for i in data['items'] if i['id']==sku)
    assert row['units_basis']=='marketplace_offer_units' and row['ship'] is None
    assert not data['quantity_complete'] and all(c['ship'] is None for c in row['clusters'])
