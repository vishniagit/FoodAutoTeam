"""Isolated frozen proposal proof; no actual migration or live schema changes."""
from datetime import datetime,timezone
import os
from uuid import uuid4
import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine,inspect,text,insert,update,delete,MetaData
from sqlalchemy.exc import DatabaseError
from apps.api.finance_mapping_models import FinanceMappingPolicy as Policy,FinanceMappingConfiguration as Configuration,FinanceMappingDecision as Decision
from scripts.migration_templates import finance_mapping_frozen as frozen


def mapping_metadata():
    metadata=MetaData()
    for model in (Policy,Configuration,Decision):model.__table__.to_metadata(metadata)
    return metadata


@pytest.fixture(params=['sqlite','postgresql'])
def engine(request,tmp_path):
    admin=None;schema=None
    if request.param=='sqlite':engine=create_engine('sqlite:///'+str(tmp_path/'proposal.db'))
    else:
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('Owned PostgreSQL test session not configured')
        schema='mapping_frozen_'+uuid4().hex;admin=create_engine(url)
        with admin.begin() as connection:connection.execute(text('CREATE SCHEMA '+schema))
        engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    try:
        with engine.begin() as connection:frozen.upgrade(connection)
        yield engine
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as connection:connection.execute(text('DROP SCHEMA '+schema+' CASCADE'))
            admin.dispose()


def policy():
    at=datetime.now(timezone.utc)
    return dict(id='policy',tenant_id='tenant',channel='WB',account='manual',version=1,rules=[],source_note='Synthetic source',config_hash='a'*64,created_at=at,updated_at=at)


def evidence(model,identifier='fact',snapshot=None):
    values=dict(id=identifier,tenant_id='tenant',policy_id='policy',policy_version=1,idempotency_key=str(uuid4()),request_hash='b'*64,snapshot_hash='c'*64,snapshot=snapshot or {},actor_hash='d'*64,created_at=datetime.now(timezone.utc))
    if model is Decision:values.update(source_hash='e'*64,preview_hash='f'*64)
    return values


def test_frozen_schema_equivalent_empty_downgrade_and_repeat_upgrade(engine):
    assert set(inspect(engine).get_table_names())==set(frozen.TABLES)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection),mapping_metadata())==[]
    with engine.begin() as connection:frozen.downgrade(connection)
    assert inspect(engine).get_table_names()==[]
    with engine.begin() as connection:frozen.upgrade(connection)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection),mapping_metadata())==[]


def test_populated_policy_prevents_any_drop_and_scope_or_cas_mutation(engine):
    with engine.begin() as connection:connection.execute(insert(Policy).values(**policy()))
    with engine.begin() as connection:
        with pytest.raises(RuntimeError,match='prevent downgrade'):frozen.downgrade(connection)
    assert set(inspect(engine).get_table_names())==set(frozen.TABLES)
    for statement in (update(Policy).values(account='other',version=2),update(Policy).values(version=1),delete(Policy)):
        with engine.connect() as connection:
            with pytest.raises(DatabaseError):connection.execute(statement)
            connection.rollback()
    with engine.begin() as connection:connection.execute(update(Policy).values(version=2,source_note='Explicit new source'))


@pytest.mark.parametrize('model,bound',[(Configuration,65536),(Decision,2097152)])
def test_frozen_evidence_append_only_byte_bound_and_populated_downgrade(engine,model,bound):
    with engine.begin() as connection:connection.execute(insert(model).values(**evidence(model)))
    for statement in (update(model).values(snapshot_hash='0'*64),delete(model),insert(model).values(**evidence(model,'oversized',{'text':'x'*bound}))):
        with engine.connect() as connection:
            with pytest.raises(DatabaseError):connection.execute(statement)
            connection.rollback()
    with engine.begin() as connection:
        with pytest.raises(RuntimeError,match='prevent downgrade'):frozen.downgrade(connection)
    assert set(inspect(engine).get_table_names())==set(frozen.TABLES)
