"""Disposable native schema only; never marketplace/stock mutation."""
import os
from uuid import uuid4
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import create_engine,text,select,func
from sqlalchemy.orm import Session
from sqlalchemy import MetaData
from sqlalchemy.exc import DatabaseError
from alembic.operations import Operations
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from apps.api.models import SKU,Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.shipment_models import ShipmentPlan as Plan,ShipmentEvidence as Evidence
from apps.api.services import shipment_plans as service

def shipment_metadata():
    metadata=MetaData()
    for table in (Plan.__table__,Evidence.__table__):table.to_metadata(metadata)
    return metadata

from scripts.migration_templates import shipment_plans as ddl
from tests.test_shipment_plans import actor,plan,fact
@pytest.fixture
def native():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('Native TEST_DATABASE_URL not configured')
    schema='shipment_test_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        for table in (SKU.__table__,Task.__table__,BusinessCalendar.__table__,TaskTransitionFact.__table__):table.create(engine)
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):ddl.upgrade()
        with Session(engine) as db:
            db.add(SKU(id='sku',tenant_id='t',code='S',name='Product',category='c',stock=100,price=1,cost=1,version=1,status='active'));db.commit()
        yield engine
    finally:
        engine.dispose();assert schema.startswith('shipment_test_') and len(schema)==len('shipment_test_')+32
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
def create(engine):
    with Session(engine) as db:
        row,_=service.save(db,actor(),'create',plan());identity=row.plan_id;db.commit();return identity

def test_native_template_metadata_and_sql_guards(native):
    with native.connect() as connection:
        context=MigrationContext.configure(connection,opts={'include_object':lambda obj,name,kind,_r,_c:(name if kind=='table' else getattr(getattr(obj,'table',None),'name','')) in shipment_metadata().tables})
        assert compare_metadata(context,shipment_metadata())==[]
    create(native)
    for query in ('UPDATE shipment_evidence SET action=action','DELETE FROM shipment_evidence'):
        with pytest.raises(DatabaseError):
            with native.begin() as connection:connection.execute(text(query))
    with pytest.raises(RuntimeError):
        with native.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):ddl.downgrade()

def test_native_two_sent_cas_one_commits(native):
    identity=create(native);barrier=Barrier(2)
    def attempt(_):
        with Session(native) as db:
            db.execute(text("SET LOCAL lock_timeout='3s'"));barrier.wait(timeout=5)
            try:service.save(db,actor(),'sent',fact(units=7),identity);db.commit();return 200
            except service.HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,range(2)))
    assert sorted(results)==[200,409]
    with Session(native) as db:
        assert db.get(Plan,identity).sent_units==7
        assert db.scalar(select(func.count()).select_from(Evidence))==2
        assert db.get(SKU,'sku').stock==100

def test_native_parent_lock_final_task_and_old_replay(native,monkeypatch):
    identity=create(native);original=service.append;body=fact(units=5)
    def guarded(*args,**kw):
        with pytest.raises(DatabaseError) as error:
            with native.begin() as writer:writer.execute(text("SET LOCAL lock_timeout='100ms'"));writer.execute(text("UPDATE skus SET version=2 WHERE id='sku'"))
        assert getattr(error.value.orig,'sqlstate',None)=='55P03'
        return original(*args,**kw)
    monkeypatch.setattr(service,'append',guarded)
    with Session(native) as db:first,_=service.save(db,actor(),'sent',body,identity);first_id=first.id;db.commit()
    monkeypatch.setattr(service,'append',original)
    with native.begin() as writer:writer.execute(text("UPDATE skus SET version=2,status='archived' WHERE id='sku'"))
    with Session(native) as db:
        row,unchanged=service.save(db,actor(),'sent',body,identity);assert unchanged and row.id==first_id
        final,_=service.save(db,actor(),'accepted',fact(2,sku_version=2,units=0,accepted_final=True,acknowledge_historical_basis=True),identity);db.commit()
        assert not service.present(db,actor(),final)['source_current']
        assert db.scalar(select(func.count()).select_from(Task))==1
        assert db.scalar(select(func.count()).select_from(TaskTransitionFact))==1
        assert db.get(SKU,'sku').stock==100
