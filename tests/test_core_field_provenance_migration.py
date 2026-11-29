"""Actual additive schema/SQL guard proof on isolated SQLite and PostgreSQL."""
from tests.historical_operating_schema import post_v60_object
from datetime import datetime,date,timezone
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,inspect,text,UniqueConstraint
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base
from apps.api.core_field_provenance_models import CoreFieldProvenance as Attribute,CoreFieldHistory as History

HEAD='c950eb904140'
PARENT='c949da8f4030'
TABLES=(Attribute,History)

def historical_metadata(obj,name,kind,*_):
    if post_v60_object(obj,name,kind):return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}

@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL not configured')
        schema='core_migration_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config=Config('alembic.ini')
    try:
        with engine.begin() as connection:config.attributes['connection']=connection;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('core_migration_') and len(schema)==len('core_migration_')+32
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()

def insert(connection,model,identity='proof',key='name',request_key='request'):
    common={'id':identity,'tenant_id':'tenant','sku_id':'sku','field_key':key,'version':1,'sku_version':1,
        'owner_role':None,'source_system':None,'field_value_hash':'c'*64,'effective_on':date(2026,10,1),'created_at':datetime.now(timezone.utc)}
    if model is Attribute:common.update(captured_value='Registered actual name',source_ref=None,updated_at=datetime.now(timezone.utc))
    else:common.update(idempotency_key=request_key,request_hash='a'*64,previous_hash=None,fingerprint='b'*64,snapshot={'captured_value':'Registered actual name'})
    connection.execute(model.__table__.insert().values(**common))

def test_actual_core_migration_metadata_shape_and_empty_roundtrip(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        for model in TABLES:
            assert {column['name'] for column in inspect(connection).get_columns(model.__tablename__)}==set(model.__table__.columns.keys())
            assert {index['name'] for index in inspect(connection).get_indexes(model.__tablename__) if not index.get('duplicates_constraint')}=={index.name for index in model.__table__.indexes}
            assert {(constraint['name'],tuple(constraint['column_names'])) for constraint in inspect(connection).get_unique_constraints(model.__tablename__)}=={
                (constraint.name,tuple(column.name for column in constraint.columns)) for constraint in model.__table__.constraints if isinstance(constraint,UniqueConstraint)}
        config.attributes['connection']=connection;command.downgrade(config,PARENT)
        assert not {model.__tablename__ for model in TABLES}&set(inspect(connection).get_table_names())
        command.upgrade(config,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]

@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_actual_core_field_sql_guard_atomic_transaction_rollback(migrated,verb):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,History)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            insert(connection,Attribute)
            connection.execute(text("UPDATE core_field_history SET source_system='forged'" if verb=='UPDATE' else 'DELETE FROM core_field_history'))
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT source_system FROM core_field_history')) is None
        assert connection.scalar(text('SELECT COUNT(*) FROM core_field_provenance'))==0

@pytest.mark.parametrize('model',TABLES)
def test_actual_core_field_populated_downgrade_refuses_all_data(migrated,model):
    engine,config=migrated
    with engine.begin() as connection:insert(connection,model)
    with pytest.raises(RuntimeError,match='Cannot downgrade'):
        with engine.begin() as connection:config.attributes['connection']=connection;command.downgrade(config,PARENT)
    with engine.connect() as connection:
        assert {model.__tablename__ for model in TABLES}<=set(inspect(connection).get_table_names())
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1
    if model is History:
        with pytest.raises(DatabaseError):
            with engine.begin() as connection:connection.execute(text('DELETE FROM core_field_history'))

@pytest.mark.parametrize('model',TABLES)
def test_actual_core_field_uniqueness_and_exact_request_dedup(migrated,model):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,model)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:insert(connection,model,'second')
    if model is History:
        with pytest.raises(DatabaseError):
            with engine.begin() as connection:insert(connection,model,'other-key','fragile_handling')
    with engine.connect() as connection:assert connection.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1


@pytest.mark.parametrize('kind',['annotation','core'])
def test_actual_native_parent_serialization_replay_and_failure_rollback(migrated,kind,monkeypatch):
    engine,_=migrated
    if engine.dialect.name!='postgresql':pytest.skip('Native independent PostgreSQL row-lock proof')
    from apps.api.database import migrate
    migrate(engine)
    from sqlalchemy.orm import Session
    from sqlalchemy import select,func,update
    from apps.api.models import SKU
    from apps.api.services import sku_attributes as annotation,core_field_provenance as core
    from apps.api.sku_attribute_models import SKUAttribute,SKUAttributeHistory
    service=annotation if kind=='annotation' else core
    current_model=SKUAttribute if kind=='annotation' else Attribute
    history_model=SKUAttributeHistory if kind=='annotation' else History
    user={'id':'synthetic-head','tenant_id':'tenant','roles':['head']}
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='tenant',code='Proof',name='Frozen actual name',category='other',stock=0,price=1,cost=1))
        db.commit()
        original=db.get(SKU,'sku');old_updated=original.updated_at
        if kind=='annotation':
            key='handling_note';body=service.Input(version=0,sku_version=1,value='Registered manual note',owner_role='logistician',source_kind='manual',source_ref='Synthetic register',effective_on=date.today(),idempotency_key=str(uuid4()))
        else:
            key='name';source=service.actual(db,user,'sku',key);body=service.Input(version=0,sku_version=1,field_value_hash=source['field_value_hash'],owner_role=None,source_system=None,source_ref=None,effective_on=None,idempotency_key=str(uuid4()))
        db.rollback()
    attempts=[];hook='owned_sku' if kind=='annotation' else 'actual';real=getattr(service,hook)
    def guarded(*args,**kwargs):
        # Annotation's first replay lookup reads nothing; only inspect after its explicit lock.
        if kind=='core' or len(args)>3 and args[3] is True:
            with engine.connect() as writer:
                writer.execute(text("SET lock_timeout='100ms'"))
                with pytest.raises(DatabaseError) as error:writer.execute(text("UPDATE skus SET name='competing',version=2 WHERE id='sku'"))
                assert error.value.orig.sqlstate=='55P03';writer.rollback();attempts.append(True)
        return real(*args,**kwargs)
    monkeypatch.setattr(service,hook,guarded)
    with Session(engine) as db:
        result=service.save(db,user,'sku',key,body);db.commit()
    monkeypatch.setattr(service,hook,real)
    assert attempts and not result['unchanged']
    with Session(engine) as db:
        actual=db.get(SKU,'sku');assert actual.name=='Frozen actual name' and actual.version==1 and actual.updated_at==old_updated
        db.execute(update(SKU).where(SKU.id=='sku').values(name='After commit',version=2));db.commit()
        replay=service.save(db,user,'sku',key,body);assert replay['unchanged'] and not replay['source_current'];db.rollback()
        # A new request failure after staged current+history must leave the original evidence intact.
        replacement=body.model_copy(update={'version':1,'sku_version':2,'idempotency_key':str(uuid4())})
        if kind=='core':replacement=replacement.model_copy(update={'field_value_hash':service.actual(db,user,'sku',key)['field_value_hash']})
        real_flush=db.flush
        def failed_flush(*args,**kwargs):
            if any(isinstance(row,history_model) for row in db.new):raise RuntimeError('synthetic evidence persistence failure')
            return real_flush(*args,**kwargs)
        monkeypatch.setattr(db,'flush',failed_flush)
        with pytest.raises(RuntimeError,match='synthetic evidence'):service.save(db,user,'sku',key,replacement)
        db.rollback();monkeypatch.setattr(db,'flush',real_flush)
        assert db.scalar(select(func.count()).select_from(history_model))==1
        assert db.scalar(select(current_model.version))==1
