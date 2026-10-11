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
def save(client,supplier='s1',payload=None):
    result=client.put('/supplier-sku-conditions/pair/sku/'+supplier,json=payload or body());assert result.status_code==200,result.text;return result.json()
def exact(client,result):return client.get('/supplier-sku-conditions/bindings/'+result['binding_id']).json()

def test_independent_metadata_exact_unknown_vs_zero_no_supplier_defaults_or_finance(app):
    client,engine,_=app;assert set(condition_metadata().tables)=={'supplier_sku_conditions','supplier_sku_condition_history'}
    initial=client.get('/supplier-sku-conditions/pair/sku/s1').json();assert initial['binding'] is None and not initial['supplier_defaults_used'] and 'moq' not in initial['supplier']
    result=save(client);current=exact(client,result);assert current['lead_days'] is None and current['moq'] is None and current['pack_units'] is None
    second=save(client,payload=body(version=1,lead_days=0));assert exact(client,second)['lead_days']==0
    assert not any(key in str(second) for key in ('unit_price','cost','PRIVATE CONTRACT','Private pricing notes'))
    with Session(engine) as db:assert db.get(Supplier,'s1').moq==777 and db.get(Supplier,'s1').version==1 and db.get(SKU,'sku').version==1

@pytest.mark.parametrize('role',['head','admin','buyer','product_manager','logistician','finance','analyst','designer','viewer','marketplace_manager'])
def test_exact_role_permissions_read_write_matrix(app,role):
    client,_,actor=app;actor['roles']=[role];rights=security.permissions(actor)
    read='catalog.read' in rights and bool(rights&{'suppliers.read','procurement.read'})
    write=read and 'suppliers.write' in rights and role in ('head','admin','buyer')
    assert client.get('/supplier-sku-conditions/pair/sku/s1').status_code==(200 if read else 403)
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json=body()).status_code==(200 if write else 403)

@pytest.mark.parametrize('change',[{'moq':True},{'pack_units':0},{'lead_days':-1},{'supplier_version':False},{'version':True},{'source_ref':'https://host/?token=SECRET'},{'reference_id':'quote'},{'reference_kind':'quote','reference_id':'quote','reference_hash':'a'*64,'reference_version':1}])
def test_strict_input_rejections_leave_no_condition_or_history(app,change):
    client,engine,_=app;assert client.put('/supplier-sku-conditions/pair/sku/s1',json=body(**change)).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Binding))==0

def test_parent_and_binding_cas_uuid_replay_frozen_after_source_change(app):
    client,engine,_=app;payload=body();first=save(client,payload=payload)
    replay=save(client,payload=payload);assert replay['unchanged'] and replay['id']==first['id']
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json={**payload,'moq':1}).status_code==409
    with engine.begin() as connection:connection.execute(update(SKU).where(SKU.id=='sku').values(version=2))
    replay=save(client,payload=payload);assert replay['snapshot']==first['snapshot'] and not replay['source_current']
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json=body(version=1)).status_code==409
    assert client.get('/supplier-sku-conditions/pair/foreign/s1').status_code==404
    assert client.get('/supplier-sku-conditions/pair/sku/f1').status_code==404

def test_explicit_primary_replacement_old_version_and_atomic_two_histories(app):
    client,engine,_=app;first=save(client)
    assert client.put('/supplier-sku-conditions/pair/sku/s2',json=body()).status_code==409
    assert client.put('/supplier-sku-conditions/pair/sku/s2',json=body(replace_primary={'binding_id':first['binding_id'],'version':2})).status_code==409
    payload=body(replace_primary={'binding_id':first['binding_id'],'version':1});second=save(client,'s2',payload)
    assert exact(client,first)['assignment']=='reserve' and exact(client,first)['version']==2
    assert exact(client,second)['assignment']=='primary';assert second['snapshot']['replaced_history_id']
    replay=save(client,'s2',payload);assert replay['id']==second['id'] and replay['unchanged']
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(History))==3 and db.scalar(select(func.count()).select_from(Binding).where(Binding.assignment=='primary',Binding.state=='active'))==1

def test_second_history_failure_rolls_back_old_primary_demotion(app,monkeypatch):
    client,engine,_=app;first=save(client);real=service.append
    def reject(db,user,row,action,*args,**kwargs):
        if action=='conditions' and row.supplier_id=='s2':raise RuntimeError('Injected target failure')
        return real(db,user,row,action,*args,**kwargs)
    monkeypatch.setattr(service,'append',reject)
    with pytest.raises(RuntimeError):client.put('/supplier-sku-conditions/pair/sku/s2',json=body(replace_primary={'binding_id':first['binding_id'],'version':1}))
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(History))==1 and db.get(Binding,first['binding_id']).assignment=='primary' and db.get(Binding,first['binding_id']).version==1

def test_contract_quote_reference_exact_tenant_pair_and_no_commercial_projection(app):
    client,engine,_=app
    quote=client.get('/supplier-sku-conditions/reference/quote/quote?sku_id=sku&supplier_id=s1').json();assert quote['version'] is None
    first=save(client,payload=body(reference_kind='quote',reference_id='quote',reference_hash=quote['source_hash']));assert not first['legal_approval']
    assert client.get('/supplier-sku-conditions/reference/quote/quote?sku_id=sku&supplier_id=s2').status_code==422
    contract=client.get('/supplier-sku-conditions/reference/contract/contract?sku_id=sku&supplier_id=s1').json();assert contract['version']==1 and 'terms' not in contract
    with engine.begin() as connection:connection.execute(update(SupplierContract).where(SupplierContract.id=='contract').values(version=2))
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json=body(version=1,reference_kind='contract',reference_id='contract',reference_version=1,reference_hash=contract['source_hash'])).status_code==409

def test_future_effective_and_blocked_archived_rejections(app):
    client,engine,_=app
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json=body(effective_on='2026-10-07')).status_code==422
    with engine.begin() as connection:connection.execute(update(Supplier).where(Supplier.id=='s1').values(status='blocked'))
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json=body()).status_code==422
    with engine.begin() as connection:connection.execute(update(SKU).where(SKU.id=='sku').values(status='archived'))
    assert client.put('/supplier-sku-conditions/pair/sku/s2',json=body()).status_code==422

def test_metadata_sql_excludes_conditions_refs_snapshots_and_bounded_history(app):
    client,engine,_=app;result=save(client)
    for version in range(1,27):save(client,payload=body(version=version,lead_days=version))
    sql=[]
    def observe(_conn,_cur,statement,_p,_ctx,_many):sql.append(statement.lower())
    event.listen(engine,'before_cursor_execute',observe)
    try:
        page=client.get('/supplier-sku-conditions?limit=25').json()
        with Session(engine) as db:
            stored=db.execute(select(Binding.created_at)).scalar_one()
        assert service.utc(stored)<=service.utc(datetime.fromisoformat(page['as_of'])), {'created_at':str(stored),'as_of':page['as_of']}
        assert len(page['items'])==1, {'page':page,'stored_created_at':str(stored),'service_clock':service.now().isoformat(),'page_clock':paged_lists.now().isoformat()}
        queries=[query for query in sql if query.startswith('select')];assert all('conditions.conditions' not in query and 'source_ref' not in query for query in queries)
        sql.clear();history=client.get('/supplier-sku-conditions/bindings/'+result['binding_id']+'/history?limit=25').json();assert len(history['items'])==25 and history['has_more']
        query=next(query for query in sql if 'from supplier_sku_condition_history' in query);assert 'snapshot' not in query and 'actor_hash' not in query and 'fingerprint' not in query
        last=client.get('/supplier-sku-conditions/bindings/'+result['binding_id']+'/history',params={'limit':25,'cursor':history['next_cursor']}).json();assert len(last['items'])==2 and not last['has_more']
    finally:event.remove(engine,'before_cursor_execute',observe)

def test_corrupt_oversized_replay_is_sql_capped_and_cannot_claim_success(app):
    client,engine,_=app;payload=body();result=save(client,payload=payload)
    with engine.begin() as connection:connection.execute(text("UPDATE supplier_sku_condition_history SET snapshot=:value WHERE id=:id"),{'id':result['id'],'value':'{"bad":"'+'x'*20000+'"}'})
    assert client.put('/supplier-sku-conditions/pair/sku/s1',json=payload).status_code==409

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

def test_database_primary_constraint_and_missing_history_predecessor_rejected(app):
    from sqlalchemy.exc import IntegrityError
    client,engine,_=app;first=save(client);second=save(client,'s2',body(assignment='reserve'))
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:connection.execute(update(Binding).where(Binding.id==second['binding_id']).values(assignment='primary'))
    updated=save(client,payload=body(version=1,moq=10))
    with engine.begin() as connection:connection.execute(text('DELETE FROM supplier_sku_condition_history WHERE id=:id'),{'id':first['id']})
    assert client.get('/supplier-sku-conditions/history/'+updated['id']).status_code==409
