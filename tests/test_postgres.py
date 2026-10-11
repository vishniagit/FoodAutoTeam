"""Runs in CI with a dedicated PostgreSQL service; isolated disposable schemas."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Audit, Rule, SKU, Task, now
from apps.api.services.automation import scheduler_tick
from apps.api.main import seed
from apps.api.domains.approvals import ensure_workspace

@pytest.fixture
def postgres():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    schema='test_'+uuid4().hex
    admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        migrate(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()

def test_postgres_migrations_money_and_immutable_audit(postgres):
    with Session(postgres) as db:
        seed(db);ensure_workspace(db,'demo')
        assert str(db.scalar(select(SKU).where(SKU.code=='ST-001')).price)=='490.00'
        db.add(Audit(tenant_id='demo',actor='test',action='test',detail={}))
        db.commit()
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as conn:conn.execute(text("UPDATE audit SET action='changed'"))
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as conn:conn.execute(text('DELETE FROM audit'))
    migrate(postgres)

def test_concurrent_scheduler_claims_once(postgres):
    with Session(postgres) as db:
        seed(db);ensure_workspace(db,'demo')
        rule=db.scalar(select(Rule).where(Rule.tenant_id=='demo'))
        clock=now()
        rule.schedule_minutes=5;rule.next_run_at=clock
        db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:scheduler_tick(postgres,clock),range(2)))
    assert sum(r['runs'] for r in results)==1
    with Session(postgres) as db:
        tasks=db.scalars(select(Task).where(Task.source=='stock_low')).all()
        assert len(tasks)==3

def test_concurrent_event_delivery_aggregates_once(postgres):
    from apps.api.workspace_models import OutboxEvent
    from apps.api.models import Notification
    from apps.api.services.event_worker import operations_tick
    with Session(postgres) as db:
        for _ in range(50):db.add(OutboxEvent(tenant_id='demo',event_type='payout.mismatch',payload={'reference':'same'}))
        db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        processed=list(pool.map(lambda _:operations_tick(postgres),range(2)))
    assert sum(processed)==50
    with Session(postgres) as db:
        notifications=db.scalars(select(Notification)).all()
        assert len(notifications)==1 and notifications[0].event_count==50


def test_concurrent_global_and_tenant_quality_scan_once(postgres):
    from datetime import timedelta
    from apps.api.workspace_models import QualityDocument, OutboxEvent
    from apps.api.quality_expiry_models import QualityExpiryPolicy, QualityExpiryMilestone
    from apps.api.services.quality_expiry import scan_quality_expiry
    today=now().date()
    with Session(postgres) as db:
        seed(db)
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        db.add(QualityDocument(tenant_id='demo',sku_id=sku.id,kind='certificate',number='PG-QUALITY',
            valid_from=today-timedelta(days=100),valid_until=today+timedelta(days=25),file_ref='synthetic-test'))
        db.add(QualityExpiryPolicy(tenant_id='demo',routes={str(day):'product_manager' for day in (60,30,7,0)}))
        db.commit()
    def scan(tenant):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='10s'"))
            result=scan_quality_expiry(db,tenant=tenant,today=today)
            db.commit()
            return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(scan,[None,'demo']))
    assert sum(result['triggered'] for result in results)==1
    with Session(postgres) as db:
        assert len(list(db.scalars(select(QualityExpiryMilestone))))==2
        assert len(list(db.scalars(select(OutboxEvent).where(OutboxEvent.event_type=='quality.expiry_milestone'))))==1
        assert len(list(db.scalars(select(Task).where(Task.source=='quality_doc_expiring'))))==1
