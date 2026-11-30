from datetime import date
from uuid import uuid4
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine,select,func,text,update
from sqlalchemy.orm import Session
from sqlalchemy import MetaData
from sqlalchemy.pool import StaticPool
from apps.api.models import Base,SKU,Task
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.calendar_models import BusinessCalendar
from apps.api.shipment_models import ShipmentPlan as Plan,ShipmentEvidence as Evidence
from apps.api.services import shipment_plans as service

def shipment_metadata():
    metadata=MetaData()
    for table in (Plan.__table__,Evidence.__table__):table.to_metadata(metadata)
    return metadata

from scripts.migration_templates import shipment_plans as ddl
from alembic.migration import MigrationContext
from alembic.operations import Operations

def actor(role='logistician',tenant='t'):return {'id':role,'tenant_id':tenant,'roles':[role]}
def key():return str(uuid4())
def plan(**kw):return {'sku_id':'sku','sku_version':1,'channel':'WB','account_label':'аккаунт','origin_label':'склад отправки','destination_label':'склад приёмки','declared_slot':None,'planned_on':'2026-10-20','planned_units':10,'source_ref':'ручной журнал','source_note':'подготовлено логистом','idempotency_key':key(),**kw}
def fact(version=1,**kw):return {'version':version,'sku_version':1,'units':3,'observed_on':str(date.today()),'source_ref':'ручная запись','source_note':'сверка ручных оснований','accepted_final':False,'acknowledge_historical_basis':False,'idempotency_key':key(),**kw}
@pytest.fixture
def db():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);Base.metadata.create_all(engine);shipment_metadata().create_all(engine)
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='t',code='S',name='Товар',category='c',price=10,cost=4,stock=100,status='active',version=1));db.commit();yield db
    engine.dispose()
def save(db,action,body,identity=None,user=None):
    value=service.save(db,user or actor(),action,body,identity);db.commit();return value
@pytest.mark.parametrize('role,allowed',[('head',True),('admin',True),('logistician',True),('buyer',False),('finance',False),('viewer',False),('product_manager',False),('analyst',False),('designer',False),('marketplace_manager',False)])
def test_write_roles(db,role,allowed):
    if allowed:save(db,'create',plan(),user=actor(role))
    else:
        with pytest.raises(HTTPException) as error:save(db,'create',plan(),user=actor(role))
        assert error.value.status_code==403
@pytest.mark.parametrize('units',[True,1.2,'3',-1,10000001])
def test_strict_units(units):
    with pytest.raises(ValidationError):service.FactInput(**fact(units=units))
def test_partial_final_and_original_replay(db):
    created,_=save(db,'create',plan());identity=created.plan_id
    save(db,'sent',fact(units=10),identity)
    save(db,'accepted',fact(2,units=3),identity)
    body=fact(3,units=2,accepted_final=True)
    final,_=save(db,'accepted',body,identity)
    row=db.get(Plan,identity);assert (row.sent_units,row.accepted_units,row.accepted_final)==(10,5,True)
    assert row.task_id and db.scalar(select(func.count()).select_from(Task))==1
    assert db.scalar(select(func.count()).select_from(TaskTransitionFact))==1
    replay,unchanged=save(db,'accepted',body,identity);assert unchanged and replay.id==final.id
    assert db.get(SKU,'sku').stock==100
    with pytest.raises(HTTPException):save(db,'sent',fact(4),identity)
def test_zero_final_allowed_only_after_sent(db):
    created,_=save(db,'create',plan())
    with pytest.raises(HTTPException):save(db,'accepted',fact(units=0,accepted_final=True),created.plan_id)
    db.rollback();save(db,'sent',fact(units=5),created.plan_id)
    save(db,'accepted',fact(2,units=0,accepted_final=True),created.plan_id)
    assert db.get(Plan,created.plan_id).accepted_units==0
def test_stale_historical_acceptance_preserves_original_sku(db):
    created,_=save(db,'create',plan());save(db,'sent',fact(units=5),created.plan_id)
    db.execute(update(SKU).where(SKU.id=='sku').values(version=2,status='archived'));db.commit()
    body=fact(2,sku_version=2,units=5,accepted_final=True)
    with pytest.raises(HTTPException) as error:save(db,'accepted',body,created.plan_id)
    assert error.value.status_code==409;db.rollback()
    final,_=save(db,'accepted',{**body,'acknowledge_historical_basis':True},created.plan_id)
    assert final.snapshot['plan']['sku_version']==1 and final.snapshot['sku']['version']==2
    assert service.present(db,actor(),final)['source_current'] is False
    replay,unchanged=save(db,'create',plan(idempotency_key=created.idempotency_key));assert unchanged and replay.id==created.id
def test_cas_and_bounds_no_fact(db):
    created,_=save(db,'create',plan())
    for action,body in [('sent',fact(99)),('sent',fact(units=11)),('accepted',fact(units=1))]:
        with pytest.raises(HTTPException):save(db,action,body,created.plan_id)
        db.rollback()
    assert db.scalar(select(func.count()).select_from(Evidence))==1
def test_revise_refreshes_before_sent_and_cancel(db):
    created,_=save(db,'create',plan());db.execute(update(SKU).where(SKU.id=='sku').values(version=2));db.commit()
    body=plan(version=1,sku_version=2,planned_units=7)
    revised,_=save(db,'revise',body,created.plan_id);assert revised.snapshot['plan']['sku_version']==2
    save(db,'cancel',{k:v for k,v in fact(2,sku_version=2).items() if k in ('version','sku_version','source_ref','source_note','idempotency_key')},created.plan_id)
    assert db.get(Plan,created.plan_id).cancelled
def test_uuid_changed_body_tenant_and_integrity(db):
    body=plan();created,_=save(db,'create',body)
    with pytest.raises(HTTPException) as error:save(db,'create',{**body,'planned_units':9})
    assert error.value.status_code==409;db.rollback()
    with pytest.raises(HTTPException) as error:service.evidence(db,actor(tenant='other'),created.id)
    assert error.value.status_code==404
    db.execute(text("UPDATE shipment_evidence SET snapshot='{}' WHERE id=:id"),{'id':created.id});db.commit()
    with pytest.raises(HTTPException):service.evidence(db,actor(),created.id)
def test_final_task_and_evidence_rollback(db,monkeypatch):
    created,_=save(db,'create',plan());save(db,'sent',fact(units=5),created.plan_id)
    original=db.flush
    def broken(*args,**kw):
        if any(isinstance(row,Evidence) and row.action=='accepted' for row in db.new):raise RuntimeError('injected evidence failure')
        return original(*args,**kw)
    monkeypatch.setattr(db,'flush',broken)
    with pytest.raises(RuntimeError):service.save(db,actor(),'accepted',fact(2,units=0,accepted_final=True),created.plan_id)
    db.rollback();monkeypatch.setattr(db,'flush',original)
    assert not db.get(Plan,created.plan_id).accepted_final
    assert db.scalar(select(func.count()).select_from(Task))==0
    assert db.scalar(select(func.count()).select_from(TaskTransitionFact))==0
def test_explicit_template_guards_and_empty_roundtrip():
    engine=create_engine('sqlite://')
    with engine.begin() as connection:
        ctx=MigrationContext.configure(connection)
        with Operations.context(ctx):ddl.upgrade();ddl.downgrade();ddl.upgrade()
        connection.execute(text("INSERT INTO shipment_evidence(id,tenant_id,plan_id,version,action,idempotency_key,request_hash,fingerprint,actor_hash,snapshot,created_at) VALUES('e','t','p',1,'create','k','h','f','a','{}','2026-10-06')"))
        for statement in ("UPDATE shipment_evidence SET action='sent'","DELETE FROM shipment_evidence"):
            with pytest.raises(Exception):connection.execute(text(statement))
        with Operations.context(ctx),pytest.raises(RuntimeError):ddl.downgrade()
    engine.dispose()

def test_current_row_tampering_rejected(db):
    created,_=save(db,'create',plan());db.execute(update(Plan).where(Plan.id==created.plan_id).values(destination_label='подмена'));db.commit()
    with pytest.raises(HTTPException) as error:service.owned(db,actor(),created.plan_id)
    assert error.value.status_code==409

def test_oversized_snapshot_sql_rejected(db):
    created,_=save(db,'create',plan());db.execute(text('UPDATE shipment_evidence SET snapshot=:value WHERE id=:id'),{'value':'{"oversized":"'+'x'*20000+'"}','id':created.id});db.commit()
    with pytest.raises(HTTPException) as error:service.evidence(db,actor(),created.id)
    assert error.value.status_code==404

def test_http_bounded_metadata_no_source_json(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from apps.api.domains.shipment_plans import reader
    from apps.api.domains.platform_v3.procurement_ops import router
    from apps.api.security import actor as authenticated_user, db_session
    from sqlalchemy import event
    app=FastAPI();app.include_router(router, prefix='/v3');app.dependency_overrides[reader]=lambda:actor();app.dependency_overrides[authenticated_user]=actor;app.dependency_overrides[db_session]=lambda:db
    for index in range(27):save(db,'create',plan(destination_label='склад'+str(index)))
    sql=[]
    def capture(conn,cursor,statement,parameters,context,executemany):sql.append(statement)
    event.listen(db.get_bind(),'before_cursor_execute',capture)
    with TestClient(app) as client:
        first=client.get('/v3/supply/procurement/shipment-plans');assert first.status_code==200
        body=first.json();assert len(body['items'])==25 and body['has_more']
        second=client.get('/v3/supply/procurement/shipment-plans',params={'cursor':body['next_cursor']});assert len(second.json()['items'])==2 and not second.json()['has_more']
    event.remove(db.get_bind(),'before_cursor_execute',capture)
    projections=[statement.split('FROM')[0] for statement in sql if 'FROM shipment_plans' in statement]
    assert projections and all('source_note' not in statement and 'source_ref' not in statement for statement in projections)
    assert db.scalar(select(func.count()).select_from(Evidence))==27
