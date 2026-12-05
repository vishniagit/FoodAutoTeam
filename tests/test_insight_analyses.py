"""A7 manual control examples. All data local, all network forbidden."""
from datetime import date, timedelta
from decimal import Decimal as D
import json
import socket
import pytest
from sqlalchemy.orm import Session
from fastapi import HTTPException
from test_reports_v3 import engine, client, user, no_network, fixture_facts  # noqa: F401
from apps.api.main import app
from apps.api.security import actor, permissions
from apps.api.local_account_models import LocalAccount
from apps.api.services import insight_analyses as a, platform_snapshots as snapshots, platform_core as core


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(socket.socket, 'connect', lambda *args: pytest.fail('Network forbidden'))


def test_xyz_control():
    from apps.api.services.abc_v2 import variation, xyz
    assert xyz(variation([10]*8)) == 'X'
    assert xyz(variation([0, 20]*4)) == 'Z'
    rows = [dict(abc='A', xyz='X', revenue=core.measure(80)), dict(abc='B', xyz='Y', revenue=core.measure(15)), dict(abc='C', xyz='Z', revenue=core.measure(5))]
    matrix = a.xyz_matrix(rows)
    assert len(matrix) == 9
    assert matrix[0] == dict(abc='A', xyz='X', count=1, share='80.00')
    assert matrix[4]['share'] == '15.00'


def test_inventory_cost_control():
    class Costs:
        def value(self, sku, at):
            assert at == date(2026, 10, 31)
            return sku
    rows = [dict(id='a', available=10, days=100), dict(id='b', available=20, days=30)]
    result = a.inventory_value(rows, Costs(), {'a': D(50), 'b': D(20)}, date(2026, 10, 31))
    # 10 × 50 + 20 × 20 = 900; 500 above 90 days.
    assert result['value'] == '900.00' and result['frozen_value'] == '500.00'
    assert result['frozen_count'] == 1
    incomplete_cost = a.inventory_value(rows, Costs(), {'a': D(50)}, date(2026, 10, 31))
    assert incomplete_cost['value'] is None
    assert incomplete_cost['units'] == '30.00'
    assert a.inventory_value([*rows, dict(id='c', available=None, days=None)], Costs(), {},
                             date(2026, 10, 31))['units'] is None
    hidden = a.inventory_value(rows, Costs(), {}, date(2026, 10, 31), monetary=False)
    assert hidden['value'] is None and hidden['known_value'] is None
    assert a.inventory_value([], Costs(), {}, date(2026, 10, 31))['value'] is None


def test_unloaded_velocity_is_not_zero_stuck_products(engine, monkeypatch):
    from apps.api.services import stock_v2, onec_stock
    monkeypatch.setattr(stock_v2, 'overview', lambda *args: dict(products=[dict(id='a', provider='wb', available=10, days=100, daily='1', quantity_complete=True)], sources=[], missing=[]))
    monkeypatch.setattr(onec_stock, 'overview', lambda *args: dict(snapshot=None))
    with Session(engine) as db:
        result = a.turnover(db, user(role='marketplace_manager'), core.period('2026-10'))
        assert result['units'] == '10.00'
        assert not result['stock_complete']
        assert result['frozen_count'] is None and result['known_frozen_value'] is None
        assert result['items'][0]['days'] is None and not result['complete']


def test_month_forecast_control():
    # October 20: 2,000 fact + 2,800 / 28 × 11 = 3,100.
    assert a.forecast_month(D(2000), D(2800), date(2026, 10, 20)) == 3100
    assert a.forecast_month(D(2000), D(2800), date(2026, 10, 31)) == 2000
    assert a.forecast_month(None, D(2800), date(2026, 10, 20)) is None


def test_elasticity_two_steps_control():
    # +10% price / −20% units => −2; −10% price / +30% units => −3.
    assert a.step_elasticity(D(100), D(110), D(100), D(80)) == -2
    assert a.step_elasticity(D(100), D(90), D(100), D(130)) == -3
    assert a.median([D(-2), D(-3)]) == D('-2.5')
    assert a.step_elasticity(D(100), D(100), D(100), D(100)) is None
    assert a.step_elasticity(None, D(100), D(100), D(100)) is None


def test_elasticity_two_steps_projection(engine, monkeypatch):
    from apps.api.models import SKU
    from apps.api.services import price_effect_v2, sales_coverage
    weeks = [[u, D(p)*u, D(p)*u] for u, p in [(100,100)]*3+[(80,110)]*5+[(104,90)]*5]
    start = date(2026, 8, 1)
    monkeypatch.setattr(price_effect_v2, 'weekly', lambda *args, **kw: ({('sku', 'wb'): weeks}, start))
    monkeypatch.setattr(price_effect_v2, 'market_weeks', lambda *args, **kw: {'wb': [D(1000)]*13})
    monkeypatch.setattr(sales_coverage.SalesCoverage, 'complete', lambda *args: True)
    with Session(engine) as db:
        db.add(SKU(id='sku', tenant_id='p9', code='a', name='Товар', category='Еда', cost=1, stock=0, price=100)); db.commit()
        result = a.elasticity(db, user(), core.period('2026-08-01:2026-10-30'))
        row = result['items'][0]
        assert row['steps'] == 2 and row['elasticity'] == '-1.83'
        assert len(row['points']) == 4 and all(p['market_change'] == '0.00' for p in row['points'])
        one = a.elasticity(db, user(), core.period('2026-08-01:2026-09-01'))['items'][0]
        assert one['steps'] == 1 and one['elasticity'] is None


def test_romi_control():
    # 1,000 ad revenue × 30% − 200 spend => 50% ROMI.
    assert a.romi(D(1000), D(30), D(200)) == 50
    assert a.romi(D(1000), D(10), D(200)) == -50
    assert a.romi(D(1000), None, D(200)) is None
    assert a.romi(D(1000), D(30), D(0)) is None


def test_seasonality_control():
    result = a.seasonality_index([dict(month='2026-08', value='100'), dict(month='2026-09', value='200'), dict(month='2026-10', value='300'), dict(month='2026-11', value=None)])
    assert [r['index'] for r in result] == ['0.50', '1.00', '1.50', None]


def test_buyout_control():
    assert a.buyout(D(100), D(80), D(4)) == dict(buyout='80.00', returns_rate='5.00')
    assert a.buyout(None, D(80), None) == dict(buyout=None, returns_rate=None)
    assert a.buyout(D(0), D(0), D(0)) == dict(buyout=None, returns_rate=None)


def test_complaint_delta_control(monkeypatch):
    from datetime import datetime
    from apps.api.services import platform_feedback
    rows = [dict(created_at=datetime(2026, 10, d), text='Упаковка повреждена', rating=2) for d in (1, 16, 17)]
    monkeypatch.setattr(platform_feedback, 'review_history', lambda *args, **kw: (rows, False))
    result = a.feedback_themes(None, user(), core.period('2026-10-16:2026-10-31'))
    assert result['items'] == [dict(title='Повреждение упаковки', count=2, delta=1)]
    assert result['total'] == 2


def test_competitor_median_control(monkeypatch):
    from apps.api.services import competition
    def row(own):
        return dict(provider='wb', sku_id='a', offer_id='offer', comparisons=[dict(region='Москва', unit='шт', own_quantity='1', median='100')],
                    watches=[dict(comparable=True, region='Москва', unit='шт', own_quantity='1', latest=dict(own_price=own))])
    monkeypatch.setattr(competition, 'overview', lambda *args: dict(items=[row('111'), row('120')]))
    assert a.competition_count(None, user(), 'wb') == (1, 1)
    assert a.competition_count(None, user(), 'ozon') == (0, 0)
    monkeypatch.setattr(competition, 'overview', lambda *args: dict(items=[row('110')]))
    assert a.competition_count(None, user(), 'all') == (0, 1)


PARAMS = dict(since='2026-10-01', until='2026-10-31', provider='all', threshold=90)


def test_empty_and_manager_sources(engine):
    with Session(engine) as db:
        empty = a.compute(db, user(), **PARAMS)
        assert len(empty['items']) == 10
        assert all(r['status'] == 'unavailable' for r in empty['items'])
        manager = a.compute(db, user(role='marketplace_manager'), **PARAMS)
        assert not {'abc', 'elasticity', 'ads', 'margin'} & {r['id'] for r in manager['items']}
        assert '₽' not in json.dumps(manager, ensure_ascii=False, default=str)
        assert all(r['reason'] for r in manager['items'] if r['status'] != 'ok')


def test_actual_facts_period_provider_tenant(engine):
    with Session(engine) as db:
        fixture_facts(db); db.commit()
        data = a.compute(db, user(), **PARAMS)
        abc = next(r for r in data['items'] if r['id'] == 'abc')
        assert '100 %' in abc['answer'] and abc['numbers'][0]['value'] == '1.00'
        assert 'period=2026-10-01%3A2026-10-31' in abc['href']
        wb = a.compute(db, user(), **{**PARAMS, 'provider': 'wb'})
        assert next(r for r in wb['items'] if r['id'] == 'abc')['status'] == 'unavailable'
        other = a.compute(db, user(tenant='other'), **PARAMS)
        assert all(r['status'] == 'unavailable' for r in other['items'])
        channels = a.margins(db, user(), core.period('2026-10'))
        assert channels[0]['profit'] == '160.00'  # 140 profit after ads + 20 ads.


def test_http_validation_permissions_cache(client, engine):
    who = user(identity='local:a7-head')
    with Session(engine) as db:
        fixture_facts(db)
        db.add(LocalAccount(id='a7-head', tenant_id='p9', login='a7-head', roles=['head'], password_hash='fixture'))
        db.commit()
    app.dependency_overrides[actor] = lambda: who
    url = '/v3/insights/analyses?since=2026-10-01&until=2026-10-31'
    response = client.get(url)
    assert response.status_code == 202 and response.headers['retry-after'] == '2' and not response.content
    pk = snapshots.enqueue(engine, who, 'insight_analyses', PARAMS)
    assert snapshots.refresh(engine, pk)
    response = client.get(url)
    assert response.status_code == 200, response.text
    assert len(response.json()['items']) == 10
    assert response.json()['computed_at'] and not response.json()['refreshing']
    assert client.get(url).json() == response.json()
    assert client.get('/v3/insights/analyses?since=2026-10-01').status_code == 422
    assert client.get(url+'&threshold=0').status_code == 422
    paths = ('/v3/sales/elasticity', '/v3/sales/seasonality', '/v3/sales/buyouts', '/v3/finance/channels', '/v3/supply/forecast', '/v3/supply/turnover')
    for path in paths:
        r = client.get(path+'?period=2026-10')
        assert r.status_code == 200, (path, r.text)
    app.dependency_overrides[actor] = lambda: user(role='marketplace_manager')
    assert client.get('/v3/sales/elasticity').status_code == 403
    assert client.get('/v3/finance/channels').status_code == 403
    # Different ACL snapshot cannot fall back to the head's financial payload.
    assert client.get(url).status_code == 202
    app.dependency_overrides[actor] = lambda: {**user(), 'roles': []}
    assert client.get(url).status_code == 403
    for path in paths:
        assert client.get(path).status_code == 403


def test_new_http_empty(client):
    for path in ('sales/elasticity', 'sales/seasonality', 'sales/buyouts', 'finance/channels', 'supply/forecast', 'supply/turnover'):
        r = client.get('/v3/'+path+'?period=2026-10')
        assert r.status_code == 200, (path, r.text)
