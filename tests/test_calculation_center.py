"""End-to-end calculation evidence: identity, decimal arithmetic, history and rights."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile
import pytest
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import SKU
from apps.api.security import actor
from apps.api.calculation_models import CalculationSourceRow, ProductCostVersion, CalculationRecord
from apps.api.calculation_schemas import CalculationCostLine, ProcurementInput, LaunchInput, TastingScore, BudgetInput, ForecastInput
from apps.api.services import calculation_math as math, calculation_import as reader

ROOT = '/calculation-center'


def sku(client):
    login(client)
    with Session(app.state.engine) as db:
        product = SKU(tenant_id='demo', code='CALC-1', name='Апельсин 6 шт.', category='Батончики', stock=10,
                      cost=Decimal(0), price=Decimal(0), channels=['WB', 'Ozon'], status='active')
        db.add(product); db.commit()
        return product.id


def cost_body(**changes):
    return {'expected_version': 0, 'effective_on': '2026-01-01', 'state': 'confirmed', 'unit': 'набор 6 шт.',
            'source_ref': 'Счёт производителя 118', 'request_key': str(uuid4()), 'lines': [
                {'label': 'Товар', 'kind': 'product', 'quantity': '1', 'unit_price': '246', 'unit': 'набор', 'source_ref': 'Счёт 118'},
                {'label': 'Короб', 'kind': 'packaging', 'quantity': '1', 'unit_price': '18', 'unit': 'шт.', 'source_ref': 'Счёт 119'},
                {'label': 'Плёнка', 'kind': 'packaging', 'quantity': '6', 'unit_price': '2', 'unit': 'шт.', 'source_ref': 'Норма 6 шт.'},
                {'label': 'Этикетка', 'kind': 'packaging', 'quantity': '1', 'unit_price': '4.091438', 'unit': 'шт.', 'source_ref': 'Расчёт упаковки'},
            ], **changes}


def econ(**changes):
    return {'channel': 'ozon', 'as_of': '2026-02-01', 'price': '1000', 'fees_pct': '30', 'ads_pct': '10',
            'target_margin_pct': '15', 'logistics': '50', 'fulfillment': '20', 'other_per_unit': '0', 'units': 100,
            'overhead': '1000', 'source_ref': 'Ставки по договору Ozon', **changes}


def import_body(**changes):
    return {'name': 'Расчёт команды', 'source_ref': 'Документ команды 21 октября', 'rows': [
        {'kind': 'cost', 'sheet': 'Юнит', 'source_line': 7, 'code': 'CALC-1', 'name': 'Апельсин 6 шт.', 'cost': '281', 'raw': {'O': '281'}, 'issues': ['Подтвердить единицу']},
        {'kind': 'cost', 'sheet': 'Юнит', 'source_line': 8, 'code': 'UNKNOWN', 'name': 'Другой товар', 'cost': '0', 'raw': {}, 'issues': ['Нет стоимости']},
        {'kind': 'candidate', 'sheet': 'Дегустации', 'source_line': 9, 'name': 'Новая гранола 270 г', 'raw': {'score': '5.5'}},
    ], **changes}


def test_source_import_preview_idempotency_resolution_cas_and_candidate(client):
    identity = sku(client)
    body = import_body()
    preview = client.post(ROOT + '/imports/preview', json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()['matched'] == 1
    assert client.get(ROOT + '/imports').json()['items'] == []
    saved = client.post(ROOT + '/imports', json=body)
    assert saved.status_code == 201, saved.text
    assert client.post(ROOT + '/imports', json=body).json()['unchanged']
    rows = client.get(ROOT + '/rows').json()['items']
    known = next(r for r in rows if r['payload'].get('code') == 'CALC-1')
    assert known['sku_id'] == identity and known['status'] == 'review'
    resolution = {'version': 1, 'sku_id': identity, 'action': 'link', 'note': 'Проверены вкус и набор 6 штук'}
    assert client.post(ROOT + '/rows/' + known['id'] + '/resolve', json=resolution).status_code == 200
    assert client.post(ROOT + '/rows/' + known['id'] + '/resolve', json=resolution).status_code == 409
    result = client.post(ROOT + '/products/' + identity + '/costs', json=cost_body(source_row_id=known['id']))
    assert result.status_code == 201, result.text
    candidate = next(r for r in rows if r['kind'] == 'candidate')
    promoted = client.post(ROOT + '/rows/' + candidate['id'] + '/development', json={'version': 1, 'note': 'Запросить образцы и условия'})
    assert promoted.status_code == 201, promoted.text
    assert client.post(ROOT + '/rows/' + candidate['id'] + '/development', json={'version': 1, 'note': 'Запросить образцы и условия'}).json()['unchanged']
    assert client.get(ROOT + '/rows', params={'q': 'Апельсин'}).json()['total'] == 1


def test_cost_versions_dates_exact_packaging_idempotency_and_frozen_calculations(client):
    identity = sku(client)
    body = cost_body()
    saved = client.post(ROOT + '/products/' + identity + '/costs', json=body)
    assert saved.status_code == 201, saved.text
    assert saved.json()['unit_cost'] == '280.091438'
    assert client.post(ROOT + '/products/' + identity + '/costs', json=body).json()['unchanged']
    assert client.post(ROOT + '/products/' + identity + '/costs', json={**body, 'unit': 'другой набор'}).status_code == 409
    assert client.post(ROOT + '/products/' + identity + '/costs', json=cost_body()).status_code == 409
    old = client.post(ROOT + '/products/' + identity + '/preview', json={'kind': 'economics', 'inputs': econ(as_of='2025-12-31')}).json()
    assert old['result']['profit'] is None
    preview = client.post(ROOT + '/products/' + identity + '/preview', json={'kind': 'economics', 'inputs': econ()}).json()
    assert preview['result']['profit'] == '249.91'  # Advertising is subtracted exactly once.
    record_body = {'kind': 'economics', 'inputs': econ(), 'preview_hash': preview['preview_hash'], 'request_key': str(uuid4())}
    record = client.post(ROOT + '/products/' + identity + '/records', json=record_body)
    assert record.status_code == 201, record.text
    changed = cost_body(expected_version=1, effective_on='2026-03-01')
    changed['lines'][0]['unit_price'] = '346'
    assert client.post(ROOT + '/products/' + identity + '/costs', json=changed).status_code == 201
    historical = client.post(ROOT + '/products/' + identity + '/preview', json={'kind': 'economics', 'inputs': econ()}).json()
    assert historical['cost']['version'] == 1
    assert client.post(ROOT + '/products/' + identity + '/records', json=record_body).json()['unchanged']
    exported = client.get(ROOT + '/records/' + record.json()['id'] + '/export')
    assert exported.json()['snapshot']['result']['profit'] == '249.91'
    with Session(app.state.engine) as db:
        with pytest.raises(Exception):
            db.execute(text("UPDATE product_cost_versions SET unit_cost=1")); db.commit()


def test_planned_cost_does_not_publish_and_preview_hash_guards_change(client):
    identity = sku(client)
    planned = cost_body(state='planned')
    assert client.post(ROOT + '/products/' + identity + '/costs', json=planned).status_code == 201
    with Session(app.state.engine) as db: assert db.get(SKU, identity).cost == 0
    preview = client.post(ROOT + '/products/' + identity + '/preview', json={'kind': 'economics', 'inputs': econ()}).json()
    assert preview['cost_is_plan']
    assert client.post(ROOT + '/products/' + identity + '/costs', json=cost_body(expected_version=1)).status_code == 201
    response = client.post(ROOT + '/products/' + identity + '/records', json={'kind': 'economics', 'inputs': econ(), 'preview_hash': preview['preview_hash'], 'request_key': str(uuid4())})
    assert response.status_code == 409


def test_tenant_and_role_boundaries(client):
    identity = sku(client)
    client.post(ROOT + '/imports', json=import_body())
    login(client, 'analyst')
    assert client.get(ROOT).status_code == 200
    assert client.post(ROOT + '/imports', json=import_body()).status_code == 403
    assert client.post(ROOT + '/products/' + identity + '/costs', json=cost_body()).status_code == 403
    login(client, 'designer')
    assert client.get(ROOT).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'foreign', 'roles': ['head'], 'tenant_id': 'foreign', 'demo': False}
    assert client.get(ROOT + '/imports').json()['items'] == []
    assert client.get(ROOT + '/products/' + identity + '/costs').status_code == 404


def procurement(**changes):
    return ProcurementInput.model_validate({'as_of': '2026-10-01', 'channel': 'all', 'daily_demand': '5', 'available': 10, 'reserved': 0,
        'lead_days': 10, 'safety_days': 4, 'shelf_life_days': 180, 'moq': 10, 'pack_units': 12, 'budget': '10000', 'inbound': [],
        'source_ref': 'Прогноз и складские документы', 'stock_basis': 'global_shared_stock', **changes})


def test_procurement_eta_budget_moq_shelf_and_zero_demand():
    result = math.procurement(procurement(inbound=[{'day': '2026-10-20', 'quantity': 100, 'source_ref': 'Поздняя поставка'}]), '10')
    assert result['quantity'] == 60 and result['eligible_inbound'] == 0
    assert result['days_without_stock_risk']
    assert math.procurement(procurement(daily_demand='0'), '10')['quantity'] == 0
    assert math.procurement(procurement(budget='1'), '10')['state'] == 'blocked'
    assert math.procurement(procurement(shelf_life_days=4), '10')['state'] == 'blocked'
    with pytest.raises(ValidationError): procurement(channel='ozon')


def test_tasting_scales_launch_zero_profit_and_mixed_scores():
    with pytest.raises(ValidationError): TastingScore(criterion='Вкус', evaluator='Анна', score='5.5', scale=5)
    body = LaunchInput.model_validate({'as_of': '2026-10-01', 'batch_units': 100, 'moq': 100, 'monthly_units': 50,
        'contribution_per_unit': '0', 'setup_cost': '1000', 'freight': '100', 'working_capital': '200', 'source_ref': 'КП поставщика',
        'scores': [{'criterion': 'Вкус', 'evaluator': 'Анна', 'score': '4', 'scale': 5},
                   {'criterion': 'Повтор', 'evaluator': 'Анна', 'score': '9', 'scale': 10, 'category': 'repurchase'}]})
    result = math.launch(body, '10')
    assert result['investment'] == '2300.00' and result['payback_months'] is None
    assert result['tasting']['sensory']['score_pct'] == '80.00' and result['tasting']['repurchase']['score_pct'] == '90.00'


def test_csv_reader_keeps_dates_units_errors_and_identifiers():
    content = 'code;name;cost;unit;effective_on\n1201008119;Апельсин;280,09;набор 6 шт;2026-01-01\nUNKNOWN;Ошибка;#REF!;;\n'.encode('utf-8-sig')
    rows = reader.normalize(reader.read_file(content, 'cost.csv'))
    assert rows[0]['code'] == '1201008119' and rows[0]['cost'] == '280.09'
    assert rows[0]['effective_on'] == '2026-01-01' and rows[0]['unit'] == 'набор 6 шт'
    assert rows[1]['cost'] is None and rows[1]['issues']
    assert reader.canonical('1.201008119E9') == '1201008119'
    assert reader.canonical('00123') == '00123'
    with pytest.raises(ValueError): reader.read_file(b'not a workbook', 'bad.xlsx')


def test_budget_cash_gap_financing_and_duplicate_evidence(client):
    sku(client)
    body = {'since': '2026-10-01', 'until': '2026-10-31', 'opening_cash': '100', 'source_ref': 'План оплат октября', 'lines': [
        {'day': '2026-10-02', 'direction': 'out', 'category': 'procurement', 'amount': '300', 'source_ref': 'Закупка счёт 1', 'external_ref': 'purchase-1'},
        {'day': '2026-10-10', 'direction': 'in', 'category': 'financing', 'amount': '500', 'source_ref': 'Взнос учредителя', 'external_ref': 'loan-1'}]}
    result = client.post(ROOT + '/budget/preview', json=body)
    assert result.status_code == 200, result.text
    assert result.json()['result']['funding_gap'] == '200.00' and result.json()['result']['closing_cash'] == '300.00'
    saved = {'inputs': body, 'preview_hash': result.json()['preview_hash'], 'request_key': str(uuid4())}
    response = client.post(ROOT + '/budget/records', json=saved)
    assert response.status_code == 201, response.text
    assert client.post(ROOT + '/budget/records', json=saved).json()['unchanged']
    assert client.get(ROOT + '/records/' + response.json()['id'] + '/export').status_code == 200
    duplicate = {**body, 'lines': body['lines'] + [body['lines'][0]]}
    assert client.post(ROOT + '/budget/preview', json=duplicate).status_code == 422


def test_forecast_censors_oos_dates_validation_backtest_and_persistence(client):
    from datetime import timedelta
    identity = sku(client)
    end = date(2026, 10, 21)
    rows = [{'day': str(end-timedelta(days=i)), 'units': 5, 'stock': 100} for i in range(1, 41)]
    rows[1].update(units=0, stock=0)
    body = {'as_of': str(end), 'channel': 'ozon', 'mode': 'baseline', 'source_ref': 'Продажи и наличие за 40 дней', 'observations': rows}
    preview = client.post(ROOT + '/products/' + identity + '/forecast/preview', json=body)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data['result']['daily'] == '5.000000' and data['result']['recorded_oos_days'] == 1
    assert data['result']['backtest']['samples'] > 0 and data['result']['xyz'] == 'X'
    saved = client.post(ROOT + '/products/' + identity + '/forecast/records', json={'inputs': body, 'preview_hash': data['preview_hash'], 'request_key': str(uuid4())})
    assert saved.status_code == 201, saved.text
    invalid = {**body, 'observations': rows + [rows[0]]}
    assert client.post(ROOT + '/products/' + identity + '/forecast/preview', json=invalid).status_code == 422
    seasonal = client.post(ROOT + '/products/' + identity + '/forecast/preview', json={**body, 'mode': 'seasonal'})
    assert seasonal.status_code == 200, seasonal.text
    assert seasonal.json()['result']['daily_forecast']


def test_cost_component_version_unit_cycles_and_date_history(client):
    identity = sku(client)
    first = client.post(ROOT + '/products/' + identity + '/costs', json=cost_body()).json()
    with Session(app.state.engine) as db:
        component = SKU(tenant_id='demo', code='CALC-2', name='Набор', category='Наборы', stock=0, cost=Decimal(0), price=Decimal(0), channels=[], status='active')
        db.add(component); db.commit(); bundle_id = component.id
    body = cost_body(unit='набор 2 × 6', lines=[{'label': 'Два набора', 'kind': 'component', 'quantity': '2', 'unit_price': first['unit_cost'], 'unit': 'набор 6 шт.', 'component_sku_id': identity, 'source_ref': 'Компонент из подтверждённой версии'}])
    saved = client.post(ROOT + '/products/' + bundle_id + '/costs', json=body)
    assert saved.status_code == 201, saved.text
    assert saved.json()['unit_cost'] == '560.182876'
    cycle = cost_body(expected_version=1, lines=[{'label': 'Цикл', 'kind': 'component', 'quantity': '1', 'unit_price': saved.json()['unit_cost'], 'unit': 'набор 2 × 6', 'component_sku_id': bundle_id, 'source_ref': 'Не допускается'}])
    assert client.post(ROOT + '/products/' + identity + '/costs', json=cycle).status_code == 422
    from apps.api.services.product_cost_history import DatedCosts
    with Session(app.state.engine) as db:
        historical = DatedCosts(db, 'demo', [identity])
        stored = db.get(SKU, identity)
        assert historical.value(stored, date(2025, 12, 1)) is None
        assert historical.value(stored, date(2026, 1, 1)) == Decimal('280.091438')
        # Owner 17.11.2026: an undatable return is valued at the cost on its own date.
        assert historical.value(stored, date(2026, 1, 1), returned=True) == Decimal('280.091438')
        assert identity in historical.return_estimated


def test_procurement_creates_one_internal_draft_after_explicit_supplier_quote(client):
    from datetime import timedelta
    from apps.api.services.calculation_center import business_today
    identity = sku(client)
    client.post(ROOT + '/products/' + identity + '/costs', json=cost_body())
    with Session(app.state.engine) as db: today = business_today(db, 'demo')
    body = procurement(as_of=str(today), budget='100000').model_dump(mode='json')
    preview = client.post(ROOT + '/products/' + identity + '/preview', json={'kind': 'procurement', 'inputs': body}).json()
    record = client.post(ROOT + '/products/' + identity + '/records', json={'kind': 'procurement', 'inputs': body, 'preview_hash': preview['preview_hash'], 'request_key': str(uuid4())}).json()
    supplier = client.post('/suppliers', json={'name': 'Поставщик тестового расчёта', 'country': 'Россия', 'moq': 1, 'pack_size': 1}).json()
    order = {'supplier_id': supplier['id'], 'unit_purchase_price': '246', 'expected_on': str(today+timedelta(days=10)), 'source_ref': 'КП 118 от производителя'}
    saved = client.post(ROOT + '/records/' + record['id'] + '/order', json=order)
    assert saved.status_code == 201, saved.text
    assert saved.json()['status'] == 'draft'
    assert client.post(ROOT + '/records/' + record['id'] + '/order', json=order).json()['unchanged']
    assert client.post(ROOT + '/records/' + record['id'] + '/order', json={**order, 'unit_purchase_price': '247'}).status_code == 409
