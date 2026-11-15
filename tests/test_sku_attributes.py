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

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
URL='/sku-attributes/sku/attributes/handling_note'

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
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:actor
    with TestClient(app) as client:yield client,engine,actor
    engine.dispose()

def test_independent_schema_and_finite_safe_missing(app):
    client,_,actor=app
    assert AttributeBase is Base and {'sku_attributes','sku_attribute_history'} <= Base.metadata.tables.keys()
    data=client.get('/sku-attributes/sku/attributes').json()
    assert len(data['items'])==11 and set(data['sku'])=={'id','code','name','status','version'}
    assert all(row['source_kind'] is None and row['owner_role'] is None and row['configured'] is False for row in data['items'])
    assert sum(row['may_write'] for row in data['items'])==3
    actor['roles']=['viewer'];assert not any(row['may_write'] for row in client.get('/sku-attributes/keys').json()['items'])
    assert client.get('/sku-attributes/foreign/attributes').status_code==404
    assert client.get('/sku-attributes/sku/attributes/cost').status_code==404

def test_save_history_replay_stale_binding_no_parent_mutation(app):
    client,engine,_=app;payload=body()
    with Session(engine) as db:before=db.get(SKU,'sku').updated_at
    saved=client.put(URL,json=payload);assert saved.status_code==200
    saved=saved.json();assert saved['version']==1 and saved['immutable'] and saved['source_current'] and saved['externally_verified'] is False
    assert client.put(URL,json=payload).json()['unchanged'] is True
    assert client.put(URL,json={**payload,'value':'Другой текст'}).status_code==409
    with Session(engine) as db:
        sku=db.get(SKU,'sku');assert sku.version==1 and sku.updated_at==before and sku.cost==77 and sku.stock==5
        assert db.scalar(select(func.count()).select_from(SKUAttributeHistory))==1
        sku.version=2;db.commit()
    replay=client.put(URL,json=payload).json();assert replay['id']==saved['id'] and replay['source_current'] is False
    assert client.put(URL,json=body(version=1)).status_code==409
    history=client.get(URL+'/history').json()['items'];assert len(history)==1 and 'value' not in history[0] and 'source_ref' not in history[0]
    assert client.get('/sku-attributes/history/'+saved['id']).json()['source_current'] is False

@pytest.mark.parametrize('role,allowed',[('head',True),('admin',True),('logistician',True),('product_manager',False),('buyer',False),('designer',False),('marketplace_manager',False),('finance',False),('viewer',False),('analyst',False)])
def test_real_fixed_field_owner_policy_not_generic_catalog_write(app,role,allowed):
    client,_,actor=app;actor['roles']=[role]
    assert client.put(URL,json=body()).status_code==(200 if allowed else 403)

@pytest.mark.parametrize('key,value,role',[('dispatch_lead_days',0,'buyer'),('sale_pack_units',1,'marketplace_manager'),('pallet_capacity_units',100000,'logistician'),('fragile_handling',False,'logistician'),('visual_brief','Текст оформления','designer'),('positioning_note','Ручная заметка','product_manager')])
def test_each_key_typed_value_and_owner(app,key,value,role):
    client,_,actor=app;actor['roles']=[role]
    result=client.put('/sku-attributes/sku/attributes/'+key,json=body(value=value,owner_role=role)).json()
    assert type(result['value']) is type(value) and result['value']==value

@pytest.mark.parametrize('changes',[{'version':True},{'sku_version':1.0},{'value':3.5},{'value':True},{'source_ref':'https://host/?token=secret'},
    {'source_ref':'bearer secret'},{'source_ref':'x\ny'},{'source_kind':'erp_automatic'},{'owner_role':'head'},
    {'effective_on':'2026-10-07'},{'effective_on':'1999-01-01'},{'value':'x'*501},{'price':'999'},{'idempotency_key':'not-uuid'}])
def test_invalid_inputs_no_partial_write(app,changes):
    client,engine,_=app
    assert client.put(URL,json=body(**changes)).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(SKUAttributeHistory))==0 and db.get(SKU,'sku').version==1

def test_exact_boolean_not_integer_and_int_not_boolean(app):
    client,_,_=app
    assert client.put('/sku-attributes/sku/attributes/pallet_capacity_units',json=body(value=True)).status_code==422
    assert client.put('/sku-attributes/sku/attributes/fragile_handling',json=body(value=1)).status_code==422

def test_history_page_cursor_actor_key_and_old_evidence_not_latest(app):
    client,_,actor=app;first=None
    for version in range(27):
        result=client.put(URL,json=body(version=version,value='Пометка '+str(version))).json()
        if first is None:first=result
    data=client.get(URL+'/history').json();assert len(data['items'])==25 and data['has_more']
    tail=client.get(URL+'/history',params={'cursor':data['next_cursor']}).json();assert len(tail['items'])==2 and tail['next_cursor'] is None
    assert client.get('/sku-attributes/history/'+first['id']).json()['source_current'] is False
    actor['id']='other';assert client.get(URL+'/history',params={'cursor':data['next_cursor']}).status_code==422
    actor['tenant_id']='other';assert client.get('/sku-attributes/history/'+first['id']).status_code==404

def test_read_query_omits_finance_no_writes(app):
    client,engine,actor=app;actor['roles']=['finance'];sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:client.get('/sku-attributes/sku/attributes');client.get(URL)
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert 'skus.cost' not in ' '.join(sql).lower() and 'skus.price' not in ' '.join(sql).lower()
    assert not any(s.lstrip().upper().startswith(('UPDATE','INSERT','DELETE')) for s in sql)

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


def test_immutable_history_hash_and_binding_checks(app):
    client,engine,_=app;payload=body();saved=client.put(URL,json=payload).json()
    with Session(engine) as db:
        entry=db.get(SKUAttributeHistory,saved['id']);entry.previous_hash='forged'
        with pytest.raises(ValueError):db.flush()
        db.rollback();db.delete(db.get(SKUAttributeHistory,saved['id']))
        with pytest.raises(ValueError):db.flush()
    with engine.begin() as conn:conn.execute(update(SKUAttribute).values(value='Несохранённое изменение'))
    assert client.put(URL,json=body(version=1)).status_code==409
    with engine.begin() as conn:conn.execute(update(SKUAttributeHistory).values(fingerprint='0'*64))
    assert client.get('/sku-attributes/history/'+saved['id']).status_code==409
    assert client.put(URL,json=payload).status_code==409


def test_history_metadata_sql_never_selects_snapshots_and_exact_cap(app):
    client,engine,_=app;saved=client.put(URL,json=body()).json();sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:data=client.get(URL+'/history').json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert data['items'][0]['integrity_checked'] is False
    statements=' '.join(sql).lower()
    assert all(field not in statements for field in ('sku_attribute_history.snapshot','sku_attribute_history.request_hash','sku_attribute_history.fingerprint','sku_attribute_history.previous_hash'))
    with engine.begin() as conn:conn.execute(update(SKUAttributeHistory).values(snapshot={'PRIVATE_OVERSIZE':'x'*100000}))
    sql=[];event.listen(engine,'before_cursor_execute',observe)
    try:response=client.get('/sku-attributes/history/'+saved['id'])
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert response.status_code==409 and 'PRIVATE_OVERSIZE' not in response.text
    assert 'CASE WHEN' in ' '.join(sql) and 'sku_attribute_history.snapshot' in ' '.join(sql)
    assert client.get(URL+'/history').status_code==200


@pytest.mark.parametrize('field,value',[('value','x'*100000),('source_ref','x'*100000)],ids=['oversize_value','oversize_reference'])
def test_corrupt_current_json_or_reference_sql_cap_before_transfer(app,field,value):
    client,engine,_=app;client.put(URL,json=body())
    with engine.begin() as conn:conn.execute(update(SKUAttribute).values(**{field:value}))
    assert client.get(URL).status_code==409
    assert client.get('/sku-attributes/sku/attributes').status_code==409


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
