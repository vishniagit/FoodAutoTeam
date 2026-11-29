"""F4: invalidation, byte quotas, shared cache and worker coalescing regressions."""
from datetime import date, timedelta
from decimal import Decimal
import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from apps.api.models import Audit, now
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
from apps.api.platform_models import PlatformReadCache
from apps.api.services import platform_snapshots as snapshots, platform_ops_cache as cache, report_cache, platform_watermarks
from apps.api.services.serialized_cache import SerializedCache
from test_platform_snapshots import engine, actor, warm, offline  # noqa: F401


def test_schema_capability_cache_does_not_outlive_its_engine():
    import gc
    import weakref
    from sqlalchemy import create_engine
    from apps.api.platform_models import PlatformDataVersion
    from apps.api.services import platform_watermarks as marks
    gc.collect()
    baseline = len(marks._VERSION_TABLE)
    temporary = create_engine('sqlite://')
    PlatformDataVersion.__table__.create(temporary)
    with Session(temporary) as db:
        assert marks._has_versions(db)
    db.close()
    del db
    reference = weakref.ref(temporary)
    temporary.dispose()
    del temporary
    gc.collect()
    assert reference() is None
    assert len(marks._VERSION_TABLE) <= baseline
    # A later fixture without the optional table must be inspected independently.
    replacement = create_engine('sqlite://')
    try:
        with Session(replacement) as db:
            assert not marks._has_versions(db)
    finally:
        replacement.dispose()


@pytest.mark.parametrize('service', [cache, report_cache])
def test_flushed_business_write_cannot_publish_or_read_a_shared_cache(engine, service):
    from apps.api.services.audit import log
    user = actor(engine)
    calls = []
    def compute():
        calls.append(1)
        return {'version': len(calls)}
    with Session(engine) as db:
        assert service.cached(db, user, 'flush-test', compute) == {'version': 1}
        log(db, user, 'pnl.saved', {})
        db.flush()
        assert not db.new and not db.dirty
        # This read sees uncommitted changes and cannot open a second writer.
        assert service.cached(db, user, 'flush-test', compute) == {'version': 2}
        db.rollback()
    service.clear()
    with Session(engine) as db:
        assert service.cached(db, user, 'flush-test', compute) == {'version': 1}


def test_compute_that_flushes_its_own_evidence_is_never_published(engine):
    user = actor(engine)
    calls = []
    def compute(db):
        calls.append(1)
        db.add(Audit(tenant_id='one', actor=user['id'], action='test.evidence', detail={}))
        db.flush()
        return {'version': len(calls)}
    with Session(engine) as db:
        assert cache.cached(db, user, 'flush-during-compute', lambda: compute(db)) == {'version': 1}
        db.rollback()
    cache.clear()
    with Session(engine) as db:
        assert cache.cached(db, user, 'flush-during-compute', lambda: compute(db)) == {'version': 2}


@pytest.mark.parametrize('action', ['fulfillment.decision', 'inventory.onec_accounted', 'purchase.created', 'procurement.sku_conditions_changed'])
def test_supply_cache_refreshes_after_f1_decisions_without_a_sku_stock_change(engine, action):
    from apps.api.services.audit import log
    user = actor(engine)
    calls = []
    def compute():
        calls.append(1)
        return {'available': len(calls)}
    with Session(engine) as db:
        assert cache.cached(db, user, 'replenishment', compute) == {'available': 1}
        log(db, user, action, {})
        db.commit()
        cache.clear()
        assert cache.cached(db, user, 'replenishment', compute) == {'available': 2}


def test_cache_survives_own_audit_and_process_memory_loss(engine):
    user = actor(engine)
    calls = []
    def compute():
        calls.append(1)
        return {'nested': [len(calls)]}
    with Session(engine) as db:
        first = cache.cached(db, user, 'pnl', compute)
        first['nested'].append(99)
        for action in ('platform.snapshot_updated', 'platform.snapshot_claimed', 'auth.logout', 'platform.prefs.updated'):
            db.add(Audit(tenant_id='one', actor=user['id'], action=action, detail={}))
        db.commit()
        cache.clear()
        assert cache.cached(db, user, 'pnl', compute) == {'nested': [1]}
        assert len(calls) == 1
        db.add(Audit(tenant_id='one', actor=user['id'], action='pnl.saved', detail={}))
        db.commit()
        assert cache.cached(db, user, 'pnl', compute) == {'nested': [2]}
        assert db.scalar(select(PlatformReadCache)) is not None


def test_cache_byte_cap_and_mutation_isolation():
    cache = SerializedCache(max_bytes=200, size=100)
    for i in range(20):
        cache.put(i, 'v1', {'value': 'x'*60})
    assert cache.bytes <= 200 and len(cache.entries) <= 2
    cache.put('oversize', 'v1', {'value': 'x'*300})
    assert cache.get('oversize', 'v1', 30) is None
    row = cache.get(19, 'v1', 30); row['value'] = 'modified'
    assert cache.get(19, 'v1', 30)['value'] == 'x'*60


def test_stamp_once_per_request_uses_versions_without_counts(engine):
    statements = []
    def observe(_c, _cu, sql, *_):
        statements.append(sql)
    event.listen(engine, 'before_cursor_execute', observe)
    try:
        with Session(engine) as db:
            first = report_cache.stamp(db, 'one')
            count = len(statements)
            assert report_cache.stamp(db, 'one') == first
            assert len(statements) == count
            assert not any('count(' in sql.lower() for sql in statements)
            db.add(Audit(tenant_id='one', actor='local:head', action='sales.updated', detail={}))
            db.commit()
            assert report_cache.stamp(db, 'one') != first
    finally:
        event.remove(engine, 'before_cursor_execute', observe)


def test_snapshot_acl_sharing_minimum_interval_and_domain_versions(engine, monkeypatch):
    calls = []
    monkeypatch.setattr(snapshots, 'compute', lambda *args: calls.append(args[2]) or {'value': 1})
    head = actor(engine); second = actor(engine, 'second')
    pk = warm(engine, head)
    with Session(engine) as db:
        assert snapshots.identity(db, second, 'pnl_month', {'month': '2026-10'})[0] == pk
        assert snapshots.identity(db, head, 'myday', {'role': 'head'}) != snapshots.identity(db, second, 'myday', {'role': 'head'})
        before = snapshots.watermark(db, 'one', 'pnl_month')
        db.add(Audit(tenant_id='one', actor=head['id'], action='task.created', detail={}))
        db.commit()
        assert snapshots.watermark(db, 'one', 'pnl_month') == before
        db.add(Audit(tenant_id='one', actor=head['id'], action='pnl.saved', detail={}))
        db.commit()
        assert snapshots.watermark(db, 'one', 'pnl_month') != before
    assert not snapshots.refresh(engine, pk)
    assert calls == ['pnl_month']
    assert snapshots.refresh(engine, pk, at=now()+timedelta(seconds=61))
    with Session(engine) as db:
        assert not list(db.scalars(select(Audit).where(Audit.action.like('platform.snapshot%'))))


def test_shared_worker_skips_dedicated_pollers(monkeypatch):
    from apps.worker import cycle
    for name, value in list(vars(cycle).items()):
        if name.endswith('_tick'):
            monkeypatch.setattr(cycle, name, lambda *_: {})
    monkeypatch.setattr(cycle, 'platform_snapshots_tick', lambda *_: pytest.fail('Dedicated snapshots must not run twice'))
    monkeypatch.setattr(cycle, 'telegram_menu_tick', lambda *_: pytest.fail('Long polling must not block scheduler'))
    monkeypatch.setattr(cycle, 'begin_cycle', lambda *_: {})
    monkeypatch.setattr(cycle, 'finish_cycle', lambda *a, **k: None)
    result = cycle.run_cycle(None)
    assert result['platform_snapshots']['status'] == 'dedicated_service'
    assert result['telegram_menu']['status'] == 'dedicated_service'


def test_materialized_weekly_prices_keep_seller_and_buyer_distinct(engine, monkeypatch):
    from apps.api.models import SKU
    from apps.api.report_models import FactSKUDay
    from apps.api.services import price_effect_v2
    with Session(engine) as db:
        db.add(SKU(id='f4-sku', tenant_id='one', code='F4', name='F4', category='', stock=1, price=1, cost=1, status='active'))
        from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
        db.add(MarketplaceAccount(id='a', tenant_id='one', provider='wb', account_key='one', label='wb', secret_ref='unused'))
        db.add(MarketplaceOffer(tenant_id='one', account_id='a', external_sku='x', sku_id='f4-sku', unit_factor=1, confirmed_by='test'))
        db.add(FactSKUDay(tenant_id='one', day=date(2026,10,1), account_id='a', provider='wb', sku_id='f4-sku',
            offer='x', grain='offer', units=2, revenue=1000, seller_units=2, seller_amount=Decimal('200.02'), buyer_amount=Decimal('180.02')))
        db.commit()
        monkeypatch.setattr(price_effect_v2, 'raw_sales_days', lambda *_a, **_k: pytest.fail('Raw JSON must not be scanned'))
        result = price_effect_v2.sales_days(db, 'one', date(2026,10,1), date(2026,10,7))
        assert result['f4-sku', 'wb'][date(2026,10,1)] == [2, Decimal('200.02'), Decimal('180.02')]


def test_prices_one_overview_and_one_bulk_query(engine, monkeypatch):
    from apps.api.marketplace_work_models import MarketplaceFact
    from apps.api.report_schemas import ReportPeriod
    from apps.api.services import platform_sales_ui, prices_v2, price_effect_v2
    source = [dict(offer_id=str(i), account_id='a', external_sku=str(i), provider='ozon', current_price='100') for i in range(30)]
    calls, queries = [], []
    monkeypatch.setattr(prices_v2, 'overview', lambda *_: calls.append(1) or {'items': source})
    monkeypatch.setattr(price_effect_v2, 'report', lambda *a, **k: {'items': []})
    with Session(engine) as db:
        for i in range(30):
            db.add(MarketplaceFact(tenant_id='one', account_id='a', kind='prices', source_id=str(i), external_sku=str(i),
                day=date(2026,10,1), category='', raw={'offer_id':'article-'+str(i),'product_id':i}, payload_hash='x'*64, job_id='unused'))
        db.commit()
        def observe(_c, _cu, sql, *_):
            if 'marketplace_facts' in sql:
                queries.append(sql)
        event.listen(engine, 'before_cursor_execute', observe)
        try:
            result = platform_sales_ui.prices(db, actor(engine), ReportPeriod(since=date(2026,10,1), until=date(2026,10,31)))
        finally:
            event.remove(engine, 'before_cursor_execute', observe)
    assert len(calls) == 1 and len(queries) == 1
    assert result['items'][12]['action_context']['offer_id'] == 'article-12'


def test_request_aggregate_memoization_keeps_redaction_and_copy_isolation(engine, monkeypatch):
    from apps.api.services import platform_core, reports_v3
    from apps.api.report_schemas import ReportPeriod
    calls = []
    def aggregate(*a):
        calls.append(1)
        return [], {'metrics': {'revenue': platform_core.measure(12)}}
    monkeypatch.setattr(reports_v3, 'system_aggregate', aggregate)
    window = ReportPeriod(since=date(2026,10,1), until=date(2026,10,31))
    with Session(engine) as db:
        head = actor(engine)
        first = platform_core.aggregate(db, head, window)
        first[1]['revenue']['value'] = 'tampered'
        assert platform_core.aggregate(db, head, window)[1]['revenue']['value'] == '12'
        assert len(calls) == 1
        assert platform_core.aggregate(db, actor(engine, 'manager'), window)[1]['revenue']['value'] is None
        assert len(calls) == 2


def test_monotonic_business_versions_are_atomic_and_ignore_bookkeeping(engine):
    from apps.api.platform_models import PlatformDataVersion
    from apps.api.services.audit import log
    head = actor(engine)
    with Session(engine) as db:
        before = platform_watermarks.version(db, 'one', domain='finance', prefixes=platform_watermarks.FINANCE)
        log(db, head, 'pnl.saved', {})
        assert db.get(PlatformDataVersion, ('one','finance')).version == 1
        db.rollback()
        assert platform_watermarks.version(db, 'one', domain='finance', prefixes=platform_watermarks.FINANCE) == before
        for action in ('auth.logout', 'platform.prefs.updated', 'platform.snapshot_requested'):
            log(db, head, action, {})
        db.commit()
        assert db.get(PlatformDataVersion, ('one','finance')) is None
        log(db, head, 'pnl.saved', {}); db.commit()
        log(db, head, 'pnl.saved', {}); db.commit()
        assert db.get(PlatformDataVersion, ('one','finance')).version == 2


def test_cold_sales_read_only_enqueues_worker_work(engine, monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(snapshots, 'compute', lambda *_: pytest.fail('Heavy sales work must run outside HTTP requests'))
    user = actor(engine)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as error:
            snapshots.read(db, user, 'sales_focus', {}, lambda: pytest.fail('No synchronous fallback'))
        assert error.value.status_code == 202 and error.value.headers['Retry-After'] == '2'
    with Session(engine) as db:
        row = db.scalar(select(Snapshot).where(Snapshot.kind == 'sales_focus'))
        assert row.payload is None and row.requested_at is not None


def test_unchanged_financial_month_never_rebuilds_by_ttl_but_myday_expires(engine, monkeypatch):
    monkeypatch.setattr(snapshots, 'compute', lambda *_: {'value': 'stable'})
    key = warm(engine, actor(engine))
    with Session(engine) as db:
        row = db.get(Snapshot, key)
        row.computed_at = now()-timedelta(hours=3)
        mark = snapshots.watermark(db, 'one', 'pnl_month')
        assert not snapshots.due(row, now(), mark)
        row.kind = 'myday'
        assert snapshots.due(row, now(), mark)
        db.rollback()
