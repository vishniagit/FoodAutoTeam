"""H13 synthetic facts: no marketplace, external network or real Codex."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import socket
import pytest
from fastapi import HTTPException
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from test_reports_v3 import engine, client, user, no_network  # noqa: F401
from apps.api.main import app
from apps.api.models import SKU, Audit
from apps.api.security import actor
from apps.api.local_account_models import LocalAccount
from apps.api.report_models import FactSKUDay as Fact, FACT_METRICS, BITS
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceSnapshot as Snapshot
from apps.api.services import insights_v3 as service, insights_explain as explain, platform_snapshots as snapshots, ai_jobs

PARAMS = dict(since='2026-10-03', until='2026-10-04', compare='previous_period', provider='all', category=None, sku_id=None)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(socket.socket, 'connect', lambda *a: pytest.fail('Network forbidden'))


def seed(db, n=1):
    db.add(Account(id='a', tenant_id='p9', provider='wb', account_key='one', label='WB', secret_ref='unused'))
    for d in range(1, 5):
        db.add(Fact(tenant_id='p9', day=date(2026, 10, d), provider='wb', account_id='a', sku_id=None, offer='', grain='provider',
            complete_mask=sum(BITS.values()), **{m: Decimal(0) for m in FACT_METRICS}))
    for i in range(n):
        sid = f'sku{i}'
        db.add(SKU(id=sid, tenant_id='p9', code=sid, name='Товар '+str(i), category='Еда', stock=0, price=0, cost=0, status='active'))
        db.add(Offer(tenant_id='p9', account_id='a', external_sku=sid, sku_id=sid, unit_factor=1, confirmed_by='test'))
        for d, revenue, units in ((1, 1000, 10), (2, 1000, 10), (3, 1800, 15), (4, 1800, 15)):
            values = {m: Decimal(0) for m in FACT_METRICS}
            values.update(units=units, revenue_operational=revenue, profit_known=500, ads=50)
            db.add(Fact(tenant_id='p9', day=date(2026, 10, d), provider='wb', account_id='a', sku_id=sid, offer=sid, grain='offer',
                complete_mask=sum(BITS.values()), **values))
    db.commit()


@pytest.fixture
def populated(engine, monkeypatch):
    from apps.api.services import price_effect_v2, causes_v2
    monkeypatch.setattr(price_effect_v2, 'report', lambda *a, **kw: {'items': []})
    monkeypatch.setattr(causes_v2, 'drop_causes', lambda *a, **kw: {})
    with Session(engine) as db: seed(db)


@pytest.mark.parametrize('r0,q0,r1,q1,s0,s1', [
    ('1000.01', 3, '1977.77', 7, 12, 25), ('0', 0, '1234.56', 5, 0, 20),
    ('1234.56', 5, '0', 0, 20, 0), ('1000', 10, '3000', 20, None, None),
    ('1000', 10, '500', 4, 20, 10), ('0', 0, '0', 0, None, None)])
def test_attribution_exact(r0, q0, r1, q1, s0, s1):
    delta, factors, _ = service.decomposition(Decimal(r0), Decimal(q0), Decimal(r1), Decimal(q1), Decimal(30), Decimal(30), s0, s1)
    assert sum(Decimal(f['value']) for f in factors if f['value'] is not None) == Decimal(delta)
    if s0 is None: assert factors[1]['value'] is None and factors[1]['reason']
    if not q0 or not q1: assert factors[0]['value'] == '0.00'


def test_units_have_no_price():
    delta, factors, _ = service.decomposition(Decimal(100), Decimal(10), Decimal(5000), Decimal(15), Decimal(30), Decimal(30), 10, 20, monetary=False)
    assert delta == '5.00'
    assert [f['key'] for f in factors] == ['availability', 'demand']
    assert sum(Decimal(f['value']) for f in factors) == 5


def test_normal_empty_incomplete_and_no_history(engine, populated):
    with Session(engine) as db:
        result = service.compute(db, user(), **PARAMS)
        p = result['top_growth'][0]
        assert p['delta'] == '1600.00' and p['complete']
        assert p['factors'][1]['value'] is None
        assert sum(Decimal(f['value']) for f in p['factors'] if f['value'] is not None) == Decimal('1600')
        row = db.scalar(select(Fact).where(Fact.offer == 'sku0', Fact.day == date(2026, 10, 4)))
        row.completeness = {'ads': False}; db.commit()
        result = service.compute(db, user(), **PARAMS)
        assert result['top_growth'][0]['metrics']['ads']['reason']
        row.complete_mask &= ~BITS['units']; db.commit()
        assert not service.compute(db, user(), **PARAMS)['top_growth'][0]['complete']
        empty = service.compute(db, user(tenant='other'), **PARAMS)
        assert empty['top_growth'] == [] and empty['totals']['metrics']['units']['current'] is None


def test_stock_history_and_filter(engine, populated):
    with Session(engine) as db:
        for d, q in ((1, 10), (2, 0), (3, 10), (4, 10)):
            db.add(Snapshot(tenant_id='p9', account_id='a', job_id=f's{d}', kind='stocks', captured_at=datetime(2026, 10, d, 12, tzinfo=timezone.utc),
                payload={'offers': ['sku0'], 'rows': [dict(sku='sku0', kind='stocks', quantity=q)]}))
        db.commit()
        view = service.compute(db, user(), **{**PARAMS, 'sku_id': 'sku0'})
        assert view['sku']['factors'][1]['value'] == '2000.00'
        assert len(view['daily']) == len(view['previous_daily']) == 2
        assert service.compute(db, user(), **{**PARAMS, 'provider': 'ozon'})['top_growth'] == []
        assert service.compute(db, user(), **{**PARAMS, 'category': 'Другое'})['top_growth'] == []


def test_threshold_and_decline(engine, populated):
    with Session(engine) as db:
        for row in db.scalars(select(Fact).where(Fact.offer == 'sku0', Fact.day >= date(2026, 10, 3))):
            row.revenue_operational = Decimal('1200')
        db.commit()
        assert service.compute(db, user(), **PARAMS)['top_growth'] == []
        for row in db.scalars(select(Fact).where(Fact.offer == 'sku0', Fact.day >= date(2026, 10, 3))):
            row.revenue_operational = Decimal('300')
        db.commit()
        assert service.compute(db, user(), **PARAMS)['top_decline'][0]['delta'] == '-1400.00'


def test_manager_redaction_and_tenant(engine, populated):
    with Session(engine) as db:
        view = service.compute(db, user(role='marketplace_manager'), **{**PARAMS, 'sku_id': 'sku0'})
        assert not view['monetary'] and view['unit'] == 'шт'
        assert view['sku']['delta'] == '10.00'
        payload = json.dumps(view)
        assert '1600.00' not in payload and '3600.00' not in payload and '₽' not in payload
        assert 'revenue_operational' not in payload and 'drr_' not in payload
        assert all(p['revenue'] is None and p['price'] is None for p in view['daily'])
        with pytest.raises(HTTPException) as e: service.parameters(db, user(tenant='other'), **{**PARAMS, 'sku_id': 'sku0'})
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e: service.compute(db, {**user(), 'roles': []}, **PARAMS)
        assert e.value.status_code == 403


def test_sql_count_200_skus(engine):
    with Session(engine) as db: seed(db, 200)
    count = []
    def counted(*args): count.append(args[2])
    event.listen(engine, 'before_cursor_execute', counted)
    try:
        with Session(engine) as db:
            result = service.compute(db, user(), **PARAMS)
        assert len(result['top_growth']) == 10
        print('SQL200:', len(count))
        assert len(count) <= 60, len(count)
    finally: event.remove(engine, 'before_cursor_execute', counted)


def test_http_cold_warm_permissions_and_tenant(client, engine, populated):
    who = user(identity='local:head')
    with Session(engine) as db:
        db.add(LocalAccount(id='head', tenant_id='p9', login='h13-head', roles=['head'], password_hash='synthetic')); db.commit()
    app.dependency_overrides[actor] = lambda: who
    url = '/v3/insights?since=2026-10-03&until=2026-10-04'
    r = client.get(url)
    assert r.status_code == 202 and r.headers['retry-after'] == '2' and not r.content
    pk = snapshots.enqueue(engine, who, 'insights', PARAMS)
    assert snapshots.refresh(engine, pk)
    r = client.get(url)
    assert r.status_code == 200, r.text
    assert r.json()['top_growth'][0]['delta'] == '1600.00'
    assert client.get('/v3/insights/sku/foreign?since=2026-10-03&until=2026-10-04').status_code == 404
    app.dependency_overrides[actor] = lambda: {**user(), 'roles': []}
    assert client.get(url).status_code == 403
    assert client.get('/v3/insights/explain/estimate').status_code == 403
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get(url).status_code == 202


def test_periods(engine):
    with Session(engine) as db:
        a, b = service.periods(db, user(), date(2024, 2, 29), date(2024, 3, 1), compare='previous_year')
        assert b.since == date(2023, 2, 28) and b.until == date(2023, 3, 1)
        with pytest.raises(HTTPException): service.periods(db, user(), date(2026, 1, 1), None)


def test_explain_numbers_rounding_and_task_disabled(client):
    facts = {'delta': '1234.56', 'factors': [{'key': 'demand', 'value': '-10.17'}]}
    good = explain.Explanation(summary='Выручка выросла на 1235, спрос снизился на −10,2', factors=[], actions=[])
    explain.validate_output(facts, good)
    with pytest.raises(ValueError): explain.validate_output(facts, good.model_copy(update={'summary': 'Рост на 9999'}))
    assert ai_jobs.spec('change_explain').personal
    r = client.get('/v3/insights/explain/estimate')
    assert r.status_code == 200 and not r.json()['ready']
    assert client.get('/v3/insights/explain/missing').status_code == 404


def test_signals_only_use_week_in_period():
    before = dict(rating=Decimal(4), low=Decimal(1), clicks=None, views=None, funnel=[])
    after = dict(before, low=Decimal(3))
    old = dict(units=Decimal(10), returns=Decimal(1), ads=Decimal(10), revenue_operational=Decimal(100))
    new = dict(old, ads=Decimal(30))
    signals = service.signal_items(old, new, [before, after], True)
    assert next(s for s in signals if s['key'] == 'ads')['values']['drr_delta'] == '20.00'
    assert next(s for s in signals if s['key'] == 'reviews')['values']['low_delta'] == '2.00'
    assert {'ads', 'reviews', 'task'} <= {a['kind'] for a in service.actions('sku', 'demand', signals)}

@pytest.mark.parametrize('invented', [False, True])
def test_explain_queue_gateway_history_and_revocation(client, engine, populated, monkeypatch, invented):
    import asyncio
    from uuid import uuid4
    from sqlalchemy.orm import sessionmaker
    from apps.api.ai_models import AIRouteConfig
    from apps.api.ai_job_models import AIJob
    from apps.api.workspace_models import Employee
    from apps.api.services.ai_gateway import ProviderResult
    with Session(engine) as db:
        db.add(Employee(tenant_id='p9', name='H13', subject='person', roles=['head'], active=True))
        db.add(AIRouteConfig(tenant_id='p9', task_code='change_explain', data_class='internal', provider='mock', model='mock', enabled=True))
        db.commit()
    monkeypatch.setattr(service, 'read', lambda db, user, **params: service.compute(db, user, **params))
    body = {'sku_id': 'sku0', 'since': PARAMS['since'], 'until': PARAMS['until'], 'request_key': str(uuid4())}
    response = client.post('/v3/insights/explain', json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()['id']
    assert client.post('/v3/insights/explain', json=body).json()['id'] == job_id
    class MockProvider:
        name = 'mock'
        region = 'local'
        async def invoke(self, request, model):
            assert '1600.00' in request.input_text and 'Товар' not in request.input_text
            return ProviderResult(payload={'summary': 'Выручка изменилась на '+('9999' if invented else '1600'), 'factors': [], 'actions': []}, cost=Decimal(0), tokens=1)
    factory = sessionmaker(engine)
    with factory() as db: assert ai_jobs.claim(db) == job_id
    asyncio.run(ai_jobs.run(factory, {'mock': MockProvider()}, job_id))
    status = client.get('/v3/insights/explain/'+job_id)
    assert status.status_code == 200, status.text
    assert status.json()['status'] == ('failed' if invented else 'done')
    history = client.get('/v3/insights/explain/history/sku0?since=2026-10-03&until=2026-10-04')
    assert history.status_code == 200 and history.json()['items'][0]['id'] == job_id
    app.dependency_overrides[actor] = lambda: user(identity='another')
    assert client.get('/v3/insights/explain/'+job_id).status_code == 404
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get('/v3/insights/explain/'+job_id).status_code == 404
    app.dependency_overrides[actor] = lambda: user()
    with Session(engine) as db:
        employee = db.scalar(select(Employee).where(Employee.subject == 'person'))
        employee.roles = ['marketplace_manager']; db.commit()
    assert client.get('/v3/insights/explain/'+job_id).status_code == 403


def test_unobserved_offer_does_not_prove_stock(engine, populated):
    with Session(engine) as db:
        db.add(Offer(tenant_id='p9', account_id='a', external_sku='unobserved', sku_id='sku0'))
        db.add(Snapshot(tenant_id='p9', account_id='a', job_id='capture', kind='stocks', captured_at=datetime(2026, 10, 1, 12, tzinfo=timezone.utc),
            payload={'offers': ['sku0'], 'rows': [dict(sku='sku0', kind='stocks', quantity=10)]}))
        db.commit()
        view = service.compute(db, user(), **{**PARAMS, 'sku_id': 'sku0'})
        assert view['previous_daily'][0]['stock'] is None


def test_funnel_inside_window_with_real_causes(engine, populated):
    from types import SimpleNamespace
    raw = {'selected': {'period': {'begin': '2026-10-03', 'end': '2026-10-04'}, 'openCount': 50, 'cartCount': 5, 'orderCount': 2},
           'past': {'openCount': 100, 'cartCount': 20, 'orderCount': 10}}
    f = SimpleNamespace(kind='funnel', day=date(2026, 10, 4), raw=raw, quantity=None)
    from apps.api.report_schemas import ReportPeriod
    period = ReportPeriod(since=date(2026, 10, 3), until=date(2026, 10, 4))
    data = service.combine_signals([('sku0', 'wb', f)], {'sku0'}, period, {'a': 'wb'})
    blank = dict(data, funnel=[])
    values = dict(units=Decimal(10), returns=Decimal(1), ads=Decimal(10), revenue_operational=Decimal(100))
    signal = next(s for s in service.signal_items(values, values, [blank, data], True) if s['key'] == 'funnel')
    assert signal['values']['to_cart_now'] == '10.00'
    assert 'реже' in signal['reason']


def test_explanation_cannot_add_a_hidden_price_factor():
    output = explain.Explanation(summary='Рост спроса', factors=[{'key': 'price', 'text': 'Цена изменилась'}], actions=[])
    with pytest.raises(ValueError):
        explain.validate_output({'factors': [{'key': 'demand', 'value': '5'}]}, output)


def test_margin_uses_report_accrual_basis_not_operational_sales(engine, populated):
    with Session(engine) as db:
        for row in db.scalars(select(Fact).where(Fact.offer == 'sku0')):
            row.revenue = Decimal(900 if row.day.day >= 3 else 800)
        db.commit()
        result = service.compute(db, user(), **PARAMS)
        assert result['totals']['metrics']['margin']['current'] == '55.56'
        assert result['totals']['delta'] == '1600.00'
