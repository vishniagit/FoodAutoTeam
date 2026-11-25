"""Offline registry pagination and exact elasticity explanations."""
import json
from datetime import date, timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from apps.api.custom_models import CustomField, CustomFieldValue
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob, MarketplaceOffer
from apps.api.models import SKU, Task, now
from apps.api.mp_action_models import MPAction
from apps.api.report_models import FactSKUDay
from apps.api.security import actor
from apps.api.services import ai_table_sources
from apps.api.signal_models import SalesSignalEvaluation
from apps.api.workspace_models import Review
from test_platform_api_core import client, engine, offline, user  # noqa: F401
from test_platform_v3_explain import explain


UNTIL = date(2026, 10, 31)
SINCE = UNTIL - timedelta(weeks=13) + timedelta(days=1)
PERIOD = f'2026-09-01:{UNTIL}'
WINDOW = {'since': '2026-09-01', 'until': str(UNTIL)}


def sales_rows(db, inventory, providers=('wb', 'ozon', 'ym'), normalized=True):
    for provider in providers:
        db.add(MarketplaceAccount(id=provider, tenant_id='pa1', provider=provider, account_key='primary',
                                  label=provider, secret_ref='fixture'))
        db.add(MarketplaceJob(tenant_id='pa1', account_id=provider, stream_id='fixture', kind='sales',
            status='done', since=SINCE, until=UNTIL, next_attempt_at=now()))
    for index, (identity, markets) in enumerate(inventory):
        db.add(SKU(id=identity, code=identity, name=identity, tenant_id='pa1', status='active',
                   category='fixture', stock=0, price=100, cost=20))
        for provider in markets:
            db.add(MarketplaceOffer(tenant_id='pa1', account_id=provider, external_sku=identity, sku_id=identity))
            for offset in range((UNTIL - SINCE).days + 1):
                at = SINCE + timedelta(days=offset)
                phase = 0 if offset < 35 else 1 if offset < 63 else 2
                units = (37, 26, 21)[phase] + index % 9
                price = (100, 128, 161)[phase] + index % 5
                if normalized:
                    db.add(FactSKUDay(tenant_id='pa1', account_id=provider, provider=provider, offer=identity,
                        sku_id=identity, grain='offer', day=at,
                        units=units, revenue=price * units, revenue_operational=price * units,
                        seller_units=units, seller_amount=price * units, buyer_amount=(price - 7) * units))
                db.add(MarketplaceFact(tenant_id='pa1', account_id=provider, kind='sales', category='sale',
                    day=at, source_id=f'{identity}:{at}', external_sku=identity, quantity=units, amount=price * units,
                    raw={'priceWithDisc': price, 'finishedPrice': price - 7}, job_id='fixture', payload_hash='fixture'))


def assert_pages(client, path, params, expected):
    def read(**extra):
        response = client.get(path, params={**params, **extra})
        assert response.status_code == 200, response.text
        return response.json()

    def drain(only):
        result, cursor = [], None
        for _ in range(20):
            options = {'cursor': cursor} if cursor else {}
            page = read(limit=1, only_attention=str(only).lower(), **options)
            assert page['attention_total'] == len(expected)
            assert len(page['items']) <= 1
            result.extend(page['items'])
            cursor = page['next_cursor']
            if not cursor:
                return result
        pytest.fail('cursor failed to finish')

    full = drain(False)
    actual = drain(True)
    assert len(full) > len(expected)
    assert {r['id'] for r in actual} == set(expected)
    assert actual == [r for r in full if r.get('attention')]


@pytest.fixture
def registries(engine, monkeypatch):
    instant = now()
    with Session(engine) as db, db.begin():
        db.add(MarketplaceAccount(id='wb', tenant_id='pa1', provider='wb', account_key='primary',
                                  label='WB', secret_ref='fixture'))
        db.add(CustomField(id='lane', tenant_id='pa1', entity='task', key='lane', label='Lane',
                           type='number', active=True, created_by='person'))
        db.add(CustomField(id='include', tenant_id='pa1', entity='product', key='include', label='Include',
                           type='bool', active=True, created_by='person'))
        for index in range(4):
            identity = str(index)
            marked = index != 0
            sku = f'sku-{index}'
            db.add(SKU(id=sku, code=sku, name=sku, tenant_id='pa1', category='included' if index < 3 else 'excluded',
                       status='active', price=100, cost=20, stock=0))
            db.add(CustomFieldValue(tenant_id='pa1', entity='product', field_id='include', object_id=sku,
                                    value=index >= 1, updated_by='person'))
            task = f'task-{index}'
            db.add(Task(id=task, title=task, tenant_id='pa1', role='head', source='manual', status='open',
                        due_at=instant - timedelta(days=2) if marked else None, created_at=instant))
            db.add(CustomFieldValue(tenant_id='pa1', entity='task', field_id='lane', object_id=task,
                                    value=str(index), updated_by='person'))
            signal_task = f'signal-{index}'
            db.add(Task(id=signal_task, title=signal_task, tenant_id='pa1', role='head',
                        source='sales_signal_stock_coverage', status='open', created_at=instant))
            signal = dict(kind='stock_coverage', state='risk' if marked else 'clear', cover_days='1', lead_days='5')
            db.add(SalesSignalEvaluation(id=signal_task, tenant_id='pa1', sku_id=sku, kind='stock_coverage',
                policy_version=1, business_date=instant.date(), source_hash=identity, state=signal['state'],
                snapshot={'signals': [signal]}, task_id=signal_task, actor='person', created_at=instant))

            db.add(MPAction(id=f'decision-{index}', tenant_id='pa1', provider='wb' if index < 3 else 'ozon',
                kind='price', subject=sku, status='failed' if marked else 'draft',
                payload={}, preview={}, created_by='person', created_at=instant))
            db.add(MPAction(id=f'card-{index}', tenant_id='pa1', provider='wb' if index < 3 else 'ozon',
                kind='card_update', subject=sku, status='failed' if marked else 'draft',
                payload={'factory': {'sku_id': sku}}, preview={}, created_by='person'))
        db.add(Review(id='legacy', source_id='legacy', tenant_id='pa1', channel='WB', status='new', sku_id='sku-0',
                      text='legacy review', rating=5, safety_flag=False, created_at=instant - timedelta(days=7)))
        for identity, status, raw in [
            ('fact-marked', 'waiting', {'createdDate': (instant - timedelta(days=8)).isoformat()}),
            ('fact-answered', 'review', {'answer': {'text': 'Answered'}}),
            ('fact-deadline', 'waiting', {'answerDeadline': (instant - timedelta(hours=1)).isoformat(),
                                         'createdAt': instant.isoformat()}),
        ]:
            db.add(MarketplaceFact(id=identity, tenant_id='pa1', account_id='wb', kind='reviews', category=status,
                day=(instant - timedelta(days=7)).date(), source_id=identity, external_sku='fixture',
                quantity=5, raw=raw, job_id='fixture', payload_hash='fixture'))

    # Isolate the product list from stock connectors and make the inventory
    # source for the system table explicit. Both use the actual attention rules.
    from apps.api.services import platform_products
    monkeypatch.setattr(platform_products.workspace_v2, 'metrics', lambda db, tenant, identities, *a, **kw: {
        key: {'stock': 0 if key != 'sku-0' else 50, 'stock_complete': True,
              'account_channels': {'wb': {'unit_factor_confirmed': True, 'stock': 0 if key != 'sku-0' else 50,
                                          'stock_fresh': True}}}
        for key in identities
    })
    load = ai_table_sources.load
    monkeypatch.setattr(ai_table_sources, 'load', lambda db, user, key, since, until: [
        {'id': f'stock-{index}', 'provider': 'wb' if index < 3 else 'ozon',
         'available': 0 if index else 50, 'code': str(index), 'name': str(index)}
        for index in range(4)
    ] if key == 'stocks' else load(db, user, key, since, until))


@pytest.mark.parametrize('path,params,expected', [
    ('/v3/products', {'category': 'included'}, ['sku-1', 'sku-2']),
    ('/v3/factory/queue', {'provider': 'wb'}, ['card-1', 'card-2']),
    ('/v3/autopilot/decisions', {'provider': 'wb', 'kind': 'price'}, ['decision-1', 'decision-2']),
    ('/v3/autopilot/signals', {}, ['signal-1', 'signal-2', 'signal-3']),
    ('/v3/tasks', {'source': 'manual', 'custom_filters': json.dumps([
        {'key': 'lane', 'op': 'range', 'from': '0', 'to': '2'}])}, ['task-1', 'task-2']),
    ('/v3/feedback', {'rating': 5}, ['review:legacy', 'fact:fact-marked', 'fact:fact-deadline']),
    ('/v3/tables/system:stocks/rows', {'filters': json.dumps([
        {'key': 'provider', 'op': 'eq', 'value': 'wb'}])}, ['stock-1', 'stock-2']),
])
def test_attention_totals_are_filtered_before_pagination(client, registries, path, params, expected):
    assert_pages(client, path, params, expected)


def test_attention_does_not_bypass_visibility(client, registries):
    app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get('/v3/autopilot/decisions', params={'only_attention': 'true'}).status_code == 403
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    for path in ('/v3/tasks', '/v3/feedback', '/v3/autopilot/signals'):
        result = client.get(path, params={'only_attention': 'true'})
        assert result.status_code == 200, result.text
        assert result.json()['items'] == []
        assert result.json()['attention_total'] == 0


def test_product_attention_total_honors_custom_field_values(client, registries):
    params = {'custom_filters': json.dumps([{'key': 'include', 'op': 'eq', 'value': 'false'}])}
    response = client.get('/v3/products', params=params)
    assert response.status_code == 200, response.text
    assert [r['id'] for r in response.json()['items']] == ['sku-0']
    assert response.json()['attention_total'] == 0


@pytest.mark.parametrize('normalized', [True, False])
def test_elasticity_explanation_matches_screen_with_one_scoped_sales_read(client, engine, normalized):
    providers = ('wb', 'ozon') if normalized else ('wb',)
    with Session(engine) as db, db.begin():
        sales_rows(db, [('solo', ('wb',)), ('multi', providers)], providers, normalized)
    screen = client.get(f'/v3/sales/elasticity?period={PERIOD}').json()
    rows = {(r['id'], r['provider']): r for r in screen['items']}
    assert len(rows) == len(providers) + 1
    assert all(r['elasticity'] is not None for r in rows.values())

    statements = []
    def capture(_, __, query, params, *___):
        if 'sum(fact_sku_day.seller_units)' in query or ('marketplace_facts.raw' in query and 'marketplace_facts.external_sku' in query):
            statements.append((query, params))

    event.listen(engine, 'before_cursor_execute', capture)
    try:
        cases = [('solo', 'all', 'wb'), ('solo', 'wb', 'wb')] + [('multi', provider, provider) for provider in providers]
        for sku, selection, provider in cases:
            statements.clear()
            data = explain(client, 'sales_analysis', 'elasticity', period=WINDOW,
                           filters={'view': 'elasticity', 'sku': sku, 'provider': selection})
            expected = rows[sku, provider]
            assert data['value'] == expected['elasticity']
            assert data['rows']['total'] == len(expected['points'])
            assert len(statements) == 1
            assert sku in statements[0][1]
            assert ('multi' if sku == 'solo' else 'solo') not in statements[0][1]
        if normalized:
            statements.clear()
            filters = {'view': 'elasticity', 'sku': 'multi', 'provider': 'all'}
            data = explain(client, 'sales_analysis', 'elasticity', filters=filters, period=WINDOW)
            assert data['breakdown']['dimension'] == 'provider'
            assert {item['key'] for item in data['breakdown']['items']} == set(providers)
            assert len(statements) == 1
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
