"""MS5 rule, approval and offline WB contract coverage."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.ads_search_models import MarketplaceAdCluster as Cluster
from apps.api.connectors.autopilot import ExecutionError
from apps.api.connectors.mp_actions import AdsClusterBid, action_type
from apps.api.domains.platform_v3.autopilot_schemas import BidSettings
from apps.api.marketplace_work_models import MarketplaceFact as Fact
from apps.api.models import Audit, now
from apps.api.mp_action_models import MPAction
from apps.api.services import ads_bid, ads_search, mp_action_worker
from apps.api.services.marketplace_data_policy import business_day
from apps.api.services.marketplace_work import digest
from tests.test_platform_autopilot import client, engine, generate, no_transport, trial

DAY = business_day(now()) - timedelta(days=1)
LONG = 'длинный запрос для рекламы пищевых товаров из натуральных ингредиентов в семейной упаковке'
SETTINGS = {'cpo': {'target_cpo': '100'}, 'drr': {'target_drr_pct': '10'},
            'position': {'position_min': 3, 'position_max': 5}}


def fact(kind, source, raw, *, campaign='81', sku='42', amount=None, quantity=None, day=DAY,
         tenant='one', account='account'):
    return Fact(tenant_id=tenant, account_id=account, kind=kind, source_id=source, category=campaign,
                external_sku=sku, day=day, amount=amount, quantity=quantity, raw=raw, payload_hash='hash', job_id='fixture')


def seed(db, *, tenant='one', account='account', sku='42', campaign='81', day=DAY, **changes):
    levels = {LONG: (160, 1, 9, 400, 23), 'повышение по расходу': (40, 1, 1, 400, 5),
              'в пределах цели': (105, 1, 5.4, 300, 10), 'мало данных': (10, 1, 9, 299, 19),
              'по кликам': (170, 1, 2, None, 20), 'без показов': (10, 1, 1, None, 25),
              'затраты без заказов': (300, 0, 8, 300, 25), 'вторая минус-фраза': (450, 0, 7, 300, 21)}
    levels.update(changes)
    excluded, archived = 'исключённый кластер', 'архивный кластер'
    fields = dict(tenant=tenant, account=account, sku=sku, campaign=campaign, day=day)
    db.add_all([
        fact('ads_cluster_list', 'list', {'active': [*levels, 'без статистики'], 'archived': [archived],
                                          'excluded': [excluded]}, **fields),
        fact('ads_cluster_list', 'minus', {'minus': ['старая фраза']}, **fields),
        fact('ads', 'ad', {'name': 'Товар', 'views': 400, 'clicks': 22}, amount=230, quantity=1, **fields),
        fact('ads', 'ad-other-sku', {'name': 'Второй товар'}, amount=300, **{**fields, 'sku': '99'}),
        fact('ads', 'ad-today', {}, amount=9000, **{**fields, 'day': day+timedelta(days=1)}),
        fact('orders', 'order', {'priceWithDisc': 1000}, quantity=1, **{**fields, 'campaign': 'ordered'}),
        fact('orders', 'cancelled', {'priceWithDisc': 50000}, quantity=1, **{**fields, 'campaign': 'cancelled'}),
        fact('sales', 'sale', {}, amount=5000, quantity=1, **{**fields, 'campaign': 'sale'}),
    ])
    for term in [*levels, 'без статистики', excluded, archived]:
        db.add(fact('ads_cluster_bids', term, {'phrase': term, 'currency': 'RUB'}, amount=100, **fields))
    for term, (spend, orders, pos, views, clicks) in levels.items():
        db.add(Cluster(tenant_id=tenant, account_id=account, campaign_id=campaign, external_sku=sku, day=day,
                       phrase_key=digest(term), phrase=term, spend=spend, job_id='fixture',
                       metrics={'orders': orders, 'avgPos': str(pos), 'views': views, 'clicks': clicks}))


@pytest.fixture
def wb(engine):
    with Session(engine) as db, db.begin():
        seed(db)
    return engine


def payload(strategy='cpo', **extras):
    return {'kind': 'ads_bid', 'provider': 'wb', 'version': 0, 'enabled': True,
            'settings': {'max_step_pct': '20', 'sku_ids': ['sku'], 'ads_bid': {
                'strategy': strategy, 'campaign_ids': ['81'], 'min_bid': 70, 'max_bid': 125, **SETTINGS[strategy], **extras}}}


def save(client, **extras):
    response = client.put('/v3/autopilot/rules/policy', json=payload(**extras))
    assert response.status_code == 200, response.text
    return response.json()


def candidate(preview, term):
    return next(row for row in preview['items'] if row['title'].endswith(' · ' + term))


@pytest.mark.parametrize('strategy,high,low', [('cpo', 80, 120), ('drr', 80, 120), ('position', 120, 80)])
def test_strategies_and_data_guard(client, wb, strategy, high, low):
    preview = trial(client, save(client, strategy=strategy))
    assert preview['external_requests'] == 0
    for term, expected in [(LONG, high), ('повышение по расходу', low)]:
        row = candidate(preview, term)
        assert row['before'] == {'bid': '100.00'} and row['after'] == {'bid': expected} and row['eligible']
    for term in ('в пределах цели', 'мало данных', 'без статистики', 'исключённый кластер', 'архивный кластер'):
        assert not candidate(preview, term)['eligible']
    assert candidate(preview, 'по кликам')['eligible']
    assert candidate(preview, 'без показов')['eligible'] == (strategy == 'position')
    if strategy == 'drr':
        assert '1\u00a0000,00 ₽' in candidate(preview, LONG)['explanation']
        assert 'ДРР (оценка)' in candidate(preview, LONG)['explanation']
    with Session(wb) as db:
        assert db.scalars(select(MPAction)).all() == []


def test_step_boundaries_and_rounding():
    config = BidSettings(strategy='cpo', target_cpo='10', min_bid=97, max_bid=103)
    assert ads_bid.proposed_rate(Decimal(100), Decimal('.5'), config, Decimal(20)) == 103
    assert ads_bid.proposed_rate(Decimal(100), Decimal('-.5'), config, Decimal(20)) == 97
    assert ads_bid.proposed_rate(Decimal('100.50'), Decimal('.11'), config, Decimal('2.01')) == 102
    assert ads_bid.proposed_rate(Decimal('100.50'), Decimal('-.11'), config, Decimal('2.01')) == 99
    assert ads_bid.proposed_rate(Decimal(100), Decimal('.0999'), config, Decimal(20)) is None
    assert ads_bid.proposed_rate(Decimal(100), Decimal('.1'), config, Decimal(20)) == 103
    assert ads_bid.proposed_rate(Decimal(100), Decimal('.5'), config, Decimal('.99')) is None


def test_sales_fallback_and_period(client, wb):
    with Session(wb) as db, db.begin():
        db.delete(db.scalar(select(Fact).where(Fact.source_id == 'order')))
        db.add(fact('orders', 'outside', {'priceWithDisc': 1}, campaign='ordered', quantity=1, day=DAY-timedelta(days=7)))
    preview = trial(client, save(client, strategy='drr'))
    assert '5\u00a0000,00 ₽' in candidate(preview, LONG)['explanation']


def test_rejection_and_pause_use_distinct_sources(client, wb):
    rule = save(client, reject_spend='300', daily_limit='500')
    preview = trial(client, rule)
    minus = next(row for row in preview['items'] if row['kind'] == 'ads_minus')
    assert minus['before'] == {'norm_queries': ['старая фраза']}
    assert set(minus['after']['norm_queries']) == {'старая фраза', 'затраты без заказов', 'вторая минус-фраза'}
    pause = next(row for row in preview['items'] if row['kind'] == 'ads_campaign_pause')
    assert pause['before'] == {'status': 9} and pause['after'] == {'status': 11}
    assert '530,00 ₽' in pause['explanation'] and 'вчерашнему дню' in pause['explanation']
    response = generate(client, rule, preview)
    assert response.status_code == 201, response.text
    actions = {row['kind']: row for row in response.json()['items']}
    assert actions['ads_minus']['request']['body']['norm_queries'] == minus['after']['norm_queries']
    assert actions['ads_campaign_pause']['request']['path'] == '/adv/v0/pause'
    assert actions['ads_campaign_pause']['request']['body'] == {'id': 81}
    assert generate(client, rule, preview).json()['items'] == []


def prepare(client):
    rule = save(client)
    response = generate(client, rule, trial(client, rule))
    assert response.status_code == 201, response.text
    return response.json()


def confirm(client, item):
    return client.post(f"/v3/actions/{item['id']}/confirm", json={'version': item['version'], 'reason': 'Сверено на стенде'})


@pytest.mark.parametrize('change,error', [('step', 'допустимый шаг'), ('shift', 'Текущая ставка изменилась'),
                                          ('excluded', 'Кластер больше не активен'), ('archived', 'Кластер больше не активен'),
                                          ('bounds', 'Правило биддера изменилось')])
def test_confirm_refreshes_inputs(client, wb, change, error):
    result = prepare(client)
    item = next(row for row in result['items'] if row['payload']['phrase'] == LONG)
    with Session(wb) as db, db.begin():
        if change in ('step', 'shift'):
            db.scalar(select(Fact).where(Fact.source_id == LONG)).amount = 120 if change == 'step' else 99
        elif change in ('excluded', 'archived'):
            row = db.scalar(select(Fact).where(Fact.source_id == 'list'))
            row.raw = {**row.raw, change: [LONG]}
        else:
            from apps.api.autopilot_models import AutopilotPolicy
            db.scalar(select(AutopilotPolicy)).configuration_version += 1
    response = confirm(client, item)
    assert response.status_code == 409 and error in response.json()['detail']
    with Session(wb) as db:
        assert db.get(MPAction, item['id']).version == item['version']


def confirm_group(client, result, items):
    return client.post(f"/v3/actions/batches/{result['batch_id']}/confirm",
                       json={'versions': {item['id']: item['version'] for item in items},
                             'reason': 'Сверено на стенде', 'bid_subset': True})


def test_group_dry_run_never_constructs_connector(client, wb, monkeypatch):
    result = prepare(client)
    items = result['items'][:2]
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'false')
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', 'ads_cluster_bid')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'one')
    monkeypatch.setenv('WB_API_TOKEN', 'synthetic')
    assert confirm_group(client, result, items).status_code == 200
    factory = Mock(side_effect=AssertionError('factory invoked'))
    assert mp_action_worker.tick(wb, executor_factory=factory)['wb'] == 'dry_run_ok'
    factory.assert_not_called()
    with Session(wb) as db:
        rows = [db.get(MPAction, row['id']) for row in items]
        assert all(r.status == 'dry_run_ok' and r.response['external_requests'] == 0 for r in rows)
        assert sorted(len(r.request['body']['bids']) for r in rows) == [1, 2]
        assert len(db.scalars(select(Audit).where(Audit.action == 'mp_action.dry_run_ok')).all()) == 2


def test_pause_and_minus_are_human_confirmed_dry_runs(client, wb):
    rule = save(client, reject_spend='300', daily_limit='500')
    result = generate(client, rule, trial(client, rule)).json()
    items = [item for item in result['items'] if item['kind'] in ('ads_minus', 'ads_campaign_pause')]
    assert len(items) == 2
    for item in items:
        response = confirm(client, item)
        assert response.status_code == 200, response.text
    factory = Mock(side_effect=AssertionError('factory invoked'))
    for _ in items:
        assert mp_action_worker.tick(wb, executor_factory=factory)['wb'] == 'dry_run_ok'
    factory.assert_not_called()


def test_group_submits_once_and_verifies_each_bid_with_mock(client, wb, monkeypatch):
    monkeypatch.setattr(mp_action_worker, 'enabled', lambda *args: True)
    result = prepare(client)
    items = result['items'][:2]
    assert confirm_group(client, result, items).status_code == 200
    state = {item['payload']['phrase']: 100 for item in items}
    wrote = []
    executor = Mock()

    def invoke(method, host, path, body, *, write=False):
        assert host == 'https://advert-api.wildberries.ru' and method == 'POST'
        if write:
            assert path == '/adv/v0/normquery/bids'
            wrote.append(body)
            state.update({entry['norm_query']: entry['bid'] for entry in body['bids']})
            return {}
        assert path == '/adv/v0/normquery/get-bids'
        assert body == {'items': [{'advert_id': 81, 'nm_id': 42}]}
        return {'bids': [{'advert_id': 81, 'nm_id': 42, 'norm_query': term, 'bid_kopecks': value * 100}
                         for term, value in state.items()]}

    executor.request.side_effect = invoke
    at = now()
    for i in range(4):
        value = mp_action_worker.tick(wb, at=at + timedelta(minutes=13*i), executor_factory=lambda *args: executor)
        assert value['wb'] == ('done' if i == 3 else 'running')
        if i == 0:
            with Session(wb) as db:
                follower = db.scalar(select(MPAction).where(MPAction.status == 'confirmed'))
                identity, version = follower.id, follower.version
            response = client.post(f'/v3/actions/{identity}/cancel', json={'version': version})
            assert response.status_code == 409
    assert len(wrote) == 1 and len(wrote[0]['bids']) == 2
    with Session(wb) as db:
        for item in items:
            row = db.get(MPAction, item['id'])
            assert row.status == 'done' and row.response['verified']
            assert Decimal(row.response['readback']['bid']) == row.payload['bid']


def test_wire_ceiling_and_pause_contract():
    def bid(index):
        return {'campaign_id': '81', 'external_sku': '42', 'phrase': str(index), 'bid': 107}
    request = AdsClusterBid.request_for([bid(index) for index in range(100)])
    assert len(request.body['bids']) == 100 and request.body['bids'][99] == {'advert_id': 81, 'nm_id': 42, 'norm_query': '99', 'bid': 107}
    with pytest.raises(ExecutionError):
        AdsClusterBid.request_for([bid(index) for index in range(101)])
    transport = Mock()
    transport.request.return_value = {'adverts': [{'status': 11, 'advert_list': [{'advertId': 81}]}]}
    pause = action_type('wb', 'ads_campaign_pause', {'campaign_id': '81', 'before': {'status': 9}}, transport)
    assert pause.verify(pause.read_current())
    pause.submit()
    transport.request.assert_called_with('GET', 'https://advert-api.wildberries.ru', '/adv/v0/pause', {'id': 81}, write=True)


def test_permission_empty_scope_and_campaign_projection(client, wb):
    rule = save(client)
    result = generate(client, rule, trial(client, rule)).json()
    identity = next(row['id'] for row in result['items'] if row['payload']['phrase'] == LONG)
    manager = {'id': 'manager', 'tenant_id': 'one', 'roles': ['marketplace_manager']}
    client.app.state.user = manager
    assert not client.get('/v3/autopilot/rules').json()['can_configure_bids']
    preview = trial(client, rule)
    assert candidate(preview, LONG)['eligible'] and '160,00' not in candidate(preview, LONG)['explanation']
    assert client.put('/v3/autopilot/rules/policy', json=payload()).status_code == 403
    assert generate(client, rule, preview).status_code == 403
    response = client.get('/v3/actions/' + identity).json()
    assert response['preview']['can_confirm'] is False and 'bid_evidence' not in response['payload']
    assert confirm(client, response).status_code == 403
    from apps.api.report_schemas import ReportPeriod
    window = ReportPeriod(since=DAY-timedelta(days=6), until=DAY)
    with Session(wb) as db:
        data = ads_search.advertising(db, manager, window, 'wb', 'account', '81', '42')
    bid = next(item for item in data['clusters'] if item['phrase'] == LONG)
    assert bid['bid'] == 100 and bid['spend'] is None and bid['bid_proposal']['action_id'] == identity
    client.app.state.user = {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    route = f"/v3/autopilot/rules/{rule['id']}/trial"
    assert client.post(route, json={'version': rule['version']}).status_code == 404
    assert client.get('/v3/actions/' + identity).status_code == 404
    body = payload()
    body['settings']['sku_ids'] = []
    empty = client.put('/v3/autopilot/rules/policy', json=body).json()
    assert trial(client, empty)['items'] == []
