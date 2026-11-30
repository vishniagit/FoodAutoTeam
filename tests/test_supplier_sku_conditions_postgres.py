"""Independent native template/concurrency proof; no registered schema mutation."""
from datetime import date,datetime,timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
import os
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine,text,select,func
from sqlalchemy.orm import Session
from sqlalchemy import MetaData
from sqlalchemy.exc import DatabaseError
from alembic.operations import Operations
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from apps.api.models import Audit, Base, SKU, Task
from apps.api.workspace_models import OutboxEvent, BundleComponent, Idea, PurchaseOrder, Supplier
from apps.api.supplier_sku_models import (SKUProcurementParameter, SupplierSKUCondition as Binding,
                                          SupplierSKUConditionHistory as History)
from apps.api.services import supplier_sku_conditions as service

def condition_metadata():
    metadata=MetaData()
    for table in (Binding.__table__,History.__table__):table.to_metadata(metadata)
    return metadata


@pytest.fixture
def native(monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('TEST_DATABASE_URL not configured')
    schema='supplier_condition_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    spec=spec_from_file_location('condition_template',Path(__file__).resolve().parents[1]/'scripts/migration_templates/supplier_sku_conditions.py');template=module_from_spec(spec);spec.loader.exec_module(template)
    try:
        SKU.__table__.create(engine);Supplier.__table__.create(engine)
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):template.upgrade()
        monkeypatch.setattr(service,'now',lambda:datetime(2026,10,6,12,tzinfo=timezone.utc))
        with Session(engine) as db:
            db.add(SKU(id='sku',tenant_id='tenant',code='CODE',name='Product',category='Operational',stock=0,price=1,cost=1,version=1))
            for n in (1,2,3):db.add(Supplier(id=f's{n}',tenant_id='tenant',name=f'Supplier{n}',country='China',language='Russian',status='active',lead_days=99,moq=99,pack_size=99,version=1))
            db.commit()
        yield engine,template
    finally:
        engine.dispose();assert schema.startswith('supplier_condition_') and len(schema)==len('supplier_condition_')+32
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()

ACTOR={'id':'buyer','tenant_id':'tenant','roles':['buyer']}
def payload(**changes):return service.Input(**{'version':0,'sku_version':1,'supplier_version':1,'assignment':'primary','state':'active','source_ref':'Manual register','conditions':'Explicit operational conditions','effective_on':date(2026,10,6),'idempotency_key':str(uuid4()),**changes})

def test_native_template_metadata_sql_immutability_and_populated_downgrade(native):
    engine,template=native
    with engine.connect() as connection:
        context=MigrationContext.configure(connection,opts={'include_object':lambda obj,name,kind,_r,_c:(name if kind=='table' else getattr(getattr(obj,'table',None),'name','')) in condition_metadata().tables})
        assert compare_metadata(context,condition_metadata())==[]
    with Session(engine) as db:service.save(db,ACTOR,'sku','s1',payload());db.commit()
    for query in ('UPDATE supplier_sku_condition_history SET fingerprint=fingerprint','DELETE FROM supplier_sku_condition_history'):
        with pytest.raises(DatabaseError):
            with engine.begin() as connection:connection.execute(text(query))
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):template.downgrade()
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(History))==1

def test_native_competing_primary_replacements_only_one_can_commit(native):
    engine,_=native
    with Session(engine) as db:first=service.save(db,ACTOR,'sku','s1',payload());db.commit()
    barrier=Barrier(2)
    def attempt(identity):
        with Session(engine) as db:
            db.execute(text("SET LOCAL lock_timeout='3s'"));barrier.wait(timeout=5)
            try:result=service.save(db,ACTOR,'sku',identity,payload(replace_primary={'binding_id':first['binding_id'],'version':1}));db.commit();return 200,result['binding_id']
            except HTTPException as error:db.rollback();return error.status_code,None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,['s2','s3']))
    assert sorted(code for code,_ in results)==[200,409]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Binding).where(Binding.assignment=='primary',Binding.state=='active'))==1
        assert db.scalar(select(func.count()).select_from(History))==3
        old=db.get(Binding,first['binding_id']);assert old.assignment=='reserve' and old.version==2

def test_native_parent_writers_block_before_frozen_capture_and_original_replay_stales(native,monkeypatch):
    engine,_=native;original=service.append;proof=[];body=payload()
    def guarded(*args,**kwargs):
        for query in ("UPDATE skus SET version=2 WHERE id='sku'","UPDATE suppliers SET version=2 WHERE id='s1'"):
            with pytest.raises(DatabaseError) as error:
                with engine.begin() as writer:writer.execute(text("SET LOCAL lock_timeout='100ms'"));writer.execute(text(query))
            assert getattr(error.value.orig,'sqlstate',None)=='55P03';proof.append(query)
        return original(*args,**kwargs)
    monkeypatch.setattr(service,'append',guarded)
    with Session(engine) as db:first=service.save(db,ACTOR,'sku','s1',body);db.commit()
    assert len(proof)==2
    with engine.begin() as writer:writer.execute(text("UPDATE skus SET version=2 WHERE id='sku'"))
    with Session(engine) as db:
        replay=service.save(db,ACTOR,'sku','s1',body);assert replay['unchanged'] and replay['id']==first['id'] and not replay['source_current']

def test_native_actual_order_source_locks_roll_back_primary_and_uuid_on_conflict(native,monkeypatch):
    from threading import Event
    from apps.api.calendar_models import BusinessCalendar
    from apps.api.task_transition_models import TaskTransitionFact
    from apps.api.domains import supply
    from apps.api.sku_launch_models import SKULaunchRequest
    from apps.api.warehouse_stock_models import FulfillmentDecision
    from apps.api.workspace_v2_models import WorkspaceProductDetail
    engine,_=native
    models = (Audit, BusinessCalendar, BundleComponent, FulfillmentDecision, Idea, OutboxEvent,
              PurchaseOrder, SKULaunchRequest, SKUProcurementParameter, Task, TaskTransitionFact,
              WorkspaceProductDetail)
    Base.metadata.create_all(engine, tables=[model.__table__ for model in models])
    today = date(2026, 10, 6)
    monkeypatch.setattr(supply, 'today', lambda: today)
    monkeypatch.setattr(supply.purchase_conditions, 'today', lambda: today)
    with Session(engine) as db:
        db.add(SKUProcurementParameter(tenant_id='tenant', sku_id='sku', supplier_id='s2',
                                       production_days=5, delivery_days=3, moq=1, pack_units=1,
                                       source_ref='Confirmed order terms', effective_on=today))
        first=service.save(db,ACTOR,'sku','s1',payload());db.commit()
    held=Event();release=Event();original=supply.purchase_conditions.locked
    def pause(*args, **kwargs):
        basis = original(*args, **kwargs)
        held.set()
        assert release.wait(5)
        return basis
    monkeypatch.setattr(supply.purchase_conditions, 'locked', pause)
    def legacy():
        with Session(engine) as db:
            db.execute(text("SET LOCAL lock_timeout='3s'"))
            return supply.order_create(supply.OrderInput(supplier_id='s2',sku_id='sku',quantity=99,unit_cost='1',expected_on=date(2026,10,20)),ACTOR,db)
    body=payload(replace_primary={'binding_id':first['binding_id'],'version':1})
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(legacy);assert held.wait(5)
        try:
            with Session(engine) as db:
                db.execute(text("SET LOCAL lock_timeout='300ms'"))
                with pytest.raises(HTTPException) as error:service.save(db,ACTOR,'sku','s2',body)
                assert error.value.status_code==409 and 'занят' in error.value.detail
                assert not db.in_transaction() # exact whole-attempt rollback, not a savepoint
        finally:release.set()
        assert future.result(timeout=5)['status']=='draft'
    with Session(engine) as db:
        assert db.get(Binding,first['binding_id']).assignment=='primary'
        assert db.scalar(select(func.count()).select_from(History))==1
        assert db.scalar(select(History.id).where(History.idempotency_key==str(body.idempotency_key))) is None
        assert db.scalar(select(func.count()).select_from(PurchaseOrder))==1
        result=service.save(db,ACTOR,'sku','s2',body);db.commit();assert not result['unchanged']

def test_native_actual_contract_edit_inverse_conflict_rolls_back_and_completes(native,monkeypatch):
    from threading import Event
    from apps.api.contract_models import SupplierContract
    from apps.api.domains import contracts
    engine,_=native
    Base.metadata.create_all(engine, tables=[model.__table__ for model in (Audit, Task, SupplierContract)])
    with Session(engine) as db:
        db.add(SupplierContract(id='contract',tenant_id='tenant',supplier_id='s1',title='Manual contract',reference='Ref123',source_text='Manual original terms',terms={'payment':'old','quality':'old','liability':'old','delivery':'old'},status='draft',version=1));db.commit()
        source=service.reference(db,ACTOR,'contract','contract','s1','sku')
    body=payload(reference_kind='contract',reference_id='contract',reference_version=1,reference_hash=service.digest(source))
    held=Event();release=Event();original=contracts.owned
    def pause(db,model,identity,tenant):
        row=original(db,model,identity,tenant)
        if model is SupplierContract:held.set();assert release.wait(5)
        return row
    monkeypatch.setattr(contracts,'owned',pause)
    def legacy():
        with Session(engine) as db:
            db.execute(text("SET LOCAL lock_timeout='3s'"))
            return contracts.edit('contract',contracts.ContractEdit(supplier_id='s1',version=1,title='New manual terms',reference='Ref123',source_text='Changed original terms',terms={'payment':'manual payment','quality':'manual quality','liability':'manual liability','delivery':'manual delivery'}),ACTOR,db)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(legacy);assert held.wait(5)
        try:
            with Session(engine) as db:
                db.execute(text("SET LOCAL lock_timeout='300ms'"))
                with pytest.raises(HTTPException) as error:service.save(db,ACTOR,'sku','s1',body)
                assert error.value.status_code==409 and 'занят' in error.value.detail
                assert not db.in_transaction()
        finally:release.set()
        assert future.result(timeout=5)['version']==2
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Binding))==0
        assert db.scalar(select(func.count()).select_from(History))==0
        with pytest.raises(HTTPException) as error:service.save(db,ACTOR,'sku','s1',body)
        assert error.value.status_code==409
        db.rollback()
