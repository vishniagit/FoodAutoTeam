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

ROOT = '/v3/finance/advanced/calculations'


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
    duplicate = {**body, 'lines': body['lines'] + [body['lines'][0]]}
    assert client.post(ROOT + '/budget/preview', json=duplicate).status_code == 422
