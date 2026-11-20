"""Offline contracts for DD2a source projections and drill-down."""
from datetime import date, timedelta
from decimal import Decimal

from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceStream
from apps.api.models import now
from apps.api.opex_models import CashAccount, OpexEntry
from apps.api.security import actor
from apps.api.services import attention_rules, product_economics
from apps.api.unit_sync_models import FFNorm
from apps.api.warehouse_stock_models import WarehouseStockRow, WarehouseStockSnapshot
from supplier_selection_fixture import seed_selection
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401
from test_platform_v3_explain import explain


def money(value):
    return Decimal(value)


def descend(client, source, metric, filters, dimensions):
    path = []
    result = explain(client, source, metric, filters=filters)
    for dimension in dimensions:
        breakdown = result['breakdown']
        assert breakdown['dimension'] == dimension
        if breakdown['reconciled'] is not None:
            assert breakdown['reconciled'], result
            assert sum(money(i['value']) for i in breakdown['items'] if i['value'] is not None) == money(result['value'])
        item = breakdown['items'][0]
        path.append({'dimension': dimension, 'key': item['key']})
        result = explain(client, source, metric, filters=filters, path=path)
    assert result['rows']['total'] > 0
    return result


def warehouse_fixture(db):
    snapshot = WarehouseStockSnapshot(id='dd2-stock', tenant_id='pa1', as_of=now().date()-timedelta(days=5),
        source='file', payload_hash='a'*64, row_count=2, total=23, author='fixture')
    db.add(snapshot)
    for key, amount in [('north', 0), ('south', 23)]:
        db.add(WarehouseStockRow(id=f'dd2-{key}', tenant_id='pa1', snapshot_id=snapshot.id,
            warehouse=f'Склад {key}', code='SKU', name='Складской товар', quantity=amount))


def advertising_fixture(db):
    db.add(MarketplaceStream(tenant_id='pa1', account_id='wb', kind='ads', enabled=True,
        interval_minutes=60, last_success_at=now()-timedelta(days=7)))
    for identity, day, amount, sales in [('dd2-ad', date(2026, 10, 12), '3000.30', 2),
                                        ('dd2-ad-before', date(2026, 9, 12), '2000.00', 12)]:
        db.add(MarketplaceFact(id=identity, source_id=identity, tenant_id='pa1', account_id='wb', kind='ads',
            day=day, external_sku='1', category='dd2-campaign', amount=Decimal(amount), quantity=sales,
            raw={'campaign_name': 'Продвижение нового товара с длинным названием для проверки интерфейса',
                 'sum_price': '15000.00', 'views': 1000, 'clicks': 37}, payload_hash='b'*64, job_id='fixture'))


def cash_fixture(db):
    db.add(CashAccount(tenant_id='pa1', code='dd2-bank', name='Счёт для расчётов',
                       opening_on=date(2026, 10, 1), opening_balance=Decimal(100)))
    for identity, amount, direction in [('dd2-planned', '196.15', 'out'), ('dd2-incoming', '20.03', 'in')]:
        db.add(OpexEntry(id=identity, tenant_id='pa1', day=date(2026, 11, 2), amount=Decimal(amount),
            account='dd2-bank', direction=direction, category='Расходы на запуск', counterparty='Контрагент',
            planned=True, created_by='fixture'))


def unit_fixture(db):
    db.add(FFNorm(id='dd2-ff', tenant_id='pa1', sku_id='sku', month=date(2026, 10, 1),
        normative=Decimal('5.43'), source_id='dd2-unit-source', run_id='dd2-unit-run',
        identity_key='a'*64, revision=1, basis={}))
    inputs = product_economics.ScenarioInput(month='2026-10', name='Пробный запуск в октябре', items=[{
        'offer_id': 'offer-wb', 'units': 2, 'conditions': [{'effective_on': '2026-10-01',
          'price': '50.00', 'unit_cost': '40.00', 'expenses': {
              'percent': '0', 'per_unit': '20.15', 'source_ref': 'Локальная смета'}}],
    }])
    preview = product_economics.preview(db, user(), inputs)
    return product_economics.save(db, user(), product_economics.ScenarioSave(
        inputs=inputs, preview_hash=preview['preview_hash'], request_key=uuid4()))['id']


def test_saved_unit_scenario_and_fulfillment(client, populated, engine):
    with Session(engine) as db, db.begin():
        revision = unit_fixture(db)
    scenario = {'revision': revision, 'offer': 'offer-wb'}
    data = client.get('/v3/finance/unit?month=2026-10')
    assert data.status_code == 200, data.text
    screen = next(row for row in data.json()['scenarios']['items'] if row['id'] == revision)
    assert screen['snapshot']['items'][0]['attention']['rule'] == 'profit'
    leaf = descend(client, 'unit_scenarios', 'profit', scenario, ['provider', 'sku', 'scenario'])
    assert money(leaf['value']) == Decimal('-20.30')
    assert leaf['rows']['total'] == 2
    assert sum(money(row['value']) for row in leaf['rows']['items']) == money(leaf['value'])
    window = {'offer': 'offer-wb'}
    norm = descend(client, 'unit_scenarios', 'ff', window, ['provider', 'sku', 'scenario'])
    assert money(norm['value']) == Decimal('5.43')
    assert norm['rows']['items'][0]['key'] == 'dd2-ff'


def test_warehouse_and_product_drill(client, populated, engine):
    with Session(engine) as db, db.begin():
        warehouse_fixture(db)
    filters = {'view': 'warehouse'}
    overview = client.get('/v3/supply/warehouse').json()['data']
    report = explain(client, 'supply', 'stock', filters=filters)
    assert money(report['value']) == money(overview['snapshot']['total'])
    assert report['attention'][0]['rule'] == 'stale'
    assert overview['attention']['rule'] == 'stale'
    leaf = descend(client, 'supply', 'stock', filters, ['warehouse', 'supplier', 'category', 'sku', 'day'])
    assert leaf['rows']['items'][0]['source'] == 'Снимок остатков фулфилмента'
    detail = client.get('/v3/products/sku').json()['product']
    result = explain(client, 'products', 'stock', filters={'sku': 'sku'})
    cell = detail['stock']
    assert money(result['value']) == money(cell['value'] or cell['known_value'])
    assert result['gaps'] if not cell['complete'] else not result['gaps']
    quality = explain(client, 'products', 'quality', filters={'sku': 'sku'})
    assert quality['gaps']
    explain(client, 'products', 'stock', filters={'sku': 'foreign'}, status=404)


def test_campaign_amount_orders_permissions_and_stale(client, populated, engine):
    with Session(engine) as db, db.begin():
        advertising_fixture(db)
    filters = {'view': 'campaigns', 'provider': 'wb', 'campaign': 'dd2-campaign'}
    end = client.get('/v3/sales/ads?period=2026-10&provider=wb').json()
    assert next(row for row in end['campaigns'] if row['id'] == 'dd2-campaign')['attention']['level'] == 'critical'
    root = explain(client, 'marketing', 'spend', filters=filters)
    assert money(root['value']) == Decimal('3000.30')
    assert root['attention'][0]['rule'] == 'stale'
    leaf = descend(client, 'marketing', 'spend', filters, ['provider', 'campaign', 'sku', 'day'])
    assert leaf['rows']['items'][0]['key'] == 'dd2-ad'
    assert money(leaf['value']) == Decimal('3000.30')
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    hidden = explain(client, 'marketing', 'spend', filters=filters)
    assert hidden['hidden'] and hidden['value'] is None and not hidden['formula']
    leaf = descend(client, 'marketing', 'orders', filters, ['provider', 'campaign', 'sku', 'day'])
    assert leaf['rows']['items'][0]['key'] == 'dd2-ad'
    explain(client, 'marketing', 'orders', filters={**filters, 'tenant_id': 'other'}, status=404)


def test_cash_forecast_and_rights(client, engine):
    with Session(engine) as db, db.begin():
        cash_fixture(db)
    filters = {'account': 'dd2-bank'}
    response = client.get('/v3/finance/calendar?months=2026-10')
    assert response.status_code == 200, response.text
    row = response.json()['cashflow'][0]
    detail = explain(client, 'cash_forecast', 'funding_gap', filters=filters)
    assert money(detail['value']) == money(row['forecast']['funding_gap']) == Decimal('76.12')
    assert row['attention']['rule'] == 'forecast_gap'
    leaf = descend(client, 'cash_forecast', 'net', filters, ['account', 'day', 'movement'])
    assert leaf['rows']['items'][0]['key'] in ('dd2-incoming', 'dd2-planned')
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    explain(client, 'cash_forecast', 'net', filters=filters, status=403)
    explain(client, 'unit_scenarios', 'ff', filters={'offer': 'offer-wb'}, status=403)


def test_quote_component_evidence(client, engine):
    with Session(engine) as db, db.begin():
        seed_selection(db, user(), 'dd2-quote')
    filters = {'view': 'quote', 'identity': 'dd2-quote-brief', 'candidate': 'dd2-quote-candidate-1'}
    top = explain(client, 'new_products', 'tco_batch', filters=filters)
    assert money(top['value']) == Decimal('1440.00')
    assert money(top['formula'][0]['value']) == money(top['value'])
    leaf = descend(client, 'new_products', 'tco_batch', filters, ['idea', 'supplier'])
    assert leaf['rows']['items'][0]['source'] == 'Подтверждённое КП'
    explain(client, 'new_products', 'tco_batch', filters={**filters, 'identity': 'missing'}, status=404)


@pytest.mark.parametrize(('role', 'source', 'metric', 'filters'),
    [('buyer', 'supply', 'quantity', {}), ('logistician', 'supply', 'quantity', {}),
     ('marketplace_manager', 'products', 'stock', {}), ('head', 'cash_forecast', 'net', {})])
def test_only_local_empty_data(client, role, source, metric, filters):
    app.dependency_overrides[actor] = lambda: user(role)
    result = explain(client, source, metric, filters=filters)
    assert result['value'] is None and result['gaps']


def test_coverage_zero_and_custom_thresholds():
    from apps.api.services.explain.supply import stock_warning
    defaults = attention_rules.Thresholds(version=0, rules=attention_rules.DEFAULTS)
    assert stock_warning(defaults, 0).level == 'critical'
    assert stock_warning(defaults, 10, 0, 3).level == 'serious'
    assert stock_warning(defaults, None) is None
    custom = defaults.model_copy(update={'rules': {**defaults.rules, 'stock': attention_rules.Threshold(serious=-2)}})
    assert stock_warning(custom, 10, 2, 3) is None
    assert stock_warning(custom, 10, 0, 3).threshold == 1


def test_product_revenue_reconciles_with_registry(client, populated):
    products = client.get('/v3/products?period=2026-10').json()['items']
    expected = next(row for row in products if row['id'] == 'sku')
    filters = {'sku': 'sku'}
    top = explain(client, 'products', 'revenue', filters=filters)
    assert money(top['value']) == money(expected['revenue']['value'])
    leaf = descend(client, 'products', 'revenue', filters, ['category', 'sku', 'offer', 'provider'])
    assert leaf['rows']['items'][0]['source'] == 'Витрина продаж по дням'
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert explain(client, 'products', 'revenue', filters=filters)['hidden']


def test_replenishment_formula_uses_allocated_need_and_rounds_to_multiples():
    from apps.api.services.explain.drill import entry
    from apps.api.services.explain.supply import replenish_formula
    from apps.api.services.replenishment import project
    from test_replenishment_pipeline import source

    line, product, evidence = source()
    line.update(moq=12, pack_size=6)
    row = project(line, product, evidence)
    value = Decimal(row['quantity'])
    terms = replenish_formula([entry([], row['id'], row['name'], value, 'План закупки', basis=row)], value, 0)
    assert value == 18
    assert terms[0].value * terms[1].value + sum(
        part.value * (-1 if part.operator == '−' else 1) for part in terms[2:]
    ) == value
    assert terms[-1].value == 3
