"""Actual55 isolated upgrade/SQL guards/downgrade proof; no live database."""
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
from apps.api.finance_mapping_models import FinanceMappingBase,FinanceMappingPolicy as Policy,FinanceMappingConfiguration as Configuration,FinanceMappingDecision as Decision
from tests.test_finance_mapping_frozen import policy,evidence

HEAD='c955d0459690'
PARENT='c954cf348580'

def historical(obj,name,kind,*_):
    if post_v60_object(obj,name,kind):return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in {'buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}

@pytest.fixture(params=['sqlite','postgresql'])
def migrated(request,tmp_path):
    admin=None;schema=None
    if request.param=='sqlite':engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    else:
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Owned PostgreSQL session unavailable')
        schema='mapping_actual_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text('CREATE SCHEMA '+schema))
        engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    config=Config('alembic.ini')
    try:
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.upgrade(config,HEAD)
        yield engine,config
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as connection:connection.execute(text('DROP SCHEMA '+schema+' CASCADE'))
            admin.dispose()

def test_actual55_full_metadata_and_empty_roundtrip(migrated):
    engine,config=migrated
    assert FinanceMappingBase is Base
    with engine.begin() as connection:
        context=MigrationContext.configure(connection,opts={'compare_type':True,'include_object':historical})
        assert compare_metadata(context,Base.metadata)==[]
        config.attributes['connection']=connection;command.downgrade(config,PARENT);command.upgrade(config,HEAD)
        assert compare_metadata(context,Base.metadata)==[]

def test_actual55_populated_guard_and_immutable_journals(migrated):
    engine,config=migrated
    with engine.begin() as connection:
        connection.execute(insert(Policy).values(**policy()))
        connection.execute(insert(Configuration).values(**evidence(Configuration)))
        connection.execute(insert(Decision).values(**evidence(Decision)))
    for statement in (update(Policy).values(account='other',version=2),delete(Policy),update(Configuration).values(snapshot_hash='0'*64),delete(Decision)):
        with engine.connect() as connection:
            with pytest.raises(DatabaseError):connection.execute(statement)
            connection.rollback()
    with engine.connect() as connection:
        config.attributes['connection']=connection
        with pytest.raises(RuntimeError,match='prevent downgrade'):command.downgrade(config,PARENT)
        connection.rollback()
        assert connection.scalar(text('SELECT version_num FROM alembic_version'))==HEAD
        assert set(inspect(connection).get_table_names())>= {Policy.__tablename__,Configuration.__tablename__,Decision.__tablename__}
