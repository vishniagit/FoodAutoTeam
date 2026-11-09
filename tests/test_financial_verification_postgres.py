"""Concurrent provider replay and validation on an isolated PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
from threading import Barrier, Event
from fastapi import HTTPException
import pytest
from sqlalchemy import event, func, select, text, update
from sqlalchemy.orm import Session
from apps.api.marketplace_work_models import MarketplaceFact as Fact
from apps.api.pnl_validation_models import MarketplaceNormalizationRun, PnlValidationRun
from apps.api.pnl_models import PnlMonth
from apps.api.workspace_models import OutboxEvent
from apps.api.services import marketplace_normalization as normalization, pnl_validation
from apps.api.services.event_worker import operations_delivery_tick
from test_financial_verification import fixture_fact
from test_postgres import postgres


def test_native_replay_race_retains_source_and_applies_once(postgres):
    with Session(postgres) as db:
        fact=fixture_fact(db,tenant='native');db.commit()
        identity, raw, raw_hash = fact.id, fact.raw, fact.payload_hash
        preview=normalization.preview(db,'native',date(2026,9,1),date(2026,9,30))
    def replay(_):
        with Session(postgres) as db:
            try:
                result=normalization.apply(db,{'tenant_id':'native','id':'fixture'},date(2026,9,1),date(2026,9,30),preview['preview_hash'])
                db.commit();return 200
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(replay,range(2)))
    assert 200 in results and all(result in (200,409) for result in results)
    with Session(postgres) as db:
        fact=db.get(Fact,identity)
        assert fact.amount==130 and fact.revision==2 and fact.raw==raw and fact.payload_hash==raw_hash
        assert db.scalar(select(func.count()).select_from(MarketplaceNormalizationRun))==1
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as db:db.execute(text("UPDATE marketplace_normalization_runs SET actor='changed'"))


def test_native_validation_delivery_once_and_immutable(postgres):
    with Session(postgres) as db:
        pnl_validation.enqueue(db,'native','2020-09');db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:operations_delivery_tick(postgres),range(2)))
    assert sum(result['failed'] for result in results)==0
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(PnlValidationRun))==1
        assert db.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.processed_at.is_(None)))==0
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as db:db.execute(text('DELETE FROM pnl_validation_runs'))


def test_native_concurrent_enqueue_commits_one_request_without_errors(postgres):
    with Session(postgres) as db:
        report=pnl_validation.calculate(db,'native','2020-09')
    inserting=Barrier(2)

    def synchronize_inserts(_connection,_cursor,statement,_parameters,_context,_many):
        # Force both requests to observe an absent event before either insert
        # commits. A start barrier alone would not exercise the unique conflict.
        if statement.lstrip().lower().startswith('insert into outbox_events'):
            inserting.wait(timeout=10)

    def enqueue(_):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='10s'"))
            result=pnl_validation.enqueue(db,'native','2020-09',report=report)
            db.commit()
            return result

    event.listen(postgres,'before_cursor_execute',synchronize_inserts)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(enqueue,range(2)))
    finally:
        event.remove(postgres,'before_cursor_execute',synchronize_inserts)
    assert results[0]['id']==results[1]['id']
    assert all(result['state']=='queued' for result in results)
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(OutboxEvent).where(
            OutboxEvent.tenant_id=='native',OutboxEvent.event_type==pnl_validation.EVENT_TYPE))==1


def test_native_concurrent_scans_skip_the_held_tenant_without_errors(postgres,monkeypatch):
    clock=datetime(2026,11,9,12,tzinfo=timezone.utc)
    with Session(postgres) as db:
        db.add(PnlMonth(tenant_id='native',month=date(2026,11,1)))
        db.commit()
    entered=Event();release=Event()
    calculate=pnl_validation.calculate

    def held_calculation(db,tenant,month):
        entered.set()
        assert release.wait(timeout=10),'First scan was not released'
        return calculate(db,tenant,month)

    monkeypatch.setattr(pnl_validation,'calculate',held_calculation)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(pnl_validation.tick,postgres,clock)
        try:
            assert entered.wait(timeout=10),'First scan never acquired the tenant'
            # The first scan holds its transaction lock and an uncommitted scan
            # marker. The second must skip it without waiting or reporting failure.
            second=pool.submit(pnl_validation.tick,postgres,clock)
            second_result=second.result(timeout=10)
        finally:
            release.set()
        first_result=first.result(timeout=15)
    assert second_result=={'checked':0,'queued':0,'failed':0}
    assert first_result=={'checked':1,'queued':1,'failed':0}
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(OutboxEvent).where(
            OutboxEvent.tenant_id=='native',OutboxEvent.event_type==pnl_validation.SCAN_EVENT_TYPE))==1
        assert db.scalar(select(func.count()).select_from(OutboxEvent).where(
            OutboxEvent.tenant_id=='native',OutboxEvent.event_type==pnl_validation.EVENT_TYPE))==1


def test_native_calculate_keeps_one_report_snapshot_during_committed_source_change(postgres,monkeypatch):
    with Session(postgres) as db:
        fact=fixture_fact(db,tenant='native')
        db.commit();identity=fact.id
    first_read=Event();writer_committed=Event()
    original_report=pnl_validation.pnl.report

    def report_after_writer(reader,user,month):
        # Establish the snapshot before the writer commits, then execute the real
        # report and its independent source, cost and normalization SELECTs.
        observed=reader.scalar(select(Fact.amount).where(Fact.id==identity))
        assert observed==Decimal('100.00')
        first_read.set()
        assert writer_committed.wait(timeout=10),'Source writer did not finish'
        return original_report(reader,user,month)

    monkeypatch.setattr(pnl_validation.pnl,'report',report_after_writer)

    def calculate():
        with Session(postgres) as db:
            return pnl_validation.calculate(db,'native','2026-09')

    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(calculate)
        try:
            assert first_read.wait(timeout=10),'Reader did not establish a snapshot'
            with Session(postgres) as db:
                db.execute(text("SET LOCAL statement_timeout='10s'"))
                db.execute(update(Fact).where(Fact.id==identity).values(amount=Decimal('130.00'),revision=Fact.revision+1))
                db.commit()
        finally:
            writer_committed.set()
        report=future.result(timeout=15)
    assert next(row for row in report['rows'] if row['code']=='sales')['amount']=='100.00'
    assert report['readiness']['sources']['normalization']['stale_rows']==1
    monkeypatch.setattr(pnl_validation.pnl,'report',original_report)
    with Session(postgres) as db:
        current=pnl_validation.calculate(db,'native','2026-09')
        assert db.get(Fact,identity).amount==Decimal('130.00')
    assert next(row for row in current['rows'] if row['code']=='sales')['amount']=='130.00'
    assert current['readiness']['sources']['normalization']['stale_rows']==0


def test_native_calculate_supports_a_session_bound_to_connection(postgres):
    with postgres.connect() as connection:
        with Session(bind=connection) as db:
            report=pnl_validation.calculate(db,'native','2020-09')
    assert report['month']=='2020-09' and report['status']=='draft'
