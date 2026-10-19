"""Actual PostgreSQL transactions, isolated schemas and synthetic observations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url
from apps.api.models import Base, SKU, Task
from apps.api.signal_models import SalesSignalPolicy,SalesSignalEvaluation
from apps.api.workspace_models import ProductPolicy,SalesDay
from apps.api.services import sales_signal_worker as worker
from scripts.check_postgres_restore import test_url as validated_url

AT=datetime(2026,6,20,12,tzinfo=timezone.utc)


@pytest.fixture
def pg_signals():
    raw=os.getenv('TEST_DATABASE_URL')
    if not raw:pytest.skip('TEST_DATABASE_URL is not configured')
    requested=make_url(raw)
    if requested.database not in {'postgres','foodautoteam_test'}:
        raise ValueError('An isolated PostgreSQL test database is required')
    # Keep the restore tool strict about its control DB; validate host, port,
    # credentials and query there, then use the runner-owned test database.
    url=validated_url(requested.set(database='postgres').render_as_string(hide_password=False)).set(database=requested.database)
    schema='signal_transactions_'+uuid4().hex
    admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            for tenant in ['one','two']:
                db.add(SKU(id=tenant,tenant_id=tenant,code='SYNTHETIC',name='Synthetic',category='A',price=100,cost=20,stock=1,status='active'))
                db.add(ProductPolicy(tenant_id=tenant,sku_id=tenant,price_floor=50,price_ceiling=150,max_drr_pct=15,lead_days=14))
                db.add(SalesSignalPolicy(id=tenant,tenant_id=tenant,sku_id=tenant,enabled=True,source_note='Synthetic internal trial'))
                for i in range(1,15):
                    db.add(SalesDay(tenant_id=tenant,sku_id=tenant,channel='WB',account='manual',day=AT.date()-timedelta(days=i),units=2,stock=1,revenue=100,ad_spend=20,clicks=30))
            db.commit()
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_two_workers_atomic_dedup_and_oldest_attempt_progress(pg_signals):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:worker.tick(pg_signals,AT,1),range(2)))
    # Depending on scheduling, the second worker either skips the locked policy
    # or immediately advances to the other tenant's oldest unattempted policy.
    with Session(pg_signals) as db:
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation)) in {3,6}
        assert db.scalar(select(func.count()).select_from(Task)) in {2,4}
    assert all(result['failed']==0 for result in results)
    worker.tick(pg_signals,AT,100)
    with Session(pg_signals) as db:
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation))==6
        assert db.scalar(select(func.count()).select_from(Task))==4
    assert worker.tick(pg_signals,AT+timedelta(seconds=61))['created']==0


def test_actual_pg_poison_rolls_back_while_other_policy_commits(pg_signals,monkeypatch):
    original=worker.record
    def poison(db,user,*args,**kwargs):
        result=original(db,user,*args,**kwargs)
        if user['tenant_id']=='one':raise RuntimeError('synthetic private source')
        return result
    monkeypatch.setattr(worker,'record',poison)
    result=worker.tick(pg_signals,AT)
    assert result['failed']==1 and result['processed']==1 and 'private' not in str(result)
    with Session(pg_signals) as db:
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation).where(SalesSignalEvaluation.tenant_id=='one'))==0
        assert db.scalar(select(func.count()).select_from(Task).where(Task.tenant_id=='one'))==0
        assert db.scalar(select(func.count()).select_from(SalesSignalEvaluation).where(SalesSignalEvaluation.tenant_id=='two'))==3
    monkeypatch.setattr(worker,'record',original)
    assert worker.tick(pg_signals,AT+timedelta(seconds=61))['created']==3
