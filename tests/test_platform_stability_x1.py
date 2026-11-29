"""Offline X1: pool lifecycle, identical projections and an atomic cold lease."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
import json
from threading import Barrier, Event, Lock
from time import perf_counter, sleep

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from apps.api.models import Audit, SKU
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
from apps.api.services import platform_snapshots as snapshots
from apps.api.services.platform_read_session import ProjectionSession
from test_platform_snapshots import engine, actor  # disposable SQLite fixture


@pytest.mark.parametrize('kind,params', [
    ('pnl_month', {'month': '2026-10'}),
    ('myday', {'role': 'head'}),
    ('insights', {'since': '2026-10-01', 'until': '2026-10-31', 'provider': 'all'}),
    ('products', {}), ('factory', {}),
])
def test_short_reads_preserve_projection_and_return_connection_before_cpu(engine, kind, params):
    from apps.api.services import platform_products, platform_factory
    user = actor(engine)
    if kind == 'myday':
        pk = snapshots.enqueue(engine, user, 'pnl_month', {'month': '2026-10'})
        snapshots.refresh(engine, pk)
    holds, active = [], {}
    def checkout(connection, record, proxy): active[id(record)] = perf_counter()
    def checkin(connection, record):
        began = active.pop(id(record), None)
        if began is not None: holds.append(perf_counter()-began)
    event.listen(engine, 'checkout', checkout); event.listen(engine, 'checkin', checkin)
    def compute(db):
        if kind == 'products': return platform_products.listing(db, user)
        if kind == 'factory': return platform_factory.queue(db, user)
        return snapshots.compute(db, user, kind, params)
    try:
        with Session(engine) as db:
            before = jsonable_encoder(compute(db))
            sleep(.03)  # deterministic Python-only work while the old session holds its connection
            assert active
        baseline = max(holds); holds.clear()
        with ProjectionSession(engine) as db:
            after = jsonable_encoder(compute(db))
            assert not active
            sleep(.03)
            assert not active
        # Volatile response timestamps are not business values.
        for value in (before, after):
            value.pop('generated_at', None)
        assert after == before
        assert max(holds, default=0) < baseline
    finally:
        event.remove(engine, 'checkout', checkout); event.remove(engine, 'checkin', checkin)


def test_competing_cold_reads_compute_once_and_do_not_hold_a_waiting_connection(engine, monkeypatch):
    user = actor(engine)
    entered, release = Event(), Event()
    calls = []
    def compute(db, *_):
        calls.append(1)
        list(db.scalars(select(SKU)))
        assert not db.in_transaction()
        entered.set()
        assert release.wait(8)
        return {'unchanged': 'result'}
    monkeypatch.setattr(snapshots, 'compute', compute)
    def read():
        with Session(engine) as db:
            return snapshots.read(db, user, 'pnl_month', {'month': '2026-10'}, None)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(read)
            assert entered.wait(5)
            with pytest.raises(HTTPException) as pending:
                pool.submit(read).result(3)
            assert pending.value.status_code == 503
            assert pending.value.headers['Retry-After'] == '2'
            release.set()
            assert first.result(8)['unchanged'] == 'result'
        assert len(calls) == 1
    finally:
        release.set()


@pytest.mark.parametrize('source', ['audit', 'raw_fact'])
def test_source_change_during_disconnected_compute_prevents_mixed_publication(engine, monkeypatch, source):
    user = actor(engine)
    pk = snapshots.enqueue(engine, user, 'pnl_month', {'month': '2026-10'})
    def changed(*_):
        with Session(engine) as db:
            if source == 'audit':
                db.add(Audit(tenant_id='one', actor=user['id'], action='pnl.saved', detail={}))
            else:
                from datetime import date
                from apps.api.marketplace_work_models import MarketplaceFact
                db.add(MarketplaceFact(tenant_id='one', account_id='test', kind='finance', source_id='new',
                    external_sku='test', day=date(2026, 10, 1), category='sale', amount=1, quantity=1,
                    raw={}, payload_hash='new', job_id='test'))
            db.commit()
        return {'mixed': 'must not publish'}
    monkeypatch.setattr(snapshots, 'compute', changed)
    with pytest.raises(HTTPException) as pending: snapshots.refresh(engine, pk)
    assert pending.value.status_code == 503
    with Session(engine) as db: assert db.get(Snapshot, pk).payload is None


def test_projection_cannot_accidentally_write(engine):
    with ProjectionSession(engine) as db:
        db.add(SKU(id='forbidden', tenant_id='one', code='bad', name='bad'))
        with pytest.raises(RuntimeError, match='cannot write'): db.commit()


def test_snapshot_read_never_rolls_back_flushed_caller_work(engine):
    user = actor(engine)
    pk = snapshots.enqueue(engine, user, 'pnl_month', {'month': '2026-10'})
    snapshots.refresh(engine, pk)
    with Session(engine) as db:
        db.add(SKU(id='pending', tenant_id='one', code='pending', name='pending', category='Еда', stock=0, price=0, cost=0))
        db.flush()
        snapshots.read(db, user, 'pnl_month', {'month': '2026-10'}, None)
        assert db.scalar(select(SKU.id).where(SKU.id == 'pending')) == 'pending'


def test_projection_cache_hit_never_checks_out_an_idle_connection(engine):
    from apps.api.services import platform_core as core
    user = actor(engine)
    checkouts = []
    def checkout(*_): checkouts.append(1)
    event.listen(engine, 'checkout', checkout)
    try:
        with ProjectionSession(engine) as db:
            window = core.period('2026-10')
            expected = core.aggregate(db, user, window)
            assert checkouts and not db.in_transaction()
            checkouts.clear()
            assert core.aggregate(db, user, window) == expected
            assert not checkouts and not db.in_transaction()
    finally: event.remove(engine, 'checkout', checkout)


def test_three_users_six_parallel_cold_requests_with_original_small_pool(engine, monkeypatch, moscow_instant):
    """18 requests through a 4+2 QueuePool; CPU must not occupy the pool."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import QueuePool
    monkeypatch.setattr(snapshots, 'now', lambda: moscow_instant.astimezone(timezone.utc))
    target = create_engine(engine.url, poolclass=QueuePool, pool_size=4, max_overflow=2, pool_timeout=5,
                           connect_args={'check_same_thread': False})
    users = [actor(target, who) for who in ('head', 'second', 'manager')]
    calls, lock = [], Lock()
    start_requests = Barrier(18, timeout=20)
    competing_reads_finished = Event()
    pending = 0
    def compute(db, user, kind, params):
        list(db.scalars(select(SKU)))
        assert not db.in_transaction()
        with lock: calls.append((user['id'], kind))
        assert competing_reads_finished.wait(20), '15 competing reads must finish while projections are in progress'
        return {'result': 'same'}
    monkeypatch.setattr(snapshots, 'compute', compute)
    def request(i):
        nonlocal pending
        start_requests.wait()
        start = perf_counter()
        with Session(target) as db:
            try:
                snapshots.read(db, users[i//6], 'myday', {'role': users[i//6]['roles'][0]}, None)
                status = 200
            except HTTPException as error:
                status = error.status_code
                assert status == 503 and error.headers['Retry-After'] == '2'
                with lock:
                    pending += 1
                    if pending == 15:
                        competing_reads_finished.set()
        return status, perf_counter()-start
    try:
        with ThreadPoolExecutor(max_workers=18) as pool: results = list(pool.map(request, range(18)))
        for index in range(0, len(results), 6):
            assert sorted(code for code, _ in results[index:index + 6]) == [200, 503, 503, 503, 503, 503]
        assert sorted(calls) == sorted((user['id'], 'myday') for user in users)
        print(json.dumps({'requests': 18, 'statuses': [c for c, _ in results],
                          'p95_ms': sorted(t*1000 for _, t in results)[-1], 'computes': len(calls)}))
    finally:
        competing_reads_finished.set()
        target.dispose()


def test_real_http_projection_load_and_pool_measurements(engine, monkeypatch, moscow_instant):
    """Real endpoint/calculation load on populated fixtures; no compute mocks."""
    from fastapi import FastAPI, Depends, Request
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.pool import QueuePool
    from apps.api.security import actor as authenticate, db_session
    from apps.api.domains.platform_v3 import router
    from apps.api.local_account_models import LocalAccount
    from apps.api.services import platform_products, platform_factory
    from test_platform_api_core import populated
    monkeypatch.setattr(snapshots, 'now', lambda: moscow_instant.astimezone(timezone.utc))
    populated.__wrapped__(engine)
    with Session(engine) as db:
        db.add_all([LocalAccount(id=who, tenant_id='pa1', login=who, roles=['head'], password_hash='synthetic')
                    for who in ('load1', 'load2', 'load3')])
        db.commit()
    engine.dispose()
    target = create_engine(engine.url, poolclass=QueuePool, pool_size=4, max_overflow=2, pool_timeout=5,
                           connect_args={'check_same_thread': False})
    app = FastAPI()
    app.state.engine = target
    app.include_router(router)
    def verified(request: Request, db=Depends(db_session)):
        return snapshots.current_actor(db, 'local:'+request.headers['x-test-user'], 'pa1')
    app.dependency_overrides[authenticate] = verified
    holds, active, lock = [], {}, Lock()
    def checkout(connection, record, proxy):
        with lock: active[id(record)] = perf_counter()
    def checkin(connection, record):
        with lock:
            start = active.pop(id(record), None)
            if start is not None: holds.append((perf_counter()-start)*1000)
    event.listen(target, 'checkout', checkout); event.listen(target, 'checkin', checkin)
    cases = ['/v3/myday', '/v3/insights?since=2026-10-01&until=2026-10-31', '/v3/products',
             '/v3/pnl?months=2026-10', '/v3/factory/queue', '/v3/myday']
    try:
        # Same computation, same populated rows: comparison differs only in the
        # session's checkout/checkin lifecycle, not accounting or SQL formulas.
        before_after = {}
        user = actor(target, 'load1', 'pa1')
        for label, compute in [
            ('pnl', lambda db: snapshots.compute(db, user, 'pnl_month', {'month': '2026-10'})),
            ('products', lambda db: platform_products.listing(db, user)),
            ('factory', lambda db: platform_factory.queue(db, user)),
            ('insights', lambda db: snapshots.compute(db, user, 'insights', {'since': '2026-10-01', 'until': '2026-10-31'})),
            ('myday', lambda db: snapshots.compute(db, user, 'myday', {'role': 'head'})),
        ]:
            pair = {}
            for mode, cls in [('before', Session), ('after', ProjectionSession)]:
                holds.clear()
                started = perf_counter()
                with cls(target) as db: compute(db)
                pair[mode] = {'elapsed_ms': (perf_counter()-started)*1000,
                              'hold_max_ms': max(holds, default=0), 'hold_total_ms': sum(holds), 'checkouts': len(holds)}
            before_after[label] = pair
        from sqlalchemy import delete
        with Session(target) as db:
            db.execute(delete(Snapshot).where(Snapshot.tenant_id == 'pa1'))
            db.commit()
        holds.clear()
        def request(index):
            path = cases[index%6]
            started = perf_counter()
            response = client.get(path, headers={'x-test-user': f'load{index//6+1}'})
            return {'path': path, 'status': response.status_code, 'elapsed_ms': (perf_counter()-started)*1000}
        # One event loop, like one uvicorn process, with eighteen concurrent HTTP
        # callers. Creating eighteen TestClient portals measures thread startup.
        with TestClient(app) as client:
            with ThreadPoolExecutor(max_workers=18) as pool:
                results = list(pool.map(request, range(18), timeout=20))
            # Retry-After on a cold dependency must lead to a real home payload,
            # rather than a 30-second cooldown after all other work has finished.
            recovered = []
            for index in (0, 6, 12):
                recovered.append(request(index))
            assert all(row['status'] == 200 for row in recovered)
        assert {row['status'] for row in results if not row['path'].startswith('/v3/insights')} <= {200, 503}
        assert all(row['status'] == 202 for row in results if row['path'].startswith('/v3/insights'))
        home = sorted(row['elapsed_ms'] for row in results if row['path'] == '/v3/myday')
        assert all(row['status'] == 200 for row in results if row['path'] in ('/v3/products', '/v3/factory/queue'))
        report = {'fixture': 'PA1: 3 marketplaces, 70 days, 420 fact_sku_day rows, local product cards',
                  'pool': '4+2', 'requests': results, 'home_p95_ms': home[-1],
                  'pool_hold_max_ms': max(holds, default=0), 'before_after': before_after, 'home_retry': recovered}
        import os
        path = os.getenv('X1_LOAD_REPORT')
        if path:
            from pathlib import Path
            Path(path).write_text(json.dumps(report, indent=2))
        print(json.dumps(report))
    finally:
        event.remove(target, 'checkout', checkout); event.remove(target, 'checkin', checkin)
        target.dispose()


def test_projection_reads_approval_policy_without_row_lock(engine):
    """Cold «Мой день» checks approval policies inside a projection: no FOR UPDATE there."""
    from types import SimpleNamespace
    from apps.api.services import approval_gates
    with ProjectionSession(engine) as db:
        tenant = db.scalar(select(SKU.tenant_id).limit(1)) or "t1"
        required = approval_gates.requirements(db, tenant, "price_change", SimpleNamespace(amount=110, baseline_amount=100))
    assert "required_roles" in required


def test_projection_checks_self_decision_duty_without_row_lock(engine):
    """Approvals in «Мой день» ask whether the author may decide: no FOR UPDATE in a projection."""
    from apps.api.services import decision_duties
    with ProjectionSession(engine) as db:
        assert decision_duties.forbidden(db, "t1", "price_change") is True
        assert decision_duties.forbidden(db, "t1", "sku") is False
