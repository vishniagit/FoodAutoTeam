"""Actual58 isolated revision proof; no current/live database migrations."""
from tests.historical_operating_schema import post_v60_object
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine,inspect,text,insert,update,delete
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base
from apps.api.personal_delivery_models import PersonalDeliveryBase,PersonalDeliveryPolicy as Policy,PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from tests.test_personal_delivery_frozen import row

HEAD='c9580368c9c0'
PARENT='c957f267b8b0'
TABLES={'personal_delivery_policies','personal_deliveries','personal_delivery_events'}
FUTURE_TABLES={'automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}

def historical_object(obj,name,type_,reflected,compare_to):
    if post_v60_object(obj,name,type_):return False
    table_name=name if type_=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table_name not in FUTURE_TABLES

@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='sqlite':engine=create_engine('sqlite:///'+str(tmp_path/'actual58.db'))
    else:
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Owned PostgreSQL session unavailable')
        schema='personal_actual_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text('CREATE SCHEMA '+schema))
        engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    config=Config('alembic.ini')
    try:
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.upgrade(config,PARENT)
            assert not TABLES&set(inspect(connection).get_table_names())
            command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('personal_actual_') and len(schema)==len('personal_actual_')+32
            with admin.begin() as connection:connection.execute(text('DROP SCHEMA '+schema+' CASCADE'))
            admin.dispose()

def test_actual58_zero_full_drift_empty_downgrade_reupgrade(migrated):
    engine,config=migrated
    assert PersonalDeliveryBase is Base
    with engine.begin() as connection:
        context=MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical_object})
        assert compare_metadata(context,Base.metadata)==[]
        for model in (Policy,Delivery,Event):
            assert {column['name'] for column in inspect(connection).get_columns(model.__tablename__)}==set(model.__table__.columns.keys())
            assert {index['name'] for index in inspect(connection).get_indexes(model.__tablename__) if not index.get('duplicates_constraint')}=={index.name for index in model.__table__.indexes}
        config.attributes['connection']=connection;command.downgrade(config,PARENT)
        assert not TABLES&set(inspect(connection).get_table_names())
        command.upgrade(config,HEAD)
        assert compare_metadata(context,Base.metadata)==[]

@pytest.mark.parametrize('model',[Policy,Delivery,Event])
def test_actual58_each_populated_table_blocks_drop_and_keeps_head(migrated,model):
    engine,config=migrated
    with engine.begin() as connection:connection.execute(insert(model).values(**row(model)))
    with engine.connect() as connection:
        config.attributes['connection']=connection
        with pytest.raises(RuntimeError,match='prevent downgrade'):command.downgrade(config,PARENT)
        connection.rollback()
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert TABLES<=set(inspect(connection).get_table_names())

def test_actual58_event_sql_guards_classification_and_byte_cap(migrated):
    engine,_=migrated
    with engine.begin() as connection:connection.execute(insert(Event).values(**row(Event)))
    for statement in (update(Event).values(financial=True),delete(Event),insert(Event).values(**{**row(Event),'id':'bad-classification','snapshot':{'financial':True}}),insert(Event).values(**{**row(Event),'id':'oversized','snapshot':{'financial':False,'payload':'x'*16384}})):
        with engine.connect() as connection:
            with pytest.raises(DatabaseError):connection.execute(statement)
            connection.rollback()
