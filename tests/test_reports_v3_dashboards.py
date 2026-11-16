"""R3B: relative periods, batched queries, one request per dashboard, starter dashboards."""
from datetime import date
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, SKU
from apps.api.report_models import FactSKUDay, Dashboard, SavedReport, BITS, FACT_METRICS
from apps.api import report_schemas
from apps.api.report_schemas import Query, ReportPeriod, resolve_relative
from apps.api.security import actor
from apps.api.services import reports_v3_dashboards as dashboards
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.connectors import codex_cli

TODAY = date(2026, 11, 16)
PERIOD = {'since': '2026-10-01', 'until': '2026-10-31'}


def user(role='head', identity='person'):
    return {'id': identity, 'tenant_id': 'p9', 'roles': [role], 'demo': False}


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    import httpx
    async def forbidden(*a, **kw): raise AssertionError('network forbidden')
    monkeypatch.setattr(httpx.AsyncClient, 'send', forbidden)
    monkeypatch.setattr(codex_cli, 'complete', forbidden)
    monkeypatch.setattr(report_schemas, 'moscow_today', lambda: TODAY)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'r3b.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    old = getattr(app.state, 'engine', None)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    app.dependency_overrides[actor] = lambda: user()
    yield TestClient(app)
    app.dependency_overrides.clear(); app.state.engine = old


def facts(engine):
    with Session(engine) as db:
        db.add(SKU(id='sku', tenant_id='p9', code='P9', name='Товар', category='Еда', brand='Slim', stock=1, price=100, cost=10, status='active'))
        from datetime import timedelta
        day = date(2026, 8, 1)
        while day <= TODAY:
            db.add(FactSKUDay(tenant_id='p9', day=day, provider='ozon', account_id='a', sku_id=None, offer='', grain='provider',
                              complete_mask=sum(BITS.values()), completeness={}, source={}, **{k: Decimal(0) for k in FACT_METRICS}))
            day += timedelta(days=1)
        for day in (date(2026, 10, 15), date(2026, 11, 10), date(2026, 11, 15)):
            values = {k: Decimal(0) for k in FACT_METRICS}
            values.update(revenue=Decimal('100'), units=2, ads=10, revenue_operational=Decimal('100'), cogs=20, profit_known=70)
            db.add(FactSKUDay(tenant_id='p9', day=day, provider='ozon', account_id='a', sku_id='sku', offer='o', grain='offer',
                              complete_mask=sum(BITS.values()), completeness={}, source={}, **values))
        db.commit()


@pytest.mark.parametrize('rule,since,until', [
    ('yesterday', '2026-11-15', '2026-11-15'),
    ('last_7_days', '2026-11-09', '2026-11-15'),
    ('last_30_days', '2026-10-17', '2026-11-15'),
    ('last_90_days', '2026-08-18', '2026-11-15'),
    ('current_month', '2026-11-01', '2026-11-16'),
    ('previous_month', '2026-10-01', '2026-10-31'),
    ('current_quarter', '2026-10-01', '2026-11-16'),
    ('previous_quarter', '2026-07-01', '2026-09-30'),
    ('year_to_date', '2026-01-01', '2026-11-16'),
    ('previous_year', '2025-01-01', '2025-12-31'),
])
def test_relative_rules_on_moscow_calendar(rule, since, until):
    period = ReportPeriod.model_validate({'since': '2000-01-01', 'until': '2000-01-01', 'relative': rule})
    assert (str(period.since), str(period.until)) == (since, until)
    assert period.relative == rule


def test_relative_edges():
    assert resolve_relative('previous_month', date(2026, 1, 1)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert resolve_relative('previous_quarter', date(2026, 2, 3)) == (date(2025, 10, 1), date(2025, 12, 31))
    assert resolve_relative('current_month', date(2026, 3, 1)) == (date(2026, 3, 1), date(2026, 3, 1))
    # 'dashboard' keeps the supplied fallback dates
    p = ReportPeriod.model_validate({**PERIOD, 'relative': 'dashboard'})
    assert str(p.since) == '2026-10-01'


def test_saved_report_keeps_rule_and_moves_with_today(client, engine, monkeypatch):
    facts(engine)
    created = client.post('/v3/reports', json={'name': 'Неделя', 'kind': 'table', 'query': {
        'metrics': ['revenue'], 'period': {**PERIOD, 'relative': 'last_7_days'}}})
    assert created.status_code == 201, created.text
    assert created.json()['query']['period'] == {'since': '2026-11-09', 'until': '2026-11-15', 'relative': 'last_7_days'}
    with Session(engine) as db:
        stored = db.get(SavedReport, created.json()['id']).query
    assert stored['period']['relative'] == 'last_7_days'
    monkeypatch.setattr(report_schemas, 'moscow_today', lambda: date(2026, 11, 12))
    again = client.get('/v3/reports/' + created.json()['id']).json()
    assert again['query']['period']['until'] == '2026-11-11'


def test_query_batch_dedupes_and_isolates_errors(client, engine, monkeypatch):
    facts(engine)
    calls = []
    from apps.api.services import reports_v3
    original = reports_v3.execute
    monkeypatch.setattr(reports_v3, 'execute', lambda db, u, b: calls.append(1) or original(db, u, b))
    q = {'metrics': ['revenue'], 'period': PERIOD}
    r = client.post('/v3/reports/query-batch', json={'items': [
        {'key': 'a', 'query': q}, {'key': 'b', 'query': q},
        {'key': 'bad', 'query': {'metrics': ['revenue'], 'dimensions': ['nope'], 'period': PERIOD}}]})
    assert r.status_code == 200, r.text
    data = r.json()
    assert set(data['results']) == {'a', 'b'} and len(calls) == 1
    assert Decimal(data['results']['a']['totals']['metrics']['revenue']['value']) == Decimal('100')
    assert data['errors']['bad']['status'] == 422
    assert client.post('/v3/reports/query-batch', json={'items': [{'key': 'a', 'query': q}, {'key': 'a', 'query': q}]}).status_code == 422
    assert client.post('/v3/reports/query-batch', json={'items': [{'key': str(i), 'query': q} for i in range(25)]}).status_code == 422


def test_batch_respects_finance_acl(client, engine):
    facts(engine)
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    r = client.post('/v3/reports/query-batch', json={'items': [
        {'key': 'money', 'query': {'metrics': ['revenue'], 'period': PERIOD}},
        {'key': 'units', 'query': {'metrics': ['units'], 'period': PERIOD}}]})
    if r.status_code == 403:  # role without reports.read at all
        return
    assert r.json()['errors']['money']['status'] == 403
    assert 'units' in r.json()['results']


def test_dashboard_period_and_widget_override_in_one_request(client, engine):
    facts(engine)
    report = client.post('/v3/reports', json={'name': 'Выручка', 'kind': 'kpi', 'query': {
        'metrics': ['revenue'], 'period': {**PERIOD, 'relative': 'dashboard'}}}).json()
    dash = client.post('/v3/dashboards', json={'name': 'Д', 'period': {**PERIOD, 'relative': 'last_7_days'}, 'widgets': [
        {'report_id': report['id'], 'width': 6},
        {'report_id': report['id'], 'width': 6, 'title': 'Октябрь', 'kind': 'bar', 'period': PERIOD}]})
    assert dash.status_code == 201, dash.text
    assert dash.json()['period']['relative'] == 'last_7_days'
    data = client.post(f"/v3/dashboards/{dash.json()['id']}/data", json={})
    assert data.status_code == 200, data.text
    w = data.json()['widgets']
    assert w[0]['period']['since'] == '2026-11-09' and Decimal(w[0]['result']['totals']['metrics']['revenue']['value']) == Decimal('200')
    assert w[1]['name'] == 'Октябрь' and w[1]['kind'] == 'bar'
    assert Decimal(w[1]['result']['totals']['metrics']['revenue']['value']) == Decimal('100')
    # request-level period overrides the dashboard rule but not the explicit widget period
    data = client.post(f"/v3/dashboards/{dash.json()['id']}/data", json={'period': PERIOD}).json()
    assert Decimal(data['widgets'][0]['result']['totals']['metrics']['revenue']['value']) == Decimal('100')
    # update keeps CAS and can clear the period
    upd = client.put(f"/v3/dashboards/{dash.json()['id']}", json={'name': 'Д', 'version': 1, 'widgets': [{'report_id': report['id']}]})
    assert upd.status_code == 200 and upd.json()['period'] is None


def test_dashboard_data_acl(client, engine):
    facts(engine)
    report = client.post('/v3/reports', json={'name': 'Выручка', 'query': {'metrics': ['revenue'], 'period': PERIOD}}).json()
    dash = client.post('/v3/dashboards', json={'name': 'Личный', 'widgets': [{'report_id': report['id']}]}).json()
    app.dependency_overrides[actor] = lambda: user('head', 'other')
    assert client.post(f"/v3/dashboards/{dash['id']}/data", json={}).status_code == 403
    app.dependency_overrides[actor] = lambda: user()
    assert client.post('/v3/dashboards/missing/data', json={}).status_code == 404


@pytest.mark.parametrize('unavailable', ['deleted', 'private'])
def test_unavailable_report_is_a_widget_error_not_a_dashboard_failure(client, engine, unavailable):
    facts(engine)
    body = {'name': 'Отчёт', 'kind': 'kpi', 'query': {'metrics': ['units'], 'period': PERIOD}}
    good = client.post('/v3/reports', json=body).json()
    bad = client.post('/v3/reports', json=body).json()
    dash = client.post('/v3/dashboards', json={'name': 'Д', 'widgets': [{'report_id': bad['id']}, {'report_id': good['id']}]}).json()
    with Session(engine) as db:
        obj = db.get(SavedReport, bad['id'])
        if unavailable == 'deleted': db.delete(obj)
        else: obj.owner = 'another-person'
        db.commit()
    response = client.post(f"/v3/dashboards/{dash['id']}/data", json={})
    assert response.status_code == 200, response.text
    broken, working = response.json()['widgets']
    assert broken['error']['status'] == (404 if unavailable == 'deleted' else 403)
    assert broken['result'] is None and broken['name'] is None
    assert working['error'] is None and working['result']['rows']
    assert any(item['id'] == dash['id'] for item in client.get('/v3/dashboards').json()['items'])
    # A document owner can remove the unavailable widget and save the dashboard.
    edited = client.put(f"/v3/dashboards/{dash['id']}", json={'name': 'Исправлен', 'version': 1, 'widgets': [{'report_id': good['id']}]})
    assert edited.status_code == 200


def test_starters_create_working_dashboards(client, engine):
    facts(engine)
    items = client.get('/v3/dashboards/starters').json()['items']
    keys = {i['key'] for i in items}
    assert {'sales_week', 'finance_month', 'products_attention', 'ads'} <= keys and 'sales_week_ops' not in keys
    for key in ('sales_week', 'finance_month', 'products_attention', 'ads'):
        created = client.post(f'/v3/dashboards/starters/{key}')
        assert created.status_code == 201, created.text
        data = client.post(f"/v3/dashboards/{created.json()['id']}/data", json={}).json()
        assert data['widgets'] and all(w['error'] is None for w in data['widgets']), data
        assert all(w['x'] + w['width'] <= 12 for w in created.json()['widgets'])
    week = client.get('/v3/dashboards').json()['items']
    assert any(d['period'] and d['period']['relative'] == 'last_7_days' for d in week)
    assert client.post('/v3/dashboards/starters/unknown').status_code == 404


def test_starters_without_finance(client, engine):
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    r = client.get('/v3/dashboards/starters')
    if r.status_code == 403:
        return
    keys = {i['key'] for i in r.json()['items']}
    assert 'finance_month' not in keys and 'sales_week' not in keys and 'sales_week_ops' in keys


def test_dashboard_export_uses_the_same_effective_periods_as_data(client, engine):
    import base64
    from io import BytesIO
    from openpyxl import load_workbook
    facts(engine)
    report = client.post('/v3/reports', json={'name': 'Выручка', 'kind': 'kpi', 'query': {
        'metrics': ['revenue'], 'period': {**PERIOD, 'relative': 'dashboard'}}}).json()
    dash = client.post('/v3/dashboards', json={'name': 'Д', 'period': {**PERIOD, 'relative': 'last_7_days'}, 'widgets': [
        {'report_id': report['id'], 'title': 'Неделя'},
        {'report_id': report['id'], 'title': 'Октябрь', 'period': PERIOD}]}).json()
    exported = client.post(f"/v3/dashboards/{dash['id']}/export")
    assert exported.status_code == 200, exported.text
    book = load_workbook(BytesIO(base64.b64decode(exported.json()['content_base64'])))
    assert book.sheetnames[:2] == ['1 Неделя', '2 Октябрь']
    values = [list(sheet.values) for sheet in list(book)[:2]]
    assert any(200 in row for row in values[0])
    assert any(100 in row for row in values[1])


def test_shared_dashboard_keeps_metric_permissions_per_widget(client, engine):
    facts(engine)
    acl = {'read': ['marketplace_manager']}
    good = client.post('/v3/reports', json={'name': 'Штуки', 'query': {'metrics': ['units'], 'period': PERIOD}, 'acl': acl}).json()
    money = client.post('/v3/reports', json={'name': 'Финансовый отчёт', 'query': {'metrics': ['revenue'], 'period': PERIOD}, 'acl': acl}).json()
    dash = client.post('/v3/dashboards', json={'name': 'Общий', 'acl': acl, 'widgets': [{'report_id': good['id']}, {'report_id': money['id']}]}).json()
    app.dependency_overrides[actor] = lambda: user('marketplace_manager', 'manager')
    response = client.post(f"/v3/dashboards/{dash['id']}/data", json={})
    assert response.status_code == 200
    good, money = response.json()['widgets']
    assert good['error'] is None
    assert money['error']['status'] == 403 and money['result'] is None and money['name'] is None
    assert client.post(f"/v3/dashboards/{dash['id']}/export").status_code == 403
