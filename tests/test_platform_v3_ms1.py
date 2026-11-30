from decimal import Decimal
from io import BytesIO
from datetime import timedelta
import base64

import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact
from apps.api.models import Audit
from apps.api.security import actor
from apps.api.services import attention_rules, funnel_v2, product_economics, sku_unit_calculator
from apps.api.services.unit_math import contribution
from apps.api.services.explain import sales as sales_explain
from ms1_fixture import IDEA, capture, freeze_clock, ms1_day, seed  # noqa: F401
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401

INPUTS = {
    'price': '600', 'discount': '0', 'cost': '200', 'packaging': '0', 'scheme': 'fbo',
    'commission': '17', 'logistics': '30', 'storage': '0', 'turnover_days': '0', 'buyout': '100',
    'reverse_logistics': '0', 'ads': '5', 'tax': 'none', 'vat': 0, 'fulfillment': '0', 'target_margin': '20',
}


@pytest.fixture
def scenario(engine, populated, offline, monkeypatch, ms1_day):
    freeze_clock(monkeypatch, ms1_day)
    with Session(engine) as db, db.begin():
        return seed(db, end=ms1_day-timedelta(days=1))


def request(start, end, **filters):
    return {'source': 'lost_revenue', 'metric': 'amount',
            'period': {'since': str(start), 'until': str(end)}, 'filters': filters}


def test_loss_reconciles_with_out_of_stock_days(client, scenario, engine):
    start, end = scenario
    body = request(start, end, sku='sku', provider='wb')
    overview = client.post('/v3/explain', json=body)
    assert overview.status_code == 200, overview.text
    assert overview.json()['value'] == '9632.32'
    assert overview.json()['attention'][0]['level'] == 'serious'
    offer = overview.json()['breakdown']['items'][0]['key']
    body['path'] = [{'dimension': 'offer', 'key': offer}]
    explanation = client.post('/v3/explain', json=body).json()
    assert explanation['rows']['total'] == 16
    assert all(row['source'] == 'marketplace_stock_days' for row in explanation['rows']['items'])
    assert sum(Decimal(row['value']) for row in explanation['rows']['items']) == Decimal('9632.32')
    assert [term['value'] for term in explanation['formula']] == ['7224.24', '12', '16']
    facts = {fact['label']: fact['value'] for fact in explanation['facts']}
    assert facts['Упущено'] == '32.00' and facts['Минимум дней с остатком'] == '7'
    body['path'].append({'dimension': 'day', 'key': str(end)})
    assert client.post('/v3/explain', json=body).json()['value'] == '602.02'
    assert client.post('/v3/explain', json=request(start, end, sku='secret')).status_code == 404

    listing = client.get(f'/v3/products?period={start}:{end}&sort=lost_revenue&lost_filter=positive')
    assert listing.status_code == 200, listing.text
    assert [row['id'] for row in listing.json()['items']] == ['sku']
    assert listing.json()['items'][0]['lost_revenue']['amount']['value'] == '9632.32'
    missing = client.post('/v3/explain', json=request(start, end, sku='one-week')).json()
    assert missing['value'] is None
    assert 'Мало данных' in missing['gaps'][0]['text']
    with Session(engine) as db:
        settings = attention_rules.read(db, user())
        assert attention_rules.evaluate(settings, 'lost_revenue', '4999.99') is None
        assert attention_rules.evaluate(settings, 'lost_revenue', '5000').level == 'serious'
        assert attention_rules.evaluate(settings, 'lost_revenue', '20000').level == 'critical'
        settings = settings.model_copy(deep=True)
        settings.rules['lost_revenue'].enabled = False
        assert attention_rules.evaluate(settings, 'lost_revenue', '30000') is None


def test_funnel_week_replacement_and_latest_consumers(engine, scenario):
    _, end = scenario
    with Session(engine) as db, db.begin():
        capture(db, end, [(1, 77)], key='repeat')
        days = db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind == 'funnel').order_by(MarketplaceFact.day)).all()
        assert [row.raw['selected']['openCount'] for row in days] == [110, 77]
        assert funnel_v2.by_product(db, 'pa1')['sku']['now']['openCount'] == 77
        overview = funnel_v2.overview(db, user())
        assert overview['totals']['now']['openCount'] == 77
        from apps.api.services.platform_sales_ui import funnel
        current = funnel(db, user(), None, 'wb')
        assert Decimal(current['current']['openCount']['value']) == 77
        from apps.api.services.explain.contracts import DrillExplainRequest
        body = DrillExplainRequest(source='sales_summary', metric='openCount', filters={'view': 'funnel', 'provider': 'wb'},
                                   period={'since': end-timedelta(days=6), 'until': end})
        assert sales_explain.funnel(db, user(), body, attention_rules.read(db, user())).value == 77
        capture(db, end, [], key='empty-refresh')
        assert not funnel_v2.by_product(db, 'pa1')
        assert len(db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind == 'funnel')).all()) == 1

        monday = end-timedelta(days=end.weekday()+35)
        tuesday, friday = monday+timedelta(days=1), monday+timedelta(days=4)
        capture(db, tuesday, [(1, 51)], key='tuesday')
        capture(db, friday, [(1, 61)], key='friday')
        capture(db, tuesday, [(1, 71)], key='late-tuesday')
        retained = db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind == 'funnel',
            MarketplaceFact.day.between(tuesday, friday))).one()
        assert retained.day == friday
        assert retained.raw['selected']['openCount'] == 61


def test_pulse_counts_finance_and_export(client, scenario):
    _, end = scenario
    path = '/v3/products/sku/pulse'
    response = client.get(path)
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data['weeks']) == 2
    assert data['weeks'][-1]['views'] == '160'
    wb = [row for row in data['daily'] if row['provider'] == 'wb']
    assert len(wb) == 28
    assert wb[-1]['metrics']['order_amount'] == '309.10'
    assert wb[-1]['metrics']['spp'] == '12.25'
    assert wb[-1]['metrics']['rating'] == '4.00'
    kpis = data['kpis']['wb']
    assert kpis['orders']['value'] == '30'
    assert kpis['order_amount']['value'] == '9273.00'
    assert kpis['lost']['value'] == '9632.32'
    assert sum(Decimal(value) for value in kpis['lost']['trend']) == Decimal('9632.32')
    assert len(kpis['orders']['trend']) == 28
    assert kpis['rating']['value'] == '4.00'
    assert data['kpis']['ozon']['orders']['value'] is None
    assert set(wb[-1]['events']) == {'price', 'promo_join', 'stockout'}
    assert {'sales_drop', 'stock', 'drr'} <= {warning['rule'] for row in wb for warning in row['attention'].values()}
    assert client.get('/v3/products/empty/pulse').json()['weeks'] == []
    assert len(client.get('/v3/products/one-week/pulse').json()['weeks']) == 1
    assert client.get('/v3/products/secret/pulse').status_code == 404
    assert client.get(path+'?days=20').status_code == 422
    for role in ('marketplace_manager', 'buyer'):
        app.dependency_overrides[actor] = lambda: user(role)
        data = client.get(path+'?days=14').json()
        last = next(row for row in data['daily'] if row['provider'] == 'wb' and row['day'] == str(end))
        assert not data['finance_visible']
        assert last['metrics']['orders'] == '1'
        assert not {'drr', 'spp', 'sales_amount', 'order_amount', 'seller_price', 'buyer_price', 'ad_spend'} & set(last['metrics'])
        kpis = data['kpis']['wb']
        assert (kpis['orders']['value'], kpis['orders']['previous']) == ('14', '16')
        assert kpis['lost']['value'] is None and kpis['lost']['previous'] == '4.00'
        assert kpis['buyout_rate']['previous'] is not None
        assert not {'order_amount', 'ad_spend', 'drr'} & set(kpis)
        assert 'price' not in last['events']
        hidden = client.post('/v3/explain', json=request(end-timedelta(days=27), end, sku='sku')).json()
        assert hidden['hidden'] and not hidden['formula'] and hidden['value'] is None
    export = client.post(path+'/export?days=14')
    assert export.status_code == 200, export.text
    page = load_workbook(BytesIO(base64.b64decode(export.json()['content_base64'])))['По дням']
    assert 'Заказано, шт.' in [cell.value for cell in page[1]]
    assert 'Сумма заказов' not in [cell.value for cell in page[1]]
    assert client.post('/v3/products/secret/pulse/export').status_code == 404


def test_calculator_matches_unit_and_handles_edges():
    model = sku_unit_calculator.CalculatorInput.model_validate(INPUTS)
    actual = product_economics.estimate({'factor': 1, 'expense_percent': '22', 'expense_fixed': '30', 'ads_percent': '5'},
                                        Decimal('600'), Decimal('200'))
    calculated = sku_unit_calculator.calculate(model)
    assert calculated.profit == actual['profit'] == Decimal('238.00')
    _, margin = contribution(actual['price'], actual['unit_cost'], actual['expenses'])
    assert calculated.margin == margin.quantize(Decimal('.01'))
    assert sum(item.amount for item in calculated.waterfall) == calculated.profit
    assert calculated.break_even_price == Decimal('294.88')
    assert calculated.max_discount == Decimal('50.85')
    assert calculated.max_target_discount == Decimal('33.90')
    assert sku_unit_calculator.calculate(model.model_copy(update={'buyout': Decimal(0)})).profit is None
    # A marketplace-funded discount keeps the seller price; the room is the seller's own discount, not «100 %».
    funded = sku_unit_calculator.calculate(model.model_copy(update={'discount_kind': 'marketplace'}))
    assert funded.max_discount is not None and funded.max_discount < Decimal('100')
    seller_only = sku_unit_calculator.calculate(model.model_copy(update={'discount': Decimal(0)}))
    assert funded.max_discount == seller_only.max_discount
    assert sku_unit_calculator.calculate(model.model_copy(update={'price': Decimal(0)})).margin is None
    at_zero_target = sku_unit_calculator.calculate(model.model_copy(update={
        'target_margin': Decimal(0), 'cost': Decimal(0), 'logistics': Decimal(0)}))
    assert at_zero_target.max_discount == Decimal('100.00')
    assert at_zero_target.max_target_discount == Decimal('99.99')
    tax = sku_unit_calculator.calculate(model.model_copy(update={
        'vat': 7, 'buyout': Decimal('87.23'), 'tax': 'usn15', 'reverse_logistics': Decimal('320.24')}))
    assert sum(item.amount for item in tax.waterfall) == tax.profit


def test_calculator_routes_defaults_save_history_and_acl(client, scenario, engine):
    base = '/v3/new-products/unit-calculator'
    defaults = client.get(base+'/defaults', params={'idea_id': IDEA, 'provider': 'wb'})
    assert defaults.status_code == 200, defaults.text
    assert defaults.json()['fulfillment']['value'] == '13.09'
    assert defaults.json()['commission']['value'] == '15.00'
    assert defaults.json()['logistics']['value'] == '40.55'
    assert client.get(base+'/defaults?category=nonexistent').json()['commission'] is None
    assert client.get(base+'/defaults?idea_id=foreign').status_code == 404
    assert client.post(base, json=INPUTS).json()['target_margin'] == '20'
    assert client.post(base+'?idea_id='+IDEA, json=INPUTS).json()['target_margin'] == '15.00'
    assert client.post(base+'?idea_id=foreign', json=INPUTS).status_code == 404
    path = f'/v3/new-products/ideas/{IDEA}/unit-calculations'
    assert client.get(path).json() == []
    save_body = {'inputs': INPUTS, 'request_key': '53cea3c1-15b1-4683-a3f8-dbf2e6750a79'}
    first = client.post(path, json=save_body)
    assert first.status_code == 201, first.text
    assert client.post(path, json=save_body).json() == first.json()
    assert client.post(path, json={**save_body, 'inputs': {**INPUTS, 'price': '100'}}).status_code == 409
    assert client.get(path).json() == [first.json()]
    assert len(client.get(path+'?offset=50').json()) == 0
    with Session(engine) as db:
        assert len(db.scalars(select(Audit).where(Audit.action == 'idea.unit_calculation_saved')).all()) == 1
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get(path).status_code == 404
    assert client.post(path, json=save_body).status_code == 404
    for role in ('marketplace_manager', 'buyer'):
        app.dependency_overrides[actor] = lambda: user(role)
        assert client.get(base+'/defaults').status_code == 403
        assert client.post(base, json=INPUTS).status_code == 403
        assert client.get(path).status_code == 403
        assert client.post(path, json=save_body).status_code == 403
