"""The additive source migration preserves old journal values and audit evidence."""
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Base
from apps.api.finance_source_models import FinancialSourceRun


def test_source_chain_matches_metadata_and_roundtrips_empty_database(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'sources.db'));migrate(engine)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True}),Base.metadata)==[]
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection;command.downgrade(config,'w9a3c5e7f1b2')
    migrate(engine)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True}),Base.metadata)==[]
    engine.dispose()


def test_source_history_is_immutable_even_for_raw_sql_and_blocks_downgrade(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'evidence.db'));migrate(engine)
    with Session(engine) as db:
        db.add(FinancialSourceRun(tenant_id='fixture',source_id='source',job_id='job',source_version=1,
            raw_hash='a'*64,content_hash='b'*64,preview_hash='c'*64,snapshot={},summary={}))
        db.commit()
    for statement in ('UPDATE finance_source_runs SET source_version=2','DELETE FROM finance_source_runs'):
        with pytest.raises(Exception,match='append-only'):
            with engine.begin() as connection:connection.execute(text(statement))
    config=Config('alembic.ini')
    with pytest.raises(RuntimeError,match='must be preserved'):
        with engine.begin() as connection:
            config.attributes['connection']=connection;command.downgrade(config,'w9a3c5e7f1b2')
    engine.dispose()
