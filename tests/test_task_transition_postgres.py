from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
"""Isolated actual45 SQL guard and concurrency proof."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from importlib.util import module_from_spec,spec_from_file_location
import os
from pathlib import Path
from threading import Barrier,Event
from uuid import uuid4
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine,delete,select,text,update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.models import Base,Task
from apps.api.task_transition_models import TaskTransitionFact as Fact
from apps.api.services import task_transitions as service

AT=datetime(2001,1,1,12,tzinfo=timezone.utc)


def template():
    spec=spec_from_file_location('task_fact_template',Path(__file__).resolve().parents[1]/'apps/api/migrations/versions/ad4502e39170_task_transition_facts.py')
    module=module_from_spec(spec);spec.loader.exec_module(module);return module


@pytest.fixture(params=['sqlite','postgresql'])
def engine(request,tmp_path):
    admin=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='task_fact_proof_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'facts.db'),connect_args={'timeout':15})
    try:
        Base.metadata.create_all(engine,tables=[Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__])
        module=template()
        with engine.begin() as conn:module.op=Operations(MigrationContext.configure(conn));module.upgrade()
        yield engine
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def seed(engine):
    with Session(engine) as db:
        row=Task(id='task',tenant_id='one',title='Observed task',role='buyer',status='open',due_at=AT,version=1)
        db.add(row);service.record_created(db,row,mode='manual',source_kind='task.create',at=AT);db.commit()


def test_actual_template_guards_unique_version_and_used_downgrade(engine):
    seed(engine)
    for statement in [update(Fact).values(mode='rule'),delete(Fact)]:
        with pytest.raises(DatabaseError):
            with engine.begin() as conn:conn.execute(statement)
    with Session(engine) as db:
        old=db.scalar(select(Fact));values={column.name:getattr(old,column.name) for column in Fact.__table__.columns};values['id']='duplicate'
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:conn.execute(Fact.__table__.insert().values(**values))
    module=template()
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as conn:module.op=Operations(MigrationContext.configure(conn));module.downgrade()
    with engine.connect() as conn:assert conn.scalar(select(Fact.id)) is not None


def test_concurrent_cas_one_actual_status_fact(engine):
    seed(engine);barrier=Barrier(2)
    def attempt(_):
        with Session(engine) as db:
            row=db.get(Task,'task');barrier.wait(timeout=10)
            try:
                service.change_status(db,row,1,'done',mode='domain_condition',source_kind='order.received',at=AT+timedelta(seconds=1));db.commit();return 200
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(attempt,range(2)))==[200,409]
    with Session(engine) as db:
        rows=db.scalars(select(Fact).order_by(Fact.new_version)).all()
        assert [row.new_version for row in rows]==[1,2] and db.get(Task,'task').version==2
        assert rows[-1].duration_us==1000000
        for row in rows:service.check(row)


def test_rollback_task_fact_pair_then_retry_same_version(engine):
    seed(engine)
    with Session(engine) as db:
        row=db.get(Task,'task');service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual_transition',at=AT+timedelta(microseconds=1));db.rollback()
    with Session(engine) as db:
        row=db.get(Task,'task');assert row.status=='open' and row.version==1
        assert len(db.scalars(select(Fact)).all())==1
        fact=service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual_transition',at=AT+timedelta(microseconds=1));db.commit()
        assert fact.duration_us==1


def test_bigint_duration_microseconds_exact_and_summary_decimal(engine):
    seed(engine);elapsed=timedelta(days=3650,microseconds=-1)
    with Session(engine) as db:
        row=db.get(Task,'task');fact=service.change_status(db,row,1,'done',mode='rule',source_kind='rule.stock_low',at=AT+elapsed);db.commit()
        assert fact.duration_us==315359999999999 and fact.duration_us>2147483647
        assert service.presented(fact)['duration_seconds']=='315359999.999999'
        service.check(fact)


def test_empty_template_roundtrip_keeps_existing_task_table(engine):
    module=template()
    with engine.begin() as conn:
        module.op=Operations(MigrationContext.configure(conn));module.downgrade();module.upgrade()
    seed(engine)


def test_postgres_current_task_lock_refresh_observes_committed_status(engine):
    if engine.dialect.name!='postgresql':pytest.skip('Actual PostgreSQL row-lock proof')
    seed(engine);locked=Event();second_started=Event();release=Event()
    def first():
        with Session(engine) as db:
            row=db.scalar(select(Task).where(Task.id=='task').with_for_update());locked.set()
            assert release.wait(timeout=10)
            service.change_status(db,row,1,'done',mode='manual',source_kind='task.manual_transition',at=AT+timedelta(seconds=1));db.commit()
    def second():
        assert locked.wait(timeout=10)
        with Session(engine) as db:
            cached=db.get(Task,'task');assert cached.status=='open';second_started.set()
            row=db.scalar(select(Task).where(Task.id=='task').with_for_update().execution_options(populate_existing=True))
            assert row.status=='done' and row.version==2
            service.change_status(db,row,2,'open',mode='manual',source_kind='task.manual_transition',at=AT+timedelta(seconds=2));db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(first);b=pool.submit(second);assert second_started.wait(timeout=10);release.set();a.result(timeout=15);b.result(timeout=15)
    with Session(engine) as db:
        fact=db.scalar(select(Fact).where(Fact.new_version==3));assert fact.interval_basis=='observed_reopen' and fact.duration_us is None
