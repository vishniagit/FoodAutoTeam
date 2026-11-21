from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.domains.platform_v3.explain import router as explain_router
from apps.api.domains.platform_v3.price_economics import router
from apps.api.domains.platform_v3.price_rules import router as price_router
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceOffer
from apps.api.models import Audit, SKU, now
from apps.api.report_models import FactSKUDay
from apps.api.services import mp_action_worker, price_economics, sku_unit_calculator
from apps.api.services.marketplace_data_policy import business_day
from tests import ms7_fixture as fixture
from tests.ms4_fixture import seed as seed_promos
from tests.test_autopilot import live
from tests.test_platform_autopilot import USER, client, create_rule, engine, generate, no_transport, trial

RATES = '/v3/price-economics/rates'
FREEZE = '/v3/price-economics/freeze'


@pytest.fixture
def api(client):
    client.app.include_router(router, prefix='/v3')
    client.app.include_router(price_router, prefix='/v3')
    client.app.include_router(explain_router, prefix='/v3')
    return client


def read(api, sku='sku', provider='wb'):
    response = api.get(RATES, params={'sku_id': sku, 'provider': provider})
    assert response.status_code == 200, response.text
    return response.json()['items'][0]


def freeze_body(*rows):
    return {'items': [{key: row[key] for key in ('sku_id', 'provider', 'freeze_token')} for row in rows]}


def test_rates_precedence_exact_dates_cost_version_and_permission(api, engine):
    assert read(api)['reason'].startswith('Нет ставок экономики')
    with Session(engine) as db, db.begin():
        fixture.products(db, 'one')
        fixture.fact(db, 'one', 'sku', revenue=1000, units=8, returns=1, logistics=50)
        fixture.fact(db, 'one', 'sku', ago=2, revenue=0, units=0, returns=1, commission=0, logistics=20, ads=0, storage=0)
        fixture.fact(db, 'one', 'sku', ago=0, units=999, commission=500, logistics=999)
        fixture.fact(db, 'one', 'sku', ago=91, units=999, commission=500, logistics=999)
        fixture.fact(db, 'other', 'sku', units=800, commission=800)
    row = read(api)
    assert row['source']['kind'] == 'sku'
    day = business_day(now())
    assert row['source']['since'] == str(day - timedelta(days=90))
    assert row['source']['until'] == str(day - timedelta(days=1))
    assert {key: row[key]['value'] for key in ('fees_pct', 'logistics_per_unit', 'ad_pct', 'storage_per_unit', 'cost')} == {
        'fees_pct': '12.0000', 'logistics_per_unit': '11.67', 'ad_pct': '3.0000',
        'storage_per_unit': '3.33', 'cost': '43.21',
    }
    assert row['cost']['source']['kind'] == 'cost_version' and row['cost']['source']['until'] == str(day)
    assert read(api, 'ms7-category')['source']['kind'] == 'category'
    assert read(api, 'ms7-marketplace')['source']['kind'] == 'marketplace'
    assert read(api, 'ms7-no-cost')['reason'] == 'Нет себестоимости'
    assert read(api, provider='ym')['reason'].startswith('Нет ставок экономики')
    page = api.get(RATES, params={'provider': 'wb', 'missing': True, 'limit': 1}).json()
    assert [item['sku_id'] for item in page['items']] == ['ms7-no-cost']
    assert api.get(RATES, params={'provider': 'wb', 'search': 'ms7-category'}).json()['items'][0]['sku_id'] == 'ms7-category'
    first = api.get(RATES, params={'provider': 'wb', 'limit': 1}).json()
    second = api.get(RATES, params={'provider': 'wb', 'limit': 1, 'cursor': first['next_cursor']}).json()
    assert first['items'][0]['sku_id'] != second['items'][0]['sku_id']
    assert api.get(RATES, params={'sku_id': 'nonexistent'}).status_code == 404

    api.app.state.user = {**USER, 'roles': ['marketplace_manager']}
    assert api.get(RATES).status_code == 200 and not api.get(RATES).json()['can_write']
    assert api.post(FREEZE, json=freeze_body(row)).status_code == 403
    api.app.state.user = {**USER, 'roles': ['viewer']}
    assert api.get(RATES).status_code == 403
    api.app.state.user = {**USER, 'roles': ['finance']}
    assert api.post(FREEZE, json=freeze_body(row)).status_code == 403
    api.app.state.user = {**USER, 'tenant_id': 'other'}
    assert api.get(RATES).json()['items'] == []
    assert api.post(FREEZE, json=freeze_body(row)).status_code == 404


def test_low_buyouts_and_ad_spend_weighting(api, engine):
    with Session(engine) as db, db.begin():
        fixture.products(db, 'one')
        fixture.fact(db, 'one', 'sku', units=8, returns=5, ads=0)
        fixture.fact(db, 'one', 'ms7-category', units=7, revenue=3000, commission=240, ads=60)
        fixture.fact(db, 'one', 'ms7-category', ago=2, revenue=1000, commission=120, ads=30)
        for i, (offer, day, amount) in enumerate([('sku', 1, 10), ('sku', 2, 5), ('ms7-category', 1, 999)]):
            db.add(MarketplaceFact(tenant_id='one', account_id='account', kind='ads', source_id=str(i),
                external_sku=offer, day=business_day(now()) - timedelta(days=day), category='campaign', amount=amount,
                raw={}, payload_hash='ms7', job_id='recorded-ads'))
    row = read(api)
    assert row['source']['kind'] == 'category'
    assert row['fees_pct']['value'] == '9.6000'
    assert row['ad_pct']['value'] == '2.1000'
    with Session(engine) as db:
        assumptions = sku_unit_calculator.assumptions(db, USER, 'Еда', 'wb')
    assert assumptions['commission']['value'] == Decimal(row['fees_pct']['value'])
    assert assumptions['logistics']['value'] == Decimal(row['logistics_per_unit']['value'])


def test_freeze_batch_is_atomic_prefers_active_policy_and_keeps_audit(api, engine):
    with Session(engine) as db, db.begin():
        fixture.products(db, 'one')
        fixture.fact(db, 'one', 'sku')
    a, b = read(api), read(api, 'ms7-category')
    wrong = {**b, 'freeze_token': 'f' * 64}
    assert api.post(FREEZE, json=freeze_body(a, wrong)).status_code == 409
    assert read(api)['source']['kind'] == 'sku'
    assert api.post(FREEZE, json=freeze_body()).status_code == 422
    response = api.post(FREEZE, json=freeze_body(a, b))
    assert response.status_code == 200, response.text
    assert [item['source']['kind'] for item in response.json()['items']] == ['policy', 'policy']
    assert api.post(FREEZE, json=freeze_body(a)).status_code == 409
    with Session(engine) as db, db.begin():
        row = db.scalar(price_economics.policy_query('one', 'sku', 'wb'))
        assert row.enabled and row.storage_per_unit == Decimal('2')
        assert row.fact_source['kind'] == 'sku' and row.fact_source['since'] == a['source']['since']
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'price_economics.policy_updated')) == 2
        for entry in db.scalars(select(FactSKUDay).where(FactSKUDay.sku_id == 'sku')):
            entry.commission = 500
    assert read(api)['fees_pct']['value'] == '12.0000'
    with Session(engine) as db, db.begin():
        db.scalar(price_economics.policy_query('one', 'sku', 'wb')).effective_until = business_day(now()) - timedelta(days=1)
    assert read(api)['fees_pct']['value'] == '50.0000'


def test_ozon_maximum_price_minimum_and_explain(api, engine):
    with Session(engine) as db, db.begin():
        seed_promos(db)
        fixture.products(db, 'one')
        fixture.zero_candidate(db, 'one')
    promo = api.get('/v3/sales/promos', params={'identity': 'ms4-ozon'}).json()['items'][0]
    ozon = next(row for row in promo['items'] if row['source_sku'] == '2001')
    assert (ozon['action_price'], ozon['seller_price'], ozon['price_source'], ozon['profit']) == (
        '0.00', '100.25', 'max_action_price', '32.00',
    )
    assert ozon['economics_source']['kind'] == 'sku'
    day = business_day(now()).isoformat()
    why = api.post('/v3/explain', json={'source': 'promo_margin', 'metric': 'profit', 'period': {'since': day, 'until': day},
                'filters': {'identity': 'ms4-ozon', 'source_sku': '2001'}}).json()
    assert why['value'] == '32.00'
    assert any('максимальной цене' in row['text'] for row in why['freshness'])
    assert any('Факты SKU' in row['text'] for row in why['freshness'])
    assert any('версия 1' in row['text'] for row in why['freshness'])
    floors = api.put('/v3/sales/price-floors', json={'margin_pct': '20', 'items': [
        {'sku_id': 'sku', 'provider': 'ozon', 'expected_amount': None},
    ]})
    assert floors.status_code == 200, floors.text
    assert floors.json()['items'][0]['amount'] == '81.87'
    assert floors.json()['items'][0]['economics_source']['kind'] == 'sku'
    rule = create_rule(api, kind='promo', provider='ozon', settings={'max_step_pct': '20', 'min_margin_pct': '30'})
    preview = trial(api, rule)
    candidate = next(item for item in preview['items'] if item['kind'] == 'promo_join' and item['eligible'])
    assert candidate['price_source'] == 'max_action_price'
    response = generate(api, rule, preview)
    assert response.status_code == 201, response.text
    draft = next(item for item in response.json()['items'] if item['kind'] == 'promo_join')
    assert draft['preview']['economics_source']['kind'] == 'sku' and draft['payload']['action_price'] == '100.25'


@pytest.mark.parametrize('change', ['none', 'facts', 'live_before', 'live_after'])
def test_calculated_price_draft_rechecks_facts_and_stays_dry(api, engine, monkeypatch, change):
    with Session(engine) as db, db.begin():
        sku = db.get(SKU, 'sku')
        sku.cost = Decimal('62.00')
        db.get(MarketplaceOffer, 'offer').unit_factor = 1
        fixture.fact(db, 'one', 'sku')
        fixture.price_target(db, 'one')
    rule = create_rule(api, settings={'max_step_pct': '25', 'min_margin_pct': '20'})
    preview = trial(api, rule)
    candidate = preview['items'][0]
    assert candidate['eligible'], candidate
    assert candidate['economics_source']['kind'] == 'sku'
    assert candidate['after']['price'] == '110'
    response = generate(api, rule, preview)
    assert response.status_code == 201, response.text
    draft = response.json()['items'][0]
    assert any('Ставки рассчитаны по фактам' in text for text in draft['preview']['validation_warnings'])
    assert draft['preview']['economics_source']['kind'] == 'sku'
    assert api.get('/v3/autopilot/decisions').json()['items'][0]['preview']['calculated_economics'] is True
    if change == 'facts':
        with Session(engine) as db, db.begin():
            db.get(SKU, 'sku').cost += Decimal('1.00')
    if change == 'live_before':
        live(monkeypatch)
    api.app.state.user = {**USER, 'id': 'manager', 'roles': ['marketplace_manager']}
    path = f"/v3/actions/{draft['id']}"
    result = api.post(path + '/confirm', json={'version': 1})
    if change in ('facts', 'live_before'):
        assert result.status_code == 409
        return
    assert result.status_code == 200, result.text
    if change == 'live_after':
        live(monkeypatch)
    executor = Mock(side_effect=AssertionError('Calculated rates cannot reach a connector'))
    mp_action_worker.tick(engine, executor_factory=executor)
    assert api.get(path).json()['status'] == 'dry_run_ok'
    executor.assert_not_called()


def test_dated_cost_precision_is_preserved_until_rounding_the_minimum(api, engine):
    with Session(engine) as db, db.begin():
        fixture.dated_cost(db, 'one', 'sku', 1, '65.004000')
        fixture.fact(db, 'one', 'sku', commission=100, ads=50, storage=0, logistics=0)
    assert read(api)['cost']['value'] == '65.004'
    response = api.put('/v3/sales/price-floors', json={'margin_pct': '20', 'items': [
        {'sku_id': 'sku', 'provider': 'wb', 'expected_amount': None},
    ]})
    assert response.status_code == 200, response.text
    assert response.json()['items'][0]['amount'] == '100.01'


@pytest.mark.parametrize(('joined', 'plan', 'currency', 'price', 'fallback'), [
    (False, None, 'RUB', '100.25', True),
    (False, '0.00', 'RUB', '100.25', True),
    (False, '93.00', 'RUB', '93.00', False),
    (True, '0.00', 'RUB', None, False),
    (False, '0.00', 'USD', None, False),
])
def test_ozon_maximum_only_applies_to_ruble_candidates(joined, plan, currency, price, fallback):
    from types import SimpleNamespace
    from apps.api.services.marketplace_promo_rules import snapshot_term
    row = SimpleNamespace(provider='ozon', currency=currency, external_sku='2001', in_action=joined,
                          plan_price=Decimal(plan) if plan else None, plan_discount=None, captured_at=now(),
                          raw={'max_action_price': {'currency': 'RUB', 'amount': '100.25'}})
    terms = snapshot_term(row, None)
    assert terms['seller'] == (Decimal(price) if price else None)
    assert (terms['price_source'] == 'max_action_price') is fallback
