from decimal import Decimal
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.domains.platform_v3.price_rules import router
from apps.api.models import Audit
from apps.api.mp_action_models import MPAction
from apps.api.price_economics_models import PriceEconomicsPolicy
from apps.api.services import mp_action_worker, price_economics
from apps.api.workspace_models import MarketplacePriceFloor
from tests.ms2_fixture import discount_settings, reply_settings, seed
from tests.test_platform_autopilot import ROOT, create_rule, generate, trial, client, engine, no_transport, USER

FLOORS = '/v3/sales/price-floors'


@pytest.fixture
def seeded(client, engine):
    client.app.include_router(router, prefix='/v3')
    with Session(engine) as db, db.begin():
        seed(db)


def floor(provider='wb', before='75.00', after=None, sku='sku'):
    return {'sku_id': sku, 'provider': provider, 'expected_amount': before, 'amount': after}


def test_floor_settings_permissions_empty_cas_batch_and_legacy_default(client, engine, seeded):
    response = client.get(FLOORS, params=[('sku_ids', 'sku'), ('sku_ids', 'ms2-unset')])
    assert response.status_code == 200, response.text
    rows = response.json()['items']
    assert [row['effective'] for row in rows] == ['75.00', '50.00', '50.00', None, None, None]
    assert client.get(FLOORS).status_code == 422
    assert client.get('/v3/sales/promos?identity=missing').status_code == 404
    fills = [floor(), floor('ozon', None)]
    result = client.put(FLOORS, json={'items': fills, 'margin_pct': '20'})
    assert result.status_code == 200, result.text
    assert [Decimal(row['amount']) for row in result.json()['items']] == [Decimal('76.93')] * 2
    assert client.put(FLOORS, json={'items': fills, 'margin_pct': '20'}).status_code == 409
    assert client.put(FLOORS, json={'items': [floor(before='76.93'), floor('ym', None)], 'margin_pct': '20'}).status_code == 422
    with Session(engine) as db:
        assert db.get(MarketplacePriceFloor, ('one', 'sku', 'wb')).amount == Decimal('76.93')
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'marketplace.price_floor_saved')) == 2
    assert client.put(FLOORS, json={'items': [floor(before='76.93')]}).status_code == 200
    assert client.get(FLOORS, params={'sku_ids': 'sku'}).json()['items'][0]['effective'] == '50.00'
    for role in ('marketplace_manager', 'buyer'):
        client.app.state.user = {'id': role, 'roles': [role], 'tenant_id': 'one'}
        response = client.get(FLOORS, params={'sku_ids': 'sku'})
        assert response.status_code == (200 if role == 'marketplace_manager' else 403)
        if response.status_code == 200:
            assert response.json()['can_write'] is False
        assert client.put(FLOORS, json={'items': [floor()]}).status_code == 403
    client.app.state.user = {**USER, 'tenant_id': 'other'}
    assert client.get(FLOORS, params={'sku_ids': 'sku'}).status_code == 404
    assert client.put(FLOORS, json={'items': [floor()]}).status_code == 404
    assert client.get('/v3/sales/promos').json()['items'] == []
    assert client.get('/v3/sales/promos?identity=ms2-promo-wb').status_code == 404


def test_manual_price_buyer_floor_and_promo_floor_use_same_guard(client, engine, seeded):
    payload = {'sku_id': 'sku', 'external_sku': '42', 'price': '90', 'discount': 0, 'before': {'price': '100', 'discount': 0}}
    price = client.post('/v3/actions', json={'provider': 'wb', 'kind': 'price', 'subject': 'sku', 'payload': payload})
    assert price.status_code == 422 and '75,00 ₽' in price.json()['detail']
    promo = {**payload, 'promo_id': '520', 'action_price': '70.00',
             'price_before': payload['before'], 'before': {'joined': False}}
    response = client.post('/v3/actions', json={'provider': 'wb', 'kind': 'promo_join', 'subject': 'sku', 'payload': promo})
    assert response.status_code == 422 and 'ниже минимума 75,00 ₽' in response.json()['detail']
    raised = client.put(FLOORS, json={'items': [floor(after='95')]})
    assert raised.status_code == 200, raised.text
    rule = create_rule(client, settings=discount_settings())
    preview = trial(client, rule)
    candidate = next(item for item in preview['items'] if item['subject'].endswith(':42'))
    assert not candidate['eligible'] and 'ниже минимума 95,00 ₽' in candidate['reason']
    assert generate(client, rule, preview).json()['items'] == []
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(MPAction)) == 0


@pytest.mark.parametrize('step,ceiling,expected,buyer', [('10', None, '110.00', '88.00'), ('5', None, '105.00', '84.00'),
                                                        ('10', '103.90', '103.00', '82.40')])
def test_discount_calculation_dry_confirmation(client, engine, seeded, step, ceiling, expected, buyer):
    rule = create_rule(client, settings=discount_settings(max_step_pct=step, price_ceiling=ceiling))
    preview = trial(client, rule)
    row = next(item for item in preview['items'] if item['subject'].endswith(':42'))
    assert row['eligible'] and row['before']['buyer_price'] == '80.00'
    assert row['after']['price'] == expected and row['after']['buyer_price'] == buyer
    assert ('ограничивает' in row['explanation']) == (buyer != '88.00')
    response = generate(client, rule, preview)
    assert response.status_code == 201, response.text
    action = response.json()['items'][0]
    assert action['status'] == 'draft' and action['kind'] == 'price'
    executor = Mock(side_effect=AssertionError('Live writes disabled'))
    client.app.state.user = {'id': 'manager', 'roles': ['marketplace_manager'], 'tenant_id': 'one'}
    confirmed = client.post(f"/v3/actions/{action['id']}/confirm", json={'version': 1})
    assert confirmed.status_code == 200, confirmed.text
    mp_action_worker.tick(engine, executor_factory=executor)
    assert client.get(f"/v3/actions/{action['id']}").json()['status'] == 'dry_run_ok'
    executor.assert_not_called()


def test_promo_profit_matches_price_economics_and_actions_use_queue(client, engine, seeded):
    promos = client.get('/v3/sales/promos?identity=ms2-promo-wb').json()['items'][0]
    by_external = {row['external_sku']: row for row in promos['items']}
    with Session(engine) as db, db.begin():
        settings = db.scalar(price_economics.policy_query('one', 'sku', 'wb'))
        settings.enabled = True
        snapshot = price_economics.source(db, USER, 'sku', 'wb')
        day = price_economics.now().date()
        expected = price_economics.calculate(snapshot, day, '100.00')
        assert expected['state'] == 'unchanged'
        assert Decimal(by_external['42']['profit']) == Decimal('100.00') * (
            1 - (Decimal(expected['fees_pct']) + Decimal(expected['ad_pct'])) / 100
        ) - Decimal(expected['registered_cost']) - Decimal(expected['logistics_per_unit'])
    assert by_external['42']['margin_pct'] == '35.00' and by_external['44']['profit'] == '1.00'
    rule = create_rule(client, kind='promo', settings={'max_step_pct': '5', 'min_margin_pct': '30'})
    preview = trial(client, rule)
    assert {row['kind'] for row in preview['items'] if row['eligible']} == {'promo_join', 'promo_leave'}
    assert [row['kind'] for row in preview['items'] if row['requires_manual_handling']] == ['promo_leave']
    result = generate(client, rule, preview)
    assert result.status_code == 201, result.text
    drafts = {row['kind']: row for row in result.json()['items']}
    assert drafts['promo_join']['payload']['economics_evidence_id']
    assert drafts['promo_leave']['request'] == {} and drafts['promo_leave']['preview']['validation_errors']
    assert 'Выход требует ручной обработки в кабинете' in drafts['promo_leave']['preview']['validation_warnings']
    ozon = create_rule(client, kind='promo', provider='ozon', settings={'max_step_pct': '5', 'min_margin_pct': '30'})
    ozon_preview = trial(client, ozon)
    assert all(not row['requires_manual_handling'] for row in ozon_preview['items'])
    response = generate(client, ozon, ozon_preview)
    assert response.status_code == 201, response.text
    assert response.json()['items'][0]['kind'] == 'promo_leave'
    updated = client.put(FLOORS, json={'items': [floor(after='95')]})
    assert updated.status_code == 200
    blocked = trial(client, rule)['items'][0]
    assert not blocked['eligible'] and '95,00 ₽' in blocked['reason']


def test_reply_triggers_stop_priority_rotation_photos_rating_and_old_rules(client, engine, seeded):
    old = create_rule(client, kind='reply', settings={'max_step_pct': '5'})
    assert 'reply_triggers' not in old['settings']
    assert all(row['kind'] == 'review_reply' for row in trial(client, old)['items'])
    rule = create_rule(client, kind='reply', version=old['version'], settings=reply_settings())
    preview = trial(client, rule)
    rows = {row['subject'].split(':')[-1]: row for row in preview['items']}
    assert 'ms2-review-5' not in rows and 'ms2-review-6' not in rows
    assert rows['ms2-review-1']['before']['message'].startswith('Вкусный мармелад') and len(rows['ms2-review-1']['before']['message']) >= 1995
    assert rows['ms2-review-1']['after']['text'].startswith('Здравствуйте, Анна!')
    assert rows['ms2-review-2']['after']['text'].startswith('Анна, благодарим за снимок')
    assert rows['ms2-review-4']['after']['text'].startswith('Спасибо за обращение')
    assert rows['ms2-question']['kind'] == 'question_answer'
    assert not rows['ms2-review-3']['eligible'] and 'Стоп-слово' in rows['ms2-review-3']['reason']
    response = generate(client, rule, preview)
    assert response.status_code == 201, response.text
    assert len(response.json()['items']) == 4
    assert generate(client, rule, preview).json()['items'] == []
    client.app.state.user = {'id': 'manager', 'roles': ['marketplace_manager'], 'tenant_id': 'one'}
    assert trial(client, rule)['items'] == preview['items']
    assert generate(client, rule, preview).status_code == 403
    client.app.state.user = {'id': 'buyer', 'roles': ['buyer'], 'tenant_id': 'one'}
    assert client.post(f"{ROOT}/rules/{rule['id']}/trial", json={'version': rule['version']}).status_code == 403
    client.app.state.user = {**USER, 'tenant_id': 'unrelated'}
    assert client.post(f"{ROOT}/rules/{rule['id']}/trial", json={'version': rule['version']}).status_code == 404
