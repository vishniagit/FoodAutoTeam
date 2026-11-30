"""Independent supplier/SKU conditions preparation, no mounted business mutations."""
from datetime import date,datetime,timezone
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func,update,event,text
from sqlalchemy.orm import Session
from sqlalchemy import MetaData
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import SKU,Base
from apps.api.workspace_models import Supplier,Quote
from apps.api.contract_models import SupplierContract
from apps.api.supplier_sku_models import SupplierSKUCondition as Binding,SupplierSKUConditionHistory as History
from apps.api.services import supplier_sku_conditions as service

def condition_metadata():
    metadata=MetaData()
    for table in (Binding.__table__,History.__table__):table.to_metadata(metadata)
    return metadata

from apps.api.domains import supplier_sku_conditions as domain,paged_lists

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
def body(**changes):return {'version':0,'sku_version':1,'supplier_version':1,'assignment':'primary','state':'active','lead_days':None,'moq':None,'pack_units':None,'conditions':'Explicit manual conditions','source_ref':'Register 14','effective_on':'2026-10-06','idempotency_key':str(uuid4()),**changes}
@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    for model in (SKU,Supplier,Quote,SupplierContract):model.__table__.create(engine)
    Binding.__table__.create(engine);History.__table__.create(engine)
    actor={'id':'head','tenant_id':'one','roles':['head']}
    with Session(engine) as db:
        for tenant in ('one','other'):
            db.add(SKU(id='sku' if tenant=='one' else 'foreign',tenant_id=tenant,code=tenant,name='Actual SKU',category='Operational',stock=0,price=Decimal('99'),cost=Decimal('88'),version=1))
            for n in (1,2,3):db.add(Supplier(id=f's{n}' if tenant=='one' else f'f{n}',tenant_id=tenant,name=f'Supplier {n}',country='China',language='Russian',status='active',lead_days=45,moq=777,pack_size=50,version=1))
        db.add(Quote(id='quote',tenant_id='one',supplier_id='s1',sku_id='sku',quantity=10,unit_price=Decimal('999'),shipping=0,duties=0,tax=0,certification=0,currency='RUB',exchange_rate=1,rate_date=date(2026,10,6),source='Private pricing notes'))
        db.add(SupplierContract(id='contract',tenant_id='one',supplier_id='s1',reference='Contract',title='Registered',terms={'secret_price':123},source_text='PRIVATE CONTRACT',status='draft',version=1));db.commit()
    application=FastAPI();application.state.engine=engine;application.include_router(domain.router);application.dependency_overrides[security.actor]=lambda:actor
    with TestClient(application) as client:yield client,engine,actor
    engine.dispose()
def exact(client,result):return client.get(f'/v3/supply/procurement/conditions/bindings/{result['binding_id']}').json()

def test_independent_sqlite_source_writer_blocked_before_snapshot(tmp_path,monkeypatch):
    import sqlite3
    engine=create_engine('sqlite:///'+str(tmp_path/'conditions.db'))
    SKU.__table__.create(engine);Supplier.__table__.create(engine);Binding.__table__.create(engine);History.__table__.create(engine)
    actor={'id':'buyer','tenant_id':'one','roles':['buyer']};monkeypatch.setattr(service,'now',lambda:AT)
    with Session(engine) as db:db.add(SKU(id='sku',tenant_id='one',code='CODE',name='Product',category='Operational',stock=0,price=1,cost=1,version=1));db.add(Supplier(id='s1',tenant_id='one',name='Supplier',country='China',language='Russian',status='active',lead_days=99,moq=99,pack_size=99,version=1));db.commit()
    original=service.append;observed=[]
    def guarded(*args,**kwargs):
        for query in ("UPDATE skus SET version=2 WHERE id='sku'","UPDATE suppliers SET version=2 WHERE id='s1'"):
            with sqlite3.connect(tmp_path/'conditions.db',timeout=0) as writer:
                with pytest.raises(sqlite3.OperationalError,match='locked'):writer.execute(query)
            observed.append(query)
        return original(*args,**kwargs)
    monkeypatch.setattr(service,'append',guarded)
    try:
        with Session(engine) as db:service.save(db,actor,'sku','s1',service.Input(**body()));db.commit()
    finally:engine.dispose()
    assert len(observed)==2


@pytest.mark.parametrize('populated',[False,True])
def test_explicit_template_shape_immutable_sql_guards_and_downgrade(populated,monkeypatch):
    from importlib.util import spec_from_file_location,module_from_spec
    from pathlib import Path
    from alembic.operations import Operations
    from alembic.migration import MigrationContext
    from alembic.autogenerate import compare_metadata
    from sqlalchemy.exc import DatabaseError
    from sqlalchemy import inspect
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/supplier_sku_conditions.py'
    spec=spec_from_file_location('conditions_template',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://');SKU.__table__.create(engine);Supplier.__table__.create(engine);monkeypatch.setattr(service,'now',lambda:AT)
    try:
        with engine.begin() as connection:
            context=MigrationContext.configure(connection,opts={'include_object':lambda obj,name,kind,_r,_c:(name if kind=='table' else getattr(getattr(obj,'table',None),'name','')) in condition_metadata().tables})
            with Operations.context(context):module.upgrade()
            assert compare_metadata(context,condition_metadata())==[]
        if populated:
            actor={'id':'buyer','tenant_id':'one','roles':['buyer']}
            with Session(engine) as db:
                db.add(SKU(id='sku',tenant_id='one',code='CODE',name='Product',category='Operational',stock=0,price=1,cost=1,version=1));db.add(Supplier(id='s1',tenant_id='one',name='Supplier',country='China',language='Russian',status='active',lead_days=99,moq=99,pack_size=99,version=1));db.commit()
                service.save(db,actor,'sku','s1',service.Input(**body()));db.commit()
            for query in ('UPDATE supplier_sku_condition_history SET fingerprint=fingerprint','DELETE FROM supplier_sku_condition_history'):
                with pytest.raises(DatabaseError):
                    with engine.begin() as connection:connection.execute(text(query))
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):
                    with pytest.raises(RuntimeError,match='Cannot downgrade'):module.downgrade()
            assert inspect(engine).has_table('supplier_sku_conditions')
        else:
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):module.downgrade()
            assert not inspect(engine).has_table('supplier_sku_conditions') and inspect(engine).has_table('skus')
    finally:engine.dispose()
