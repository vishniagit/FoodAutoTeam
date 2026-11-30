"""PA3: durable snapshots, fresh ACL/payroll, refresh lifecycle and SSE privacy."""
import asyncio
from datetime import date, timedelta
from hashlib import sha256
import json
import os
import socket

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api import main  # register domain metadata without starting workers
from apps.api.local_account_models import LocalAccount
from apps.api.models import Audit, Base, now
from apps.api.opex_models import CashPayrollGrant, OpexEntry
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
from apps.api.services import cash_ledger, money_v2, pnl, platform_snapshots as service


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('PA3 unit tests must not use the network')
    if not os.getenv('PA3_TEST_DATABASE_URL'):
        monkeypatch.setattr(socket, 'create_connection', forbidden)
        monkeypatch.setattr(socket.socket, 'connect', forbidden)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'snapshots.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for subject, tenant, roles in [('head', 'one', ['head']), ('manager', 'one', ['marketplace_manager']),
                                       ('designer', 'one', ['designer']), ('second', 'one', ['head']), ('other', 'two', ['head'])]:
            db.add(LocalAccount(id=subject, tenant_id=tenant, login=subject, roles=roles, password_hash='synthetic'))
        cash_ledger.seed(db, 'one')
        db.add(OpexEntry(tenant_id='one', day=date(2026, 10, 15), period=date(2026, 10, 1), amount=789,
            account='manual', direction='out', kind='salary', category='Зарплата', category_code='salary',
            counterparty='PRIVATE EMPLOYEE', created_by='local:head'))
        db.commit()
    yield engine
    engine.dispose()


def actor(engine, subject='head', tenant='one'):
    with Session(engine) as db:
        return service.current_actor(db, 'local:'+subject, tenant)


def warm(engine, user, kind='pnl_month', params=None):
    pk = service.enqueue(engine, user, kind, params or {'month': '2026-10'})
    if not service.refresh(engine, pk):
        with Session(engine) as db:
            assert db.get(Snapshot, pk).payload is not None
    return pk


def read(engine, user, kind='pnl_month', params=None):
    with Session(engine) as db:
        return service.read(db, user, kind, params or {'month': '2026-10'},
                            lambda: service.compute(db, user, kind, params or {'month': '2026-10'}))


def test_snapshot_survives_process_cache_loss_and_does_not_recalculate(engine, monkeypatch):
    user = actor(engine)
    pk = warm(engine, user)
    engine.dispose()
    monkeypatch.setattr(pnl, 'report', lambda *_a, **_kw: pytest.fail('Persisted read must not recalculate'))
    first = read(engine, user)
    assert first['computed_at'] and not first['refreshing']
    first['rows'].clear()
    assert read(engine, user)['rows']
    with Session(engine) as db:
        row = db.get(Snapshot, pk)
        assert row.requested_at is None
        assert db.scalar(select(Audit).where(Audit.action.like('platform.snapshot%'))) is None


def test_cold_read_persists_and_only_a_live_lease_means_refreshing(engine, monkeypatch):
    user = actor(engine)
    first = read(engine, user)
    assert not first['refreshing']
    monkeypatch.setattr(pnl, 'report', lambda *_a, **_kw: pytest.fail('Cold result must be persisted'))
    assert not read(engine, user)['refreshing']
    with Session(engine) as db:
        row = db.scalar(select(Snapshot))
        row.lease_token = 'test-worker'
        row.lease_until = now()+timedelta(minutes=1)
        row.computed_at = now()-timedelta(minutes=2)
        db.commit()
    assert read(engine, user)['refreshing']
    with Session(engine) as db:
        db.scalar(select(Snapshot)).lease_until = now()-timedelta(seconds=1)
        db.commit()
    assert not read(engine, user)['refreshing']


def test_preferences_and_login_do_not_invalidate_business_snapshots(engine):
    user = actor(engine)
    with Session(engine) as db:
        before = service.watermark(db, 'one')
        for action in ('platform.prefs.updated', 'auth.local.login', 'auth.logout'):
            db.add(Audit(tenant_id='one', actor=user['id'], action=action, detail={}))
        db.commit()
        assert service.watermark(db, 'one') == before


def test_all_three_month_combinations_reuse_monthly_payload_byte_for_byte(engine, monkeypatch):
    from itertools import combinations
    from fastapi.encoders import jsonable_encoder
    from apps.api.services.platform_finance import screen
    user = actor(engine)
    months = ['2026-09', '2026-10', '2026-11']
    expected = {}
    for count in (1, 2, 3):
        for subset in combinations(months, count):
            key = ','.join(subset)
            with Session(engine) as db:
                expected[key] = screen(db, user, key)
    for month in months:
        pk = warm(engine, user, params={'month': month})
        with Session(engine) as db:
            # PostgreSQL JSONB changes key order, unlike SQLite JSON. Exercise
            # that difference even in the offline SQLite regression suite.
            row = db.get(Snapshot, pk)
            row.payload = json.loads(json.dumps(row.payload, sort_keys=True))
            db.commit()
    monkeypatch.setattr(pnl, 'report', lambda *_a, **_kw: pytest.fail('Warm combinations must not calculate'))
    for key, original in expected.items():
        with Session(engine) as db:
            result = screen(db, user, key, snapshots=True)
        assert not result['refreshing']
        result['computed_at'] = None  # Snapshot metadata is the only addition.
        for month in result['months']:
            month.pop('computed_at'); month.pop('refreshing')
        encode = lambda value: json.dumps(jsonable_encoder(value), ensure_ascii=False, separators=(',', ':')).encode()
        assert encode(result) == encode(original)


def test_combined_period_accepts_one_warm_and_one_first_time_month(engine):
    from apps.api.services.platform_finance import screen
    user = actor(engine)
    warm(engine, user)
    with Session(engine) as db:
        result = screen(db, user, '2026-09,2026-10', snapshots=True)
    assert len(result['months']) == 2 and result['computed_at'].tzinfo is not None
    assert not result['refreshing']
    assert [row['refreshing'] for row in result['months']] == [False, False]


def test_manager_role_and_other_identity_cannot_reuse_finance_snapshot(engine):
    user = actor(engine)
    warm(engine, user)
    warm(engine, user, 'myday', {'role': 'head'})
    manager = actor(engine, 'manager')
    with pytest.raises(HTTPException) as denied:
        read(engine, manager)
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException):
        read(engine, manager, 'myday', {'role': 'head'})
    page = read(engine, manager, 'myday', {'role': 'marketplace_manager'})
    assert page['pnl']['totals'] == [] and page['pnl']['reason']
    assert page['sales']['current']['margin']['value'] is None
    with Session(engine) as db:
        keys = [service.identity(db, u, 'pnl_month', {'month': '2026-10'})[0]
                for u in [user, actor(engine, 'second'), actor(engine, 'other', 'two')]]
    assert keys[0] == keys[1] and keys[0] != keys[2]


def test_payroll_grant_is_checked_for_every_read_and_after_revocation(engine):
    user = actor(engine)
    warm(engine, user)
    public = read(engine, user)
    company = lambda data: next(r for r in data['rows'] if r['code'] == 'company_opex')
    assert not public['payroll_access'] and not company(public)['auto'].get('details')
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='one', subject_hash=sha256(user['id'].encode()).hexdigest(), source_ref='test'))
        db.commit()
    private_pk = warm(engine, user)
    private = read(engine, user)
    assert private['payroll_access'] and company(private)['auto']['details']
    assert not read(engine, actor(engine, 'second'))['payroll_access']
    with Session(engine) as db:
        db.delete(db.scalar(select(CashPayrollGrant)))
        db.commit()
    denied = read(engine, user)
    assert not denied['payroll_access'] and not company(denied)['auto'].get('details')
    with Session(engine) as db:
        assert service.identity(db, user, 'pnl_month', {'month': '2026-10'})[0] != private_pk


def test_current_effective_permissions_are_checked_even_with_an_existing_snapshot(engine):
    from apps.api.services.access_policy import calculate
    from apps.api.services.access_scope_guard import bind_effective_actor
    user = actor(engine)
    warm(engine, user)
    plain = {key: value for key, value in user.items() if key not in {'_access_context', 'permissions'}}
    context = calculate(plain, {'denies': ['finance.read'], 'brands': {'mode': 'all'},
                                'categories': {'mode': 'all'}}, policy_version=1)
    restricted = bind_effective_actor(plain, context)
    with pytest.raises(HTTPException) as denied:
        read(engine, restricted)
    assert denied.value.status_code == 403


@pytest.mark.parametrize('change', ['audit', 'sync', 'facts'])
def test_stale_response_is_immediate_and_requests_one_refresh(engine, monkeypatch, change):
    user = actor(engine)
    pk = warm(engine, user)
    with Session(engine) as db:
        before = service.watermark(db, 'one')
        row = db.get(Snapshot, pk)
        row.computed_at = now()-timedelta(minutes=2)
        if change == 'ttl':
            row.computed_at = now()-timedelta(minutes=31)
        elif change == 'audit':
            db.add(Audit(tenant_id='one', actor=user['id'], action='pnl.saved', detail={}))
        elif change == 'sync':
            from apps.api.marketplace_work_models import MarketplaceJob
            db.add(MarketplaceJob(tenant_id='one', stream_id='s', account_id='a', kind='finance', status='done',
                                  since=date(2026, 10, 1), until=date(2026, 10, 31), next_attempt_at=now()))
        else:
            from apps.api.report_models import FactSKUDay
            db.add(FactSKUDay(tenant_id='one', day=date(2026, 10, 1), account_id='a', provider='wb', offer='', grain='provider'))
        db.commit()
        if change != 'ttl':
            assert service.watermark(db, 'one') != before
    monkeypatch.setattr(pnl, 'report', lambda *_a, **_kw: pytest.fail('Stale reads must be immediate'))
    assert not read(engine, user)['refreshing']  # queued, no active lease
    assert not read(engine, user)['refreshing']
    with Session(engine) as db:
        assert db.get(Snapshot, pk).requested_at is not None
        assert len(list(db.scalars(select(Snapshot)))) == 1
        requests = list(db.scalars(select(Audit).where(Audit.action == 'platform.snapshot_requested')))
        assert requests == []  # bookkeeping does not grow the business audit


def test_failed_refresh_preserves_payload_and_lease_prevents_duplicate_work(engine, monkeypatch):
    user = actor(engine)
    pk = warm(engine, user)
    with Session(engine) as db:
        row = db.get(Snapshot, pk)
        original = row.payload
        row.lease_until = now()+timedelta(minutes=1)
        row.computed_at = now()-timedelta(minutes=2)
        db.commit()
    assert not service.refresh(engine, pk)
    with Session(engine) as db:
        db.get(Snapshot, pk).lease_until = None
        db.commit()
    monkeypatch.setattr(service, 'compute', lambda *_: (_ for _ in ()).throw(ValueError('private token')))
    with pytest.raises(ValueError):
        service.refresh(engine, pk)
    with Session(engine) as db:
        row = db.get(Snapshot, pk)
        assert row.payload == original and row.lease_token is None
        assert 'private token' not in str(db.scalar(select(Audit).where(Audit.action == 'platform.snapshot_retry')).detail)


def test_role_revocation_during_compute_prevents_publication(engine, monkeypatch):
    user = actor(engine)
    pk = service.enqueue(engine, user, 'pnl_month', {'month': '2026-10'})
    def revoked(*args):
        with Session(engine) as db:
            db.get(LocalAccount, 'head').roles = ['marketplace_manager']
            db.commit()
        return {'secret': 'must not publish'}
    monkeypatch.setattr(service, 'compute', revoked)
    with pytest.raises(HTTPException):
        service.refresh(engine, pk)
    with Session(engine) as db:
        assert db.get(Snapshot, pk) is None


def test_worker_warms_roles_current_and_previous_month_and_refreshes_without_traffic(engine, monkeypatch):
    calls = []
    def compute(db, user, kind, params):
        calls.append((user['id'], kind, params))
        return {'test': 'local-only'}
    monkeypatch.setattr(service, 'compute', compute)
    result = service.tick(engine)
    assert result['refreshed'] and result['failed'] == 0
    user = actor(engine)
    today = now().astimezone(service.ZoneInfo('Europe/Moscow')).date()
    for kind in ['pnl_month', 'product_economics']:
        assert ('local:head', kind, {'month': str(today)[:7]}) in calls
        assert ('local:head', kind, {'month': str(today.replace(day=1)-timedelta(days=1))[:7]}) in calls
    assert ('local:manager', 'myday', {'role': 'marketplace_manager'}) in calls
    assert ('local:designer', 'myday', {'role': 'designer'}) in calls
    assert service.tick(engine)['refreshed'] == 0
    calls.clear()
    assert service.tick(engine, at=now()+timedelta(minutes=30, seconds=1))['refreshed'] > 0
    assert calls


def test_worker_warms_default_insights_so_the_first_reader_of_a_new_day_gets_data(engine, monkeypatch):
    """XF2: «Аналитика» keys carry the rolling 30-day window; the worker warms the default view."""
    from apps.api.services import insight_analyses, insights_v3
    calls = []
    def compute(db, user, kind, params):
        calls.append((user['id'], kind, params))
        return {'kind': kind}
    monkeypatch.setattr(service, 'compute', compute)
    assert service.tick(engine)['failed'] == 0
    assert {kind for subject, kind, _ in calls if subject == 'local:head'} >= {'insights', 'insight_analyses', 'anomalies'}
    assert ('local:head', 'anomalies', {'days': 28}) in calls
    user = actor(engine)
    with Session(engine) as db:
        assert insights_v3.read(db, user)['kind'] == 'insights'
    with Session(engine) as db:
        assert insight_analyses.read(db, user)['kind'] == 'insight_analyses'
    assert service.tick(engine)['refreshed'] == 0


def test_sse_only_streams_current_subject_scope_and_has_sub_five_second_poll(engine, monkeypatch):
    from apps.api.domains.platform_v3 import events
    from starlette.requests import Request
    warm(engine, actor(engine))
    warm(engine, actor(engine, 'second'))
    warm(engine, actor(engine, 'other', 'two'))
    class App:
        class state:
            pass
    App.state.engine = engine
    monkeypatch.setattr(events, 'actor', lambda request, db: actor(engine))
    request = Request({'type': 'http', 'method': 'GET', 'path': '/v3/events', 'app': App(), 'headers': []})
    rows = [r for r in events.snapshot(request, now()-timedelta(minutes=1)) if r[0] == 'snapshot_updated']
    assert len(rows) == 1 and rows[0][3]['kind'] == 'pnl_month'
    assert 'payload' not in rows[0][3] and 'rows' not in rows[0][3]
    assert events.POLL_SECONDS <= 5
    # The generator emits the invalidation on its first poll, not at heartbeat.
    async def scenario():
        monkeypatch.setattr(events, 'snapshot', lambda *args: rows)
        monkeypatch.setattr(Request, 'is_disconnected', lambda *args: asyncio.sleep(0, result=False))
        generator = events.events(request)
        assert 'event: ready' in await anext(generator)
        assert 'event: snapshot_updated' in await anext(generator)
        await generator.aclose()
    asyncio.run(scenario())


@pytest.mark.parametrize('month', ['2026-08', '2026-09', '2026-10', '2026-11'])
def test_pnl_byte_equivalence_to_original_double_read(engine, monkeypatch, month):
    """Disable the new evidence path to run the original independent raw scan."""
    user = actor(engine)
    if os.getenv('PA3_TEST_DATABASE_URL'):
        from sqlalchemy.engine import make_url
        url = make_url(os.environ['PA3_TEST_DATABASE_URL'])
        assert url.host == '127.0.0.1' and url.port != 5432 and url.database == 'slimteam_stand'
        target = create_engine(url, connect_args={'options': '-c default_transaction_read_only=on'})
        with Session(target) as db:
            account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
            user = service.current_actor(db, 'local:'+account.id, account.tenant_id)
    else:
        target = engine
    try:
        with Session(target) as db:
            actual = json.dumps(pnl.report(db, user, month), ensure_ascii=False, default=str, separators=(',', ':'))
        original = money_v2.finance
        def without_reuse(*args, **kwargs):
            kwargs.pop('revenue_evidence', None)
            return original(*args, **kwargs)
        monkeypatch.setattr(money_v2, 'finance', without_reuse)
        with Session(target) as db:
            expected = json.dumps(pnl.report(db, user, month), ensure_ascii=False, default=str, separators=(',', ':'))
        assert actual.encode() == expected.encode()
    finally:
        if target is not engine:
            target.dispose()


def test_sales_serves_yesterdays_matching_snapshot_while_today_is_prepared(engine, monkeypatch):
    from datetime import datetime, timezone

    yesterday = datetime(2026, 11, 28, 20, tzinfo=timezone.utc)
    monkeypatch.setattr(service, 'now', lambda: yesterday)
    user = actor(engine)
    monkeypatch.setattr(service, 'compute', lambda *_: {'items': ['previous publication']})
    warm(engine, user, 'sales_focus', {})

    monkeypatch.setattr(service, 'now', lambda: yesterday + timedelta(hours=2))
    result = read(engine, user, 'sales_focus', {})
    assert result == {'items': ['previous publication'], 'computed_at': yesterday, 'refreshing': True}

    with pytest.raises(HTTPException) as pending:
        read(engine, actor(engine, 'other', 'two'), 'sales_focus', {})
    assert pending.value.status_code == 202 and pending.value.headers['Retry-After'] == '2'

    assert service.tick(engine)['failed'] == 0
    published = read(engine, user, 'sales_focus', {})
    assert published['computed_at'] > yesterday and not published['refreshing']


def test_worker_warms_the_settled_signal_week_and_prices_without_page_traffic(engine, monkeypatch):
    from apps.api.marketplace_work_models import MarketplaceAccount
    from apps.api.report_models import FactSKUDay
    from apps.api.services import sales_settlement

    today = now().astimezone(service.ZoneInfo('Europe/Moscow')).date()
    last_fact, settled = today - timedelta(days=1), today - timedelta(days=5)
    with Session(engine) as db:
        db.add(MarketplaceAccount(id='account', tenant_id='one', provider='wb', account_key='test',
                                  label='Fixture', secret_ref='fixture'))
        db.add(FactSKUDay(tenant_id='one', day=last_fact, account_id='account', provider='wb', offer='', grain='provider'))
        db.commit()
    monkeypatch.setattr(sales_settlement, 'cutoff', lambda *_: settled)
    monkeypatch.setattr(service, 'compute', lambda db, user, kind, params: {'params': params})

    assert service.tick(engine)['failed'] == 0
    user = actor(engine)
    for kind in ('sales_prices', 'sales_signals'):
        for end, days in [(last_fact, 7), (last_fact, 30), (settled, 7)]:
            params = {'since': str(end-timedelta(days=days-1)), 'until': str(end), 'provider': 'all'}
            assert read(engine, user, kind, params)['params'] == params
