"""Actual v60 head: disposable SQLite/native schemas only, no live migration."""
from tests.historical_operating_schema import POST_V60_TABLES, post_v60_object, historical_table
import os
from datetime import datetime,timezone
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from sqlalchemy import create_engine,inspect,text,MetaData,UniqueConstraint
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base,SKU
from apps.api.access_policy_models import AccessPolicy as Policy,AccessPolicyEvidence as Evidence
from apps.api.services import access_policy as pure
from tests.test_access_policy_preparation import config

HEAD='c960258aebe0';PARENT='c9591479dad0';TABLES=(Policy,Evidence)
def full_metadata():
    metadata=MetaData()
    for table in (*Base.metadata.sorted_tables,Policy.__table__,Evidence.__table__):
        if table.name not in POST_V60_TABLES and table.name not in metadata.tables:table.to_metadata(metadata)
    return metadata
@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Native TEST_DATABASE_URL not configured')
        schema='access_head_test_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    else:engine=create_engine('sqlite:///'+str(tmp_path/'actual-head.db'))
    settings=Config('alembic.ini')
    try:
        with engine.begin() as connection:
            settings.attributes['connection']=connection;command.upgrade(settings,PARENT)
            connection.execute(historical_table(connection, SKU).insert().values(id='parent-sku',tenant_id='tenant',code='PARENT',name='Preserved actual parent',category='Operational',brand='Registered brand',price=12.34,cost=5.67,stock=11,version=7))
            command.upgrade(settings,HEAD)
        yield engine,settings
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('access_head_test_') and len(schema)==len('access_head_test_')+32
            with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()
def preserve(connection):
    row=connection.execute(text("SELECT code,name,brand,stock,version FROM skus WHERE id='parent-sku'")).one()
    assert tuple(row)==('PARENT','Preserved actual parent','Registered brand',11,7)
def insert(connection,model):
    at=datetime(2026,10,6,tzinfo=timezone.utc)
    value={'id':'fixture','tenant_id':'tenant','subject_hash':'a'*64,'version':1,'created_at':at}
    if model is Policy:value.update(configuration=config(),configuration_hash=pure.digest(config()),identity_source={'kind':'manual_verified_subject'},source_ref='Manual register',source_note='Synthetic schema fixture',head_hash='b'*64,updated_at=at)
    else:value.update(policy_id='policy',idempotency_key=str(uuid4()),request_hash='b'*64,previous_hash=None,fingerprint='c'*64,actor_hash='d'*64,snapshot={'fixture':'DDL presence only, no corporate assertion'})
    connection.execute(model.__table__.insert().values(**value))

def test_actual_head_zero_drift_parent_preserved_empty_roundtrip(migrated):
    engine,settings=migrated
    with engine.begin() as connection:
        preserve(connection)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':lambda obj,name,kind,*_:not post_v60_object(obj,name,kind)}),full_metadata())==[]
        for model in TABLES:
            table=model.__table__;name=table.name
            assert {col['name'] for col in inspect(connection).get_columns(name)}==set(table.columns.keys())
            assert {index['name'] for index in inspect(connection).get_indexes(name) if not index.get('duplicates_constraint')}=={index.name for index in table.indexes}
            assert {(constraint['name'],tuple(constraint['column_names'])) for constraint in inspect(connection).get_unique_constraints(name)}=={(constraint.name,tuple(column.name for column in constraint.columns)) for constraint in table.constraints if isinstance(constraint,UniqueConstraint)}
        settings.attributes['connection']=connection;command.downgrade(settings,PARENT)
        assert not {model.__tablename__ for model in TABLES}&set(inspect(connection).get_table_names())
        preserve(connection);command.upgrade(settings,HEAD)
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True,'include_object':lambda obj,name,kind,*_:not post_v60_object(obj,name,kind)}),full_metadata())==[]
        preserve(connection)

@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_actual_sql_guards_roll_back_whole_transaction(migrated,verb):
    engine,_=migrated
    with engine.begin() as connection:insert(connection,Evidence)
    with pytest.raises(DatabaseError):
        with engine.begin() as connection:
            insert(connection,Policy)
            connection.execute(text('UPDATE access_policy_evidence SET version=version' if verb=='UPDATE' else 'DELETE FROM access_policy_evidence'))
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT COUNT(*) FROM access_policies'))==0
        assert connection.scalar(text('SELECT COUNT(*) FROM access_policy_evidence'))==1
        preserve(connection)

@pytest.mark.parametrize('model',TABLES)
def test_actual_populated_downgrade_refuses_before_any_ddl(migrated,model):
    engine,settings=migrated
    with engine.begin() as connection:insert(connection,model)
    with pytest.raises(RuntimeError,match='Cannot drop saved access policies'):
        with engine.begin() as connection:settings.attributes['connection']=connection;command.downgrade(settings,PARENT)
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert {model.__tablename__ for model in TABLES}<=set(inspect(connection).get_table_names())
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {model.__tablename__}'))==1
        preserve(connection)
