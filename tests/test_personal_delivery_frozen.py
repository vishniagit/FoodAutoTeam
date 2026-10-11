"""Frozen v58 proposal equivalence/guards, isolated SQLite and native PG."""
from datetime import datetime,timezone
import os
from uuid import uuid4
import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import MetaData,create_engine,inspect,text,insert,update,delete
from sqlalchemy.exc import DatabaseError
from apps.api.personal_delivery_models import PersonalDeliveryPolicy as Policy,PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from apps.api.services.personal_delivery import digest
from scripts.migration_templates import personal_delivery_frozen as frozen

@pytest.fixture(params=['sqlite','postgresql'])
def engine(request,tmp_path):
    admin=None;schema=None
    if request.param=='sqlite':engine=create_engine('sqlite:///'+str(tmp_path/'personal.db'))
    else:
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Owned PostgreSQL session unavailable')
        schema='personal_frozen_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text('CREATE SCHEMA '+schema))
        engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    try:
        with engine.begin() as connection:frozen.upgrade(connection)
        yield engine
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('personal_frozen_') and len(schema)==len('personal_frozen_')+32
            with admin.begin() as connection:connection.execute(text('DROP SCHEMA '+schema+' CASCADE'))
            admin.dispose()

def mapping_metadata():
    metadata=MetaData()
    for model in (Policy,Delivery,Event):model.__table__.to_metadata(metadata)
    return metadata

def row(model):
    at=datetime.now(timezone.utc);common={'id':'synthetic','tenant_id':'tenant','employee_id':'employee'}
    if model is Policy:return {**common,'subject_hash':'a'*64,'version':1,'enabled':False,'trusted_roles':['buyer'],'kinds':['task.overdue'],'timezone':'UTC','quiet_start':None,'quiet_end':None,'delay_minutes':0,'include_unassigned':False,'created_at':at,'updated_at':at}
    if model is Delivery:return {**common,'policy_id':'policy','policy_version':1,'notification_id':'notice','task_id':'task','source_hash':'a'*64,'source_financial':False,'source_notification_at':at,'task_version':1,'state':'pending','version':1,'available_at':at,'created_at':at,'updated_at':at}
    snapshot={'financial':False,'state':'pending','source_hash':'a'*64}
    return {**common,'policy_id':'policy','policy_version':1,'delivery_id':'delivery','action':'queued','financial':False,'idempotency_key':str(uuid4()),'request_hash':'b'*64,'snapshot':snapshot,'snapshot_hash':digest(snapshot),'created_at':at}

def test_frozen_final_three_tables_equivalent_empty_roundtrip(engine):
    assert set(inspect(engine).get_table_names())==set(frozen.TABLES)
    with engine.begin() as connection:
        assert compare_metadata(MigrationContext.configure(connection),mapping_metadata())==[]
        frozen.downgrade(connection);frozen.upgrade(connection)
        assert compare_metadata(MigrationContext.configure(connection),mapping_metadata())==[]

@pytest.mark.parametrize('model',[Policy,Delivery,Event])
def test_populated_any_table_prevents_downgrade_before_ddl(engine,model):
    with engine.begin() as connection:connection.execute(insert(model).values(**row(model)))
    with engine.begin() as connection:
        with pytest.raises(RuntimeError,match='prevent downgrade'):frozen.downgrade(connection)
    assert set(inspect(engine).get_table_names())==set(frozen.TABLES)

@pytest.mark.parametrize('snapshot',[{'financial':True},{'financial':'false'},{},{'financial':False,'oversized':'x'*16384}])
def test_snapshot_classification_and_bytes_guard_before_insert(engine,snapshot):
    values={**row(Event),'snapshot':snapshot,'snapshot_hash':digest(snapshot)}
    with engine.connect() as connection:
        with pytest.raises(DatabaseError):connection.execute(insert(Event).values(**values))
        connection.rollback()

def test_snapshot_sql_update_delete_rejected(engine):
    with engine.begin() as connection:connection.execute(insert(Event).values(**row(Event)))
    for statement in (update(Event).values(financial=True),delete(Event)):
        with engine.connect() as connection:
            with pytest.raises(DatabaseError):connection.execute(statement)
            connection.rollback()
