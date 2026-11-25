from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from time import perf_counter

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import Audit, now
from apps.api.security import actor
from apps.api.services import ads_search, card_audit, lost_revenue, price_economics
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
        'lost_revenue': 'warning', 'stock_cover': 'warning',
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


def test_audit_throughput_250_sku(engine):
    with Session(engine) as db:
        window = seed(db, 250)
    with Session(engine) as db:
        begin = perf_counter()
        listing = card_audit.audit_registry(db, ACTOR, {})
        registry_seconds = perf_counter() - begin
    with Session(engine) as db:
        begin = perf_counter()
        detail = card_audit.audit_sku(db, ACTOR, 'issues', window)
        detail_seconds = perf_counter() - begin
    print(f'MS8 fixture, cold reads: registry {registry_seconds:.3f}s, SKU {detail_seconds:.3f}s')
    assert listing['total'] == 250 and detail['summary']['errors']
    assert registry_seconds < 2 and detail_seconds < 1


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
