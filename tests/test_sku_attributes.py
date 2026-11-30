from datetime import datetime,timezone,timedelta
from uuid import uuid4
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,select,func,update,event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,SKU
from apps.api.sku_attribute_models import AttributeBase,SKUAttribute,SKUAttributeHistory
from apps.api.services import sku_attributes as service
from apps.api.domains import sku_attributes as domain,paged_lists
from apps.api.domains.platform_v3 import router as platform_router

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
URL='/v3/products/catalog/items/sku/attributes/handling_note'

def body(**kwargs):
    return {'version':0,'sku_version':1,'value':'Хранить аккуратно','owner_role':'logistician','source_kind':'manual',
        'source_ref':'Реестр склада 12','effective_on':'2026-10-05','idempotency_key':str(uuid4()),**kwargs}

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT)
    monkeypatch.setattr(paged_lists,'now',lambda:AT+timedelta(seconds=1))
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    SKU.__table__.create(engine);AttributeBase.metadata.create_all(engine)
    actor={'id':'log','tenant_id':'tenant','roles':['logistician'],'demo':True}
    with Session(engine) as db:
        for identity,tenant in [('sku','tenant'),('foreign','other')]:
            db.add(SKU(id=identity,tenant_id=tenant,code='CODE',name='Товар',category='other',stock=5,price=100,cost=77,version=1,updated_at=AT-timedelta(days=2)))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(platform_router);app.dependency_overrides[security.actor]=lambda:actor
    with TestClient(app) as client:yield client,engine,actor
    engine.dispose()

@pytest.mark.parametrize('role,allowed',[('head',True),('admin',True),('logistician',True),('product_manager',False),('buyer',False),('designer',False),('marketplace_manager',False),('finance',False),('viewer',False),('analyst',False)])
def test_real_fixed_field_owner_policy_not_generic_catalog_write(app,role,allowed):
    client,_,actor=app;actor['roles']=[role]
    assert client.put(URL,json=body()).status_code==(200 if allowed else 403)

@pytest.mark.parametrize('changes',[{'version':True},{'sku_version':1.0},{'value':3.5},{'value':True},{'source_ref':'https://host/?token=secret'},
    {'source_ref':'bearer secret'},{'source_ref':'x\ny'},{'source_kind':'erp_automatic'},{'owner_role':'head'},
    {'effective_on':'2026-10-07'},{'effective_on':'1999-01-01'},{'value':'x'*501},{'price':'999'},{'idempotency_key':'not-uuid'}])
def test_invalid_inputs_no_partial_write(app,changes):
    client,engine,_=app
    assert client.put(URL,json=body(**changes)).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(SKUAttributeHistory))==0 and db.get(SKU,'sku').version==1

def test_revoked_role_replay_denied_and_other_actor_key_conflict(app):
    client,_,actor=app;payload=body();assert client.put(URL,json=payload).status_code==200
    actor['roles']=['viewer'];assert client.put(URL,json=payload).status_code==403
    actor['roles']=['logistician'];actor['id']='other';assert client.put(URL,json=payload).status_code==409

def test_history_failure_rolls_back_current_and_parent(app,monkeypatch):
    client,engine,_=app
    def fail(*_):raise HTTPException(409,'Injected history failure')
    monkeypatch.setattr(service,'history_payload',fail)
    assert client.put(URL,json=body()).status_code==409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(SKUAttribute))==0
        assert db.scalar(select(func.count()).select_from(SKUAttributeHistory))==0
        assert db.get(SKU,'sku').version==1

def test_actual_sqlite_parent_lock_prevents_independent_source_change(tmp_path,monkeypatch):
    import sqlite3
    path=tmp_path/'sources.db';engine=create_engine('sqlite:///'+str(path));SKU.__table__.create(engine);AttributeBase.metadata.create_all(engine)
    monkeypatch.setattr(service,'now',lambda:AT)
    with Session(engine) as db:db.add(SKU(id='sku',tenant_id='tenant',code='x',name='x',category='x',stock=0,price=1,cost=1));db.commit()
    real=service.row;attempts=[]
    def hooked(*args):
        with sqlite3.connect(path,timeout=0) as writer:
            with pytest.raises(sqlite3.OperationalError,match='locked'):writer.execute("UPDATE skus SET version=2 WHERE id='sku'")
        attempts.append(True);return real(*args)
    monkeypatch.setattr(service,'row',hooked)
    try:
        with Session(engine) as db:
            service.save(db,{'id':'actor','tenant_id':'tenant','roles':['logistician']},'sku','handling_note',service.Input(**body()));db.commit()
        assert attempts
        with engine.begin() as conn:conn.execute(update(SKU).values(version=2))
    finally:engine.dispose()


@pytest.mark.parametrize('populated',[False,True])
def test_template_schema_sql_guards_and_populated_downgrade(populated,monkeypatch):
    from importlib.util import spec_from_file_location,module_from_spec
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.autogenerate import compare_metadata
    from sqlalchemy import inspect,text
    from sqlalchemy.exc import DatabaseError
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/sku_attributes.py'
    spec=spec_from_file_location('sku_attribute_template',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://');SKU.__table__.create(engine);monkeypatch.setattr(service,'now',lambda:AT)
    try:
        with engine.begin() as connection:
            context=MigrationContext.configure(connection,opts={'include_object':lambda _obj,name,_kind,_reflected,_compare:name!='skus'})
            with Operations.context(context):module.upgrade()
            from sqlalchemy import MetaData
            expected=MetaData()
            for model in (SKUAttribute,SKUAttributeHistory):model.__table__.to_metadata(expected)
            assert compare_metadata(context,expected)==[]
        if populated:
            with Session(engine) as db:
                db.add(SKU(id='sku',tenant_id='tenant',code='x',name='x',category='x',stock=0,price=1,cost=1));db.commit()
                service.save(db,{'id':'actor','tenant_id':'tenant','roles':['logistician']},'sku','handling_note',service.Input(**body()));db.commit()
            for statement in ('UPDATE sku_attribute_history SET fingerprint=fingerprint','DELETE FROM sku_attribute_history'):
                with engine.begin() as connection:
                    with pytest.raises(DatabaseError):connection.execute(text(statement))
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):
                    with pytest.raises(RuntimeError):module.downgrade()
            assert inspect(engine).has_table('sku_attribute_history')
        else:
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):module.downgrade()
            assert not inspect(engine).has_table('sku_attributes')
    finally:engine.dispose()
