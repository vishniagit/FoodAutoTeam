from datetime import datetime,timezone,timedelta
from uuid import uuid4
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,event,select,func,update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import SKU,Base
from apps.api.core_field_provenance_models import CoreFieldBase,CoreFieldProvenance as Binding,CoreFieldHistory as History
from apps.api.services import core_field_provenance as service
from apps.api.domains import core_field_provenance as domain,paged_lists

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
URL='/core-field-provenance/sku/fields/name'

def request(client,url=URL,**kwargs):
    current=client.get(url).json()
    return {'version':current['binding']['version'],'sku_version':current['sku_version'],'field_value_hash':current['field_value_hash'],
        'owner_role':'buyer','source_system':'manual','source_ref':'Реестр 12','effective_on':'2026-10-05','idempotency_key':str(uuid4()),**kwargs}

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT+timedelta(seconds=1))
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);SKU.__table__.create(engine);CoreFieldBase.metadata.create_all(engine)
    actor={'id':'head','tenant_id':'one','roles':['head'],'demo':True}
    with Session(engine) as db:
        for identity,tenant in [('sku','one'),('foreign','other')]:
            db.add(SKU(id=identity,tenant_id=tenant,code='ST001',name='Actual product',category='other',brand='',ean=None,channels=['WB'],version=1,stock=5,price=100,cost=77,updated_at=AT-timedelta(days=1)))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:actor
    with TestClient(app) as client:yield client,engine,actor
    engine.dispose()

def test_independent_finite_fields_missing_owner_source_and_actual_values(app):
    client,_,_=app;assert CoreFieldBase is Base
    rows=client.get('/core-field-provenance/sku/fields').json()['items'];assert len(rows)==6
    assert set(row['field_key'] for row in rows)=={'code','name','category','brand','ean','channels'}
    assert all(row['binding']['owner_role'] is None and row['binding']['source_system'] is None for row in rows)
    data={row['field_key']:row for row in rows};assert data['ean']['actual_value'] is None and data['ean']['field_state']=='missing'
    assert data['brand']['actual_value']=='' and data['brand']['field_state']=='missing'
    assert data['channels']['actual_value']==['WB']
    assert client.get('/core-field-provenance/sku/fields/cost').status_code==404
    assert client.get('/core-field-provenance/foreign/fields/name').status_code==404

def test_capture_actual_not_shadow_preserve_parent_and_replay_staleness(app):
    client,engine,_=app;body=request(client)
    with Session(engine) as db:stamp=db.get(SKU,'sku').updated_at
    saved=client.put(URL,json=body).json();assert saved['captured_value']=='Actual product' and saved['source_current'] and saved['immutable'] and saved['owner_assignment']
    with Session(engine) as db:
        sku=db.get(SKU,'sku');assert sku.version==1 and sku.updated_at==stamp and sku.cost==77 and sku.stock==5
        sku.version=2;sku.brand='New brand';db.commit()
    replay=client.put(URL,json=body).json();assert replay['id']==saved['id'] and replay['unchanged'] and replay['field_current'] and not replay['parent_current'] and not replay['source_current']
    with Session(engine) as db:sku=db.get(SKU,'sku');sku.name='Current new name';sku.version=3;db.commit()
    replay=client.put(URL,json=body).json();assert replay['captured_value']=='Actual product' and not replay['field_current']
    assert client.put(URL,json={**body,'source_ref':'Other register'}).status_code==409
    assert client.put(URL,json={**request(client),'value':'Shadow field'}).status_code==422

@pytest.mark.parametrize('role',['head','admin','product_manager','buyer','logistician','designer','finance','marketplace_manager','analyst','viewer'])
def test_manager_assigns_owner_member_updates_only_own_source(app,role):
    client,_,actor=app;initial=request(client);client.put(URL,json=initial)
    actor['roles']=[role];actor['id']=role;body=request(client)
    response=client.put(URL,json=body);assert response.status_code==(200 if role in {'head','admin','buyer'} else 403)
    body=request(client,owner_role='designer');assert client.put(URL,json=body).status_code==(200 if role in {'head','admin'} else 403)

def test_head_assignment_requires_teamwrite_and_replay_rechecks_assignment_right(app,monkeypatch):
    client,_,_=app;body=request(client);client.put(URL,json=body)
    original=service.permissions;monkeypatch.setattr(service,'permissions',lambda user:original(user)-{'team.write'})
    assert client.put(URL,json=body).status_code==403
    assert client.put(URL,json=request(client,owner_role=None)).status_code==403
    assert client.put(URL,json=request(client,owner_role='buyer',source_ref='Updated source')).status_code==200

def test_initial_owner_missing_specialist_cannot_self_assign(app):
    client,_,actor=app;actor['roles']=['buyer']
    assert client.put(URL,json=request(client)).status_code==403

@pytest.mark.parametrize('changes',[{'version':True},{'sku_version':1.0},{'field_value_hash':'bad'},{'source_system':'automatic_erp'},
    {'source_ref':'https://host/?token=secret'},{'source_ref':'Bearer credential'},{'owner_role':'viewer'},{'effective_on':'2026-10-07'},
    {'source_system':None},{'source_ref':None},{'owner_role':'invented'},{'idempotency_key':'invalid'}])
def test_invalid_source_or_cas_types_no_partial_write(app,changes):
    client,engine,_=app;assert client.put(URL,json=request(client,**changes)).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(History))==0 and db.get(SKU,'sku').version==1

def test_unknown_source_and_missing_actual_value_are_not_complete_field(app):
    client,_,_=app;url='/core-field-provenance/sku/fields/ean'
    saved=client.put(url,json=request(client,url,owner_role=None,source_system=None,source_ref=None,effective_on=None)).json()
    assert saved['captured_value'] is None and saved['captured_field_state']=='missing' and saved['owner_role'] is None and saved['source_system'] is None and not saved['externally_verified']
    current=client.get(url).json();assert current['field_state']=='missing' and current['binding']['configured']

def test_true_metadata_projection_and_bounded_exact_cap(app):
    client,engine,_=app;first=client.put(URL,json=request(client)).json()
    for _ in range(26):client.put(URL,json=request(client))
    sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:data=client.get(URL+'/history').json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(data['items'])==25 and data['has_more'] and data['items'][0]['integrity_checked'] is False
    assert all(field not in ' '.join(sql) for field in ('core_field_history.snapshot','core_field_history.request_hash','core_field_history.previous_hash','core_field_history.fingerprint'))
    assert len(client.get(URL+'/history',params={'cursor':data['next_cursor']}).json()['items'])==2
    with engine.begin() as conn:conn.execute(update(History).where(History.id==first['id']).values(snapshot={'PRIVATE_SOURCE':'x'*100000}))
    assert client.get('/core-field-provenance/history/'+first['id']).status_code==409
    assert client.get(URL+'/history').status_code==200

@pytest.mark.parametrize('field,value',[('channels',['WB','invalid']),('channels',{'PRIVATE':'x'*100000}),('name','x'*100000)],ids=['unknown_channel','giant_channel_json','giant_name'])
def test_corrupt_actual_sql_caps_unknown_not_fake_field(app,field,value):
    client,engine,_=app
    with engine.begin() as conn:conn.execute(update(SKU).where(SKU.id=='sku').values(**{field:value}))
    data=client.get('/core-field-provenance/sku/fields/'+field).json()
    assert data['actual_value'] is None and data['field_value_hash'] is None and data['field_state']=='unavailable'
    assert data['missing_reason']=='invalid_or_oversized_core_source'

def test_replay_owner_revocation_history_other_tenant_and_no_financial_sql(app):
    client,engine,actor=app;body=request(client);saved=client.put(URL,json=body).json();sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:client.get('/core-field-provenance/sku/fields');client.get('/core-field-provenance/history/'+saved['id'])
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert all(not q.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in sql)
    assert all(field not in ' '.join(sql).lower() for field in ('skus.price','skus.cost','skus.stock'))
    actor['roles']=['viewer'];assert client.put(URL,json=body).status_code==403
    actor['tenant_id']='other';assert client.get('/core-field-provenance/history/'+saved['id']).status_code==404

def test_history_failure_rolls_back_binding_and_parent(app,monkeypatch):
    client,engine,_=app;body=request(client)
    def fail(*_):raise HTTPException(409,'Injected history failure')
    monkeypatch.setattr(service,'hash_payload',fail);assert client.put(URL,json=body).status_code==409
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Binding))==0 and db.get(SKU,'sku').version==1


def test_hash_mismatch_and_corrupt_captured_shadow_rejected(app):
    client,engine,_=app
    assert client.put(URL,json=request(client,field_value_hash='0'*64)).status_code==409
    client.put(URL,json=request(client))
    with engine.begin() as conn:conn.execute(update(Binding).values(captured_value={'cost':999}))
    response=client.get(URL);assert response.status_code==409 and 'cost' not in response.text


def test_actual_sqlite_source_lease_before_reads(tmp_path,monkeypatch):
    import sqlite3
    engine=create_engine('sqlite:///'+str(tmp_path/'core.db'));SKU.__table__.create(engine);CoreFieldBase.metadata.create_all(engine)
    user={'id':'head','tenant_id':'one','roles':['head']};monkeypatch.setattr(service,'now',lambda:AT)
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='one',code='x',name='Actual',category='other',brand='',channels=[],stock=0,price=1,cost=1));db.commit()
        current=service.current(db,user,'sku','name')
    body=service.Input(version=0,sku_version=1,field_value_hash=current['field_value_hash'],owner_role='buyer',source_system='manual',source_ref='Source12',effective_on='2026-10-05',idempotency_key=str(uuid4()))
    real=service.actual;attempts=[]
    def guarded(*args):
        with sqlite3.connect(tmp_path/'core.db',timeout=0) as writer:
            with pytest.raises(sqlite3.OperationalError,match='locked'):writer.execute("UPDATE skus SET name='competing' WHERE id='sku'")
        attempts.append(True);return real(*args)
    monkeypatch.setattr(service,'actual',guarded)
    try:
        with Session(engine) as db:record=service.save(db,user,'sku','name',body);db.commit()
        assert attempts and record['captured_value']=='Actual'
        with engine.begin() as conn:conn.execute(update(SKU).values(name='after_commit'))
    finally:engine.dispose()


@pytest.mark.parametrize('populated',[False,True])
def test_draft_template_sql_guards_metadata_and_downgrade(populated,monkeypatch):
    from importlib.util import spec_from_file_location,module_from_spec
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.autogenerate import compare_metadata
    from sqlalchemy import inspect,text
    from sqlalchemy.exc import DatabaseError
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/core_field_provenance.py'
    spec=spec_from_file_location('core_field_template',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://');SKU.__table__.create(engine);monkeypatch.setattr(service,'now',lambda:AT)
    try:
        with engine.begin() as connection:
            context=MigrationContext.configure(connection,opts={'include_object':lambda _obj,name,_kind,_reflected,_compare:name!='skus'})
            with Operations.context(context):module.upgrade()
            from sqlalchemy import MetaData
            expected=MetaData()
            for model in (Binding,History):model.__table__.to_metadata(expected)
            assert compare_metadata(context,expected)==[]
        if populated:
            user={'id':'head','tenant_id':'one','roles':['head']}
            with Session(engine) as db:
                db.add(SKU(id='sku',tenant_id='one',code='x',name='Actual',category='other',brand='',channels=[],stock=0,price=1,cost=1));db.commit()
                source=service.actual(db,user,'sku','name')
                body=service.Input(version=0,sku_version=1,field_value_hash=source['field_value_hash'],owner_role=None,source_system=None,source_ref=None,effective_on=None,idempotency_key=str(uuid4()))
                service.save(db,user,'sku','name',body);db.commit()
            for statement in ('UPDATE core_field_history SET fingerprint=fingerprint','DELETE FROM core_field_history'):
                with engine.begin() as connection:
                    with pytest.raises(DatabaseError):connection.execute(text(statement))
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):
                    with pytest.raises(RuntimeError):module.downgrade()
            assert inspect(engine).has_table('core_field_history')
        else:
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):module.downgrade()
            assert not inspect(engine).has_table('core_field_provenance')
    finally:engine.dispose()
