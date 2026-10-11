from copy import deepcopy
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api import security
from apps.api.dashboard_history_models import DashboardSnapshot
from apps.api.domains import dashboard_history
from apps.api.models import Audit, Task
from apps.api.services import dashboard_history as service, role_dashboard
from test_role_dashboard import AT, add_finance, dashboard


@pytest.fixture
def history(dashboard):
    client, engine, user = dashboard
    client.app.include_router(dashboard_history.router)
    return client, engine, user


def save(client, key='snapshot-0001', **body):
    return client.post('/dashboard-history', json={'idempotency_key': key, **body})


def advance(monkeypatch, delta):
    monkeypatch.setattr(role_dashboard, 'now', lambda: AT+delta)


def test_server_computes_personal_aggregates_and_metadata_only_audit(history):
    client, engine, _ = history
    assert save(client, cards=[{'value':999999}]).status_code == 422
    response = save(client)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['replayed'] is False
    assert data['snapshot']['cards'][0]['value'] == 1
    assert 'actions' not in data['snapshot']
    assert response.headers['cache-control'] == 'no-store'
    with Session(engine) as db:
        row = db.scalar(select(DashboardSnapshot))
        assert row.roles == ['buyer'] and row.permissions == sorted(security.PERMISSIONS['buyer'])
        audit = db.scalar(select(Audit).where(Audit.action == 'dashboard.snapshot_saved'))
        assert set(audit.detail) == {'snapshot_id','cards','source_hash'}
        assert audit.detail['snapshot_id'] == row.id


def test_true_replay_does_not_recompute_changed_sources_and_conflicting_request_fails(history, monkeypatch):
    client, engine, _ = history
    first = save(client).json()['snapshot']
    with Session(engine) as db:
        db.get(Task,'buyer').status = 'done'; db.commit()
    monkeypatch.setattr(service,'report',lambda *_:pytest.fail('replay recomputed sources'))
    replay = save(client).json()
    assert replay['replayed'] and replay['snapshot'] == first
    assert save(client,expected_source_hash='a'*64).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DashboardSnapshot)) == 1
        assert db.scalar(select(func.count()).select_from(Audit)) == 1


def test_current_source_hash_cas_is_stable_without_clock_in_hash(history, monkeypatch):
    client, engine, _ = history
    original = client.get('/dashboard-history/compare').json()['current']
    advance(monkeypatch,timedelta(seconds=1))
    later = client.get('/dashboard-history/compare').json()['current']
    assert original['as_of'] != later['as_of'] and original['source_hash'] == later['source_hash']
    assert save(client,expected_source_hash=original['source_hash']).status_code == 200
    with Session(engine) as db:
        db.get(Task,'buyer').status = 'done'; db.commit()
    assert save(client,'snapshot-0002',expected_source_hash=original['source_hash']).status_code == 409


@pytest.mark.parametrize('role',security.ROLES)
def test_actor_role_tenant_scope_isolation_for_every_role(history, role):
    client, _, user = history
    user['roles'] = [role]
    first = save(client).json()['snapshot']
    assert client.get('/dashboard-history/latest').json()['snapshot']['id'] == first['id']
    user['id'] = 'other'
    assert client.get('/dashboard-history').json()['items'] == []
    user['id'] = 'test'; user['tenant_id'] = 'other'
    assert client.get('/dashboard-history/latest').json()['snapshot'] is None
    user['tenant_id'] = 'one'; user['roles'] = ['viewer'] if role != 'viewer' else ['buyer']
    assert client.get('/dashboard-history').json()['items'] == []
    assert save(client).status_code == 409


def test_financial_permission_revocation_hides_old_values_and_scope_reversal_restores_own_history(history, monkeypatch):
    client, engine, user = history
    user['roles'] = ['finance']
    add_finance(engine)
    first = save(client).json()['snapshot']
    assert next(c for c in first['cards'] if c['code']=='revenue')['value'] == '100.01'
    allowed = security.PERMISSIONS['finance']
    monkeypatch.setitem(security.PERMISSIONS,'finance',allowed-{'finance.read'})
    assert client.get('/dashboard-history').json()['items'] == []
    data = client.get('/dashboard-history/compare').json()
    assert data['history_missing_reason'] == 'permission_scope_changed'
    assert not {'revenue','profit'} & {c['code'] for c in data['current']['cards']}
    assert '100.01' not in str(data)
    assert save(client).status_code == 409
    monkeypatch.setitem(security.PERMISSIONS,'finance',allowed)
    assert client.get('/dashboard-history/latest').json()['snapshot']['id'] == first['id']


@pytest.mark.parametrize('age,reason,eligible',[
    (timedelta(hours=24)-timedelta(microseconds=1),'history_too_recent',False),
    (timedelta(hours=24),None,True),
    (timedelta(days=30),None,True),
    (timedelta(days=30,microseconds=1),'stale_history',False),
    (timedelta(seconds=-1),'future_history',False),
])
def test_inclusive_utc_history_boundaries(history, monkeypatch, age, reason, eligible):
    client, _, _ = history
    first = save(client).json()['snapshot']
    advance(monkeypatch,age)
    data = client.get('/dashboard-history/compare').json()
    assert data['history_missing_reason'] == reason
    assert (data['previous_id'] == first['id']) is eligible
    if eligible:
        assert data['comparisons'][0]['delta'] == '0'
    else:
        assert all(c['delta'] is None and c['missing_reason']==reason for c in data['comparisons'])


def test_compare_refresh_never_writes_and_selects_latest_eligible_observation(history, monkeypatch):
    client, engine, _ = history
    first = save(client).json()['snapshot']
    advance(monkeypatch,timedelta(days=1))
    save(client,'snapshot-0002')
    advance(monkeypatch,timedelta(days=1,hours=1))
    for _ in range(3):
        data = client.get('/dashboard-history/compare').json()
        assert data['previous_id'] == first['id']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DashboardSnapshot)) == 2
        assert db.scalar(select(func.count()).select_from(Audit)) == 2


def payload(value='100.01', *, unit='RUB', basis='inclusive_business_dates_7d', period_start='2030-01-09',period_end='2030-01-15'):
    return {'period_start':period_start,'period_end':period_end,'cards':[{'code':'revenue','unit':unit,'basis':basis,'source':'finance_lines:build_pnl','value':value,'missing_reason':None}]}


def test_exact_money_difference_percentage_and_zero_baseline():
    old = payload('100.01'); current = payload('100.03',period_start='2030-01-10',period_end='2030-01-16')
    difference = service.compare_cards(current,old)[0]
    assert Decimal(difference['delta']) == Decimal('0.02') and difference['percent'] == '0.02'
    old['cards'][0]['value'] = '0.00'
    difference = service.compare_cards(current,old)[0]
    assert difference['delta'] == '100.03' and difference['percent'] is None and difference['percent_missing_reason']=='zero_baseline'
    old['cards'][0]['value'] = '-100.00'
    current['cards'][0]['value'] = '-50.00'
    assert service.compare_cards(current,old)[0]['percent'] == '50.00'


@pytest.mark.parametrize('mutation,reason',[
    ({'unit':'count'},'metric_definition_changed'),
    ({'basis':'new'},'metric_definition_changed'),
    ({'source':'new'},'metric_definition_changed'),
    ({'code':'different'},'metric_missing_in_history'),
    ({'value':None},'incomplete_values'),
    ({'value':'1.00','missing_reason':'cost_missing'},'incomplete_values'),
    ({'value':'NaN'},'invalid_numeric_value'),
])
def test_incompatible_or_incomplete_values_have_explicit_null_reason(mutation,reason):
    old = payload(); current = payload(period_start='2030-01-10',period_end='2030-01-16')
    old['cards'][0].update(mutation)
    result = service.compare_cards(current,old)[0]
    assert result['delta'] is None and result['missing_reason'] == reason


def test_same_financial_period_and_different_period_length_are_not_trends():
    previous = payload()
    current = deepcopy(previous)
    current['cards'][0]['value'] = '500.00'
    assert service.compare_cards(current,previous)[0]['missing_reason'] == 'same_period'
    current['period_start'] = '2030-01-01'
    assert service.compare_cards(current,previous)[0]['missing_reason'] == 'period_length_changed'


def test_no_history_bounds_and_required_api_permission(history, monkeypatch):
    client, _, _ = history
    assert client.get('/dashboard-history/compare').json()['history_missing_reason'] == 'no_history'
    for limit in ['0','101','bad']:
        assert client.get('/dashboard-history?limit='+limit).status_code == 422
    monkeypatch.setitem(security.PERMISSIONS,'buyer',security.PERMISSIONS['buyer']-{'tasks.read'})
    assert client.get('/dashboard-history').status_code == 403
    assert client.get('/dashboard-history/compare').status_code == 403
    assert save(client).status_code == 403
