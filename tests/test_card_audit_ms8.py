import os
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from time import perf_counter

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import Audit, now
from apps.api.security import actor
from apps.api.services import ads_search, attention_rules, calc_settings, card_audit, lost_revenue, price_economics
from apps.api.services.card_audit_sources import funnel_snapshot
from apps.api.report_schemas import ReportPeriod
from apps.api.services.platform_products import get
from tests.ms8_fixture import ACTOR, seed
from test_platform_api_core import client, engine, offline  # noqa: F401

GET = '/v3/products/issues/audit'
REGISTRY = '/v3/products/audit'


@pytest.fixture
def populated(engine):
    with Session(engine) as db:
        return seed(db)


def use_role(role, tenant='ms8'):
    app.dependency_overrides[actor] = lambda: {**ACTOR, 'roles': [role], 'tenant_id': tenant}


def read(client, path=GET, **kw):
    response = client.get(path, **kw)
    assert response.status_code == 200, response.text
    return response.json()


def test_source_reconciliation_and_groups(client, engine, populated):
    use_role('head')
    report = read(client)
    checks = {item['code']: item for item in report['items']}
    expected = {
        'photos:issues-offer': 'error', 'video:issues-offer': 'warning',
        'required_attributes': 'error', 'missing_words': 'warning', 'position_drop': 'error',
        'rating': 'ok', 'negative_share': 'warning', 'unanswered_review': 'error',
        'unanswered_question': 'error', 'complaints': 'warning',
        'margin': 'warning', 'price_floor': 'error', 'buyer_target': 'warning', 'promo_margin': 'warning',
        'lost_revenue': 'warning', 'stock_cover': 'error',
        'cart': 'error', 'order': 'error', 'returns': 'warning',
        'drr': 'error', 'ad_waste': 'warning', 'bids': 'warning',
    }
    assert {code: checks[code]['status'] for code in expected} == expected
    assert set(item['group'] for item in report['items'] if item['status'] in ('warning', 'error')) == set(card_audit.GROUPS)
    assert all('Отклонений по этой проверке нет' not in item['detail']
               for item in report['items'] if item['status'] in ('warning', 'error'))
    assert all('/' == item['fix']['href'][0] for item in report['items'])
    assert {line['value'] for line in checks['missing_words']['evidence']} >= {'хрустящий'}

    with Session(engine) as db:
        loss = lost_revenue.by_product(db, ACTOR, ['issues'], populated, 'wb')[0]['issues']['amount']['value']
        assert checks['lost_revenue']['impact_rub'] == loss == '6000.12'
        search = ads_search.cluster_search(db, ACTOR, populated, account_id='wb', sku='1')
        assert any(', '.join(row['missing_words']) == 'хрустящий' for row in search['card_checks'])
        sku = get(db, ACTOR, 'issues')
        ctx = price_economics.RateContext(db, ACTOR['tenant_id'], now(), [sku])
        inputs = price_economics.resolved_inputs(price_economics.resolve_rates(ctx, sku, 'wb'))
        profit, margin = price_economics.margin_at_price(inputs, Decimal('200.00'))
        per_unit = {line['label']: line['value'] for line in checks['margin']['evidence']}
        assert Decimal(per_unit['Маржа, %']) == margin == Decimal('20.00')
        assert Decimal(per_unit['Прибыль за единицу продажи, ₽']) == profit

    total = sum(Decimal(item['impact_rub']) for item in report['items'] if item['impact_rub'] is not None)
    assert {item['code'] for item in report['items'] if item['impact_rub'] is not None} == {'lost_revenue', 'ad_waste'}
    assert Decimal(report['summary']['impact_rub']) == total == Decimal('6320.12')
    for metric in ('score', 'impact_rub'):
        body = {'source': 'card_audit', 'metric': metric, 'period': report['period'], 'filters': {'sku': 'issues'}}
        response = client.post('/v3/explain', json=body)
        assert response.status_code == 200, response.text
        data = response.json()
        assert Decimal(data['value']) == Decimal(report['summary'][metric])
        if metric == 'score':
            assert sum(Decimal(term['value'])*(1 if term['operator'] == '+' else -1) for term in data['formula']) == Decimal(data['value'])
        else:
            assert sum(Decimal(row['value']) for row in data['rows']['items']) == total


def test_empty_profiles_and_roles(client, populated):
    use_role('head')
    clean = read(client, '/v3/products/clean/audit')
    assert clean['summary']['score'] == 100 and clean['summary']['impact_rub'] is None
    assert not any(item['status'] in ('warning', 'error') for item in clean['items'])
    no_ads = read(client, '/v3/products/no-ads/audit')
    assert not any(item['group'] == 'ads' for item in no_ads['items'])
    ozon = read(client, '/v3/products/ozon-only/audit')
    assert ozon['providers'] == ['ozon']
    assert next(item for item in ozon['items'] if item['code'].startswith('content_rating:'))['status'] == 'warning'
    assert all(item['status'] == 'no_data' for item in ozon['items'] if item['group'] == 'search')
    no_cost = read(client, '/v3/products/no-cost/audit')
    assert next(item for item in no_cost['items'] if item['code'] == 'cost')['status'] == 'error'
    other_window = read(client, params={'days': 14})
    assert next(item for item in other_window['items'] if item['code'] == 'cart')['status'] == 'no_data'
    assert client.get(GET, params={'days': 91}).status_code == 422
    use_role('marketplace_manager')
    report = read(client)
    assert not report['finance_visible'] and report['summary']['impact_rub'] is None
    assert all(item['status'] == 'no_data' and not item['evidence'] for item in report['items'] if item['group'] in ('ads', 'economics'))
    assert not any(item['impact_rub'] for item in report['items'])
    body = {'source': 'card_audit', 'metric': 'impact_rub', 'period': report['period'], 'filters': {'sku': 'issues'}}
    explanation = client.post('/v3/explain', json=body).json()
    assert explanation['hidden'] and not explanation['rows']
    assert all(row['summary']['impact_rub'] is None for row in read(client, REGISTRY)['items'])
    use_role('head', 'another')
    assert client.get(GET).status_code == 404
    assert read(client, REGISTRY)['total'] == 0
    app.dependency_overrides.pop(actor)
    assert client.get(GET).status_code == client.get(REGISTRY).status_code == 401


def test_registry_filtering_and_pagination(client, populated):
    use_role('head')
    total = read(client, REGISTRY)
    assert total['total'] == 5
    assert total['attention_total'] == 3
    page = read(client, REGISTRY, params={'limit': 1, 'sort': 'impact'})
    assert page['items'][0]['sku_id'] == 'issues'
    assert page['next_offset'] == 1 and page['attention_total'] == total['attention_total']
    second = read(client, REGISTRY, params={'limit': 1, 'offset': 1})
    assert second['items'][0]['sku_id'] != page['items'][0]['sku_id']
    ozon = read(client, REGISTRY, params={'provider': 'ozon', 'category': 'Снеки', 'group': 'content', 'errors_only': True})
    assert ozon['total'] == 0 and ozon['attention_total'] == 1
    errors = read(client, REGISTRY, params={'provider': 'wb', 'category': 'Орехи', 'group': 'economics', 'errors_only': True})
    assert {item['sku_id'] for item in errors['items']} == {'issues', 'no-cost'}
    assert errors['attention_total'] == 2


def test_task_permission_deduplication_and_audit(client, engine, populated):
    path = GET + '/tasks'
    body = {'provider': 'wb', 'code': 'photos:issues-offer'}
    use_role('viewer')
    assert client.post(path, json=body).status_code == 403
    assert not any(item['fix']['can_create_task'] for item in read(client)['items'])
    use_role('marketplace_manager')
    first = client.post(path, json=body)
    assert first.status_code == 200, first.text
    assert first.json()['created'] and not first.json()['can_open']
    second = client.post(path, json=body).json()
    assert second == {'id': first.json()['id'], 'created': False, 'can_open': False}
    use_role('head')
    assert client.post(path, json=body).json()['can_open']
    use_role('marketplace_manager')
    assert client.post(path, json={**body, 'code': 'cost'}).status_code == 409
    assert client.post(path, json={**body, 'code': 'made-up'}).status_code == 404
    with Session(engine) as db:
        found = list(db.scalars(select(Audit).where(Audit.action == 'card_audit.task_created')))
        assert len(found) == 1


@pytest.mark.parametrize('fix1', [False, True], ids=['full-windows', 'weekly-captures'])
def test_audit_throughput_250_sku(engine, fix1):
    with Session(engine) as db:
        window = seed(db, 250, fix1=fix1)
    with Session(engine) as db:
        begin = perf_counter()
        listing = card_audit.audit_registry(db, ACTOR, {})
        registry_seconds = perf_counter() - begin
    with Session(engine) as db:
        begin = perf_counter()
        detail = card_audit.audit_sku(db, ACTOR, 'issues', window)
        detail_seconds = perf_counter() - begin
    print(f'MS8 fixture (fix1={fix1}), cold reads: registry {registry_seconds:.3f}s, SKU {detail_seconds:.3f}s')
    assert listing['total'] == 250 and detail['summary']['errors']
    # The nightly check runs two niced pytest shards in parallel and widens the budget via PERF_BUDGET_FACTOR.
    budget = float(os.getenv('PERF_BUDGET_FACTOR', '1'))
    assert registry_seconds < 2 * budget and detail_seconds < 1 * budget


def test_empty_registry_and_unlinked_sku(client, engine):
    from apps.api.models import SKU
    use_role('head')
    assert read(client, REGISTRY)['items'] == []
    assert client.get(GET).status_code == 404
    with Session(engine) as db, db.begin():
        db.add(SKU(id='unlinked', tenant_id='ms8', code='UNLINKED', name='Без офферов', category='Снеки',
                   stock=0, price=0, cost=0, status='active'))
    data = read(client, '/v3/products/unlinked/audit')
    assert not data['items'] and data['summary']['score'] is None and data['reason']


def test_funnel_matches_windows_without_overlapping_or_imputing_missing_counters():
    offer = SimpleNamespace(account_id='account', external_sku='1')

    def bucket(since, until, opens, carts, orders):
        return {'period': {'start': f'2026-11-{since:02d}', 'end': f'2026-11-{until:02d}'},
                'openCount': opens, 'cartCount': carts, 'orderCount': orders}

    fact = SimpleNamespace(raw={'selected': bucket(8, 14, 100, 50, 20), 'past': bucket(1, 7, 300, 50, 10)})
    overlap = SimpleNamespace(raw={'selected': bucket(5, 11, 1000, 750, 500)})
    facts = {('account', '1'): [fact, overlap]}
    assert funnel_snapshot([offer], facts, ReportPeriod(since=date(2026, 11, 1), until=date(2026, 11, 14))) == (
        Decimal('25.0'), Decimal('30.0'))
    assert funnel_snapshot([offer], facts, ReportPeriod(since=date(2026, 11, 2), until=date(2026, 11, 14))) == (None, None)
    del fact.raw['past']['orderCount']
    assert funnel_snapshot([offer], facts, ReportPeriod(since=date(2026, 11, 1), until=date(2026, 11, 14))) == (
        Decimal('25.0'), None)


@pytest.fixture
def weekly_captures(engine):
    with Session(engine) as db:
        return seed(db, fix1=True)


def findings(report):
    return {item['code']: item for item in report['items']}


def evidence(item):
    return {entry['label']: entry for entry in item['evidence']}


def test_fix1_reconciles_audit_with_calculators_on_weekly_captures(client, engine, weekly_captures):
    use_role('head')
    report = read(client)
    checks = findings(report)
    margin = evidence(checks['margin'])
    with Session(engine) as db:
        assert attention_rules.margin_target(attention_rules.read(db, ACTOR)) is None
        assert calc_settings.get(db, ACTOR['tenant_id'], 'supply.lead_days') is None
        assert calc_settings.get(db, ACTOR['tenant_id'], 'ads.target_cpo') is None
        sku = get(db, ACTOR, 'issues')
        ctx = price_economics.RateContext(db, ACTOR['tenant_id'], now(), [sku])
        inputs = price_economics.resolved_inputs(price_economics.resolve_rates(ctx, sku, 'wb'))
        profit, rate = price_economics.margin_at_price(inputs, Decimal('200'))
        assert Decimal(margin['Маржа, %']['value']) == rate
        assert Decimal(margin['Прибыль за единицу продажи, ₽']['value']) == profit
    assert checks['margin']['status'] == 'ok' and margin['Источник порога']['value'] == 'Порог аудита'
    assert checks['margin']['fix']['hint_link'] == '/settings?tab=attention'

    replenishment = read(client, '/v3/supply/replenishment')['data']
    lines = {row['id']: row for row in replenishment['items']}
    for sku, expected in [('issues', 'error'), ('no-ads', 'warning'), ('clean', 'ok')]:
        stock = findings(read(client, f'/v3/products/{sku}/audit'))['stock_cover']
        line = lines[sku]
        values = evidence(stock)
        assert stock['status'] == expected
        assert values['Хватит на, дней']['value'] == line['days_stock']
        assert int(values['Срок поставки, дн.']['value']) == line['lead_days'] == 14
        assert int(values['Цель запаса, дн.']['value']) == line['target_days'] == 24

    for code in ('cart', 'order'):
        check = checks[code]
        period = evidence(check)
        end = weekly_captures.until
        assert check['status'] == 'error'
        assert f'Неделя {end - timedelta(days=6):%d.%m}–{end:%d.%m}' in check['detail']
        assert period['Текущая конверсия, %']['since'] == str(end - timedelta(days=6))
        assert period['Прошлая конверсия, %']['until'] == str(end - timedelta(days=7))
        assert period['SKU в медиане']['value'] == '2'  # no-ads has a different week
    assert checks['bids']['status'] == 'warning'
    bids = evidence(checks['bids'])
    assert Decimal(bids['Медиана CPO, ₽']['value']) == 20
    assert any('Кандидат поднять ставку' in label and 'хрустящий арахис' in label for label in bids)
    assert any('Кандидат снизить ставку' in label and 'солёный арахис' in label for label in bids)
    assert checks['bids']['fix']['href'] == '/autopilot?rule=wb%3Aads_bid'
    few = findings(read(client, '/v3/products/clean/audit'))['bids']
    assert few['status'] == 'no_data' and 'минимум 3 кластера' in few['detail']


def test_fix1_distinguishes_unconfigured_from_missing_and_explains_coverage(client, weekly_captures):
    use_role('head')
    report = read(client)
    checks = findings(report)
    assert checks['price_floor']['status'] == checks['buyer_target']['status'] == 'not_configured'
    for sku, channel in [('ozon-only', 'Ozon'), ('ym-only', 'Яндекс Маркет')]:
        disabled = read(client, f'/v3/products/{sku}/audit')
        profile = findings(disabled)
        for code in ('rating', 'negative_share', 'complaints', 'unanswered_review', 'unanswered_question'):
            item = profile[code]
            assert item['status'] == 'not_configured' and channel in item['detail']
            assert item['fix']['href'] == '/settings?tab=synchronizations' and not item['fix']['can_create_task']
        for code in ('required_attributes', 'promo_margin'):
            assert profile[code]['status'] == 'not_configured'
        summary = disabled['summary']
        assert summary['not_configured'] == sum(item['status'] == 'not_configured' for item in disabled['items'])
        assert summary['checked'] + summary['no_data'] + summary['not_configured'] == len(disabled['items'])
        body = {'source': 'card_audit', 'metric': 'score', 'period': disabled['period'], 'filters': {'sku': sku}}
        gaps = client.post('/v3/explain', json=body).json()['gaps']
        assert f'Не настроено: {summary["not_configured"]}.' in [note['text'] for note in gaps]
        assert any(note['href'] == '/settings?tab=synchronizations' and channel in note['text'] for note in gaps)
    assert read(client, REGISTRY, params={'provider': 'ym', 'group': 'feedback', 'errors_only': True})['total'] == 0


def test_fix1_marks_loss_and_works_without_lead_time(client, engine, weekly_captures):
    from apps.api.marketplace_work_models import MarketplaceFact
    from apps.api.workspace_v2_models import WorkspaceSignalRule

    use_role('head')
    path = '/v3/products/no-ads/audit'
    assert findings(read(client, path))['margin']['status'] == 'warning'
    with Session(engine) as db, db.begin():
        rule = db.scalar(select(WorkspaceSignalRule))
        rule.config = {'days': 24, 'lead_days': 0}
        price = db.scalar(select(MarketplaceFact).where(MarketplaceFact.kind == 'prices', MarketplaceFact.external_sku == '3'))
        price.raw = {'sizes': [{'price': 120}], 'discount': 0}
        price.amount = 120
    checks = findings(read(client, path))
    assert checks['margin']['status'] == 'error' and 'Убыток на единицу продажи' in checks['margin']['detail']
    assert checks['stock_cover']['status'] == 'warning' and 'Срок поставки не задан' in checks['stock_cover']['detail']
    assert findings(read(client, '/v3/products/clean/audit'))['stock_cover']['status'] == 'ok'


def test_fix1_score_sort_checks_coverage_before_nominating_best_skus(client, weekly_captures, monkeypatch):
    use_role('head')
    statuses = {
        'issues': ('ok', 'not_configured', 'no_data', 'no_data'),
        'clean': ('ok', 'not_configured', 'no_data'),
        'no-ads': ('warning', 'ok', 'no_data'),
    }

    def checks(source, key, can_task, *, summary_only):
        assert summary_only
        return [dict(group='content', status=state, impact_rub=None, title=state)
                for state in statuses.get(key[0], ('no_data',))]

    monkeypatch.setattr(card_audit, 'run_checks', checks)
    for direction, ordered in [('desc', ['clean', 'no-ads', 'issues']), ('asc', ['no-ads', 'clean', 'issues'])]:
        rows = read(client, REGISTRY, params={'sort': 'score', 'direction': direction})['items']
        assert [row['sku_id'] for row in rows[:3]] == ordered
        by_id = {row['sku_id']: row['summary'] for row in rows}
        assert by_id['issues']['low_coverage'] and not by_id['clean']['low_coverage']
        assert by_id['issues']['score'] == by_id['clean']['score'] == 100
