"""Additive migration matches metadata and refuses to discard stored checks."""
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Base
from apps.api.pnl_validation_models import PnlValidationRun
from datetime import date


def downgrade(engine):
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.downgrade(config,'v8f2b4d7a9e6')


def test_empty_roundtrip_matches_models(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    migrate(engine)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True}),Base.metadata)==[]
    downgrade(engine);migrate(engine)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_type':True}),Base.metadata)==[]
    engine.dispose()


def test_populated_history_is_preserved_on_downgrade(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'populated.db'));migrate(engine)
    with Session(engine) as db:
        db.add(PnlValidationRun(tenant_id='fixture',month=date(2026,9,1),fingerprint='a'*64,algorithm='fixture',state='needs_review',checks={},event_id='fixture'))
        db.commit()
    with pytest.raises(RuntimeError,match='must be preserved'):downgrade(engine)
    engine.dispose()
