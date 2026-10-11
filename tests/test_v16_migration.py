from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, JSON, DateTime, Date, Numeric, Integer
from apps.api.models import Base
from apps.api import stream_models, onboarding_models

TABLES = ['stream_definitions','stream_checkpoints','stream_reprocess_requests','onboarding_confirmations']

@pytest.mark.parametrize('name', TABLES)
def test_v16_preserves_saved_evidence(tmp_path, name):
    engine=create_engine('sqlite:///'+str(tmp_path/'v16.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'1253fb2e3ca6');command.upgrade(cfg,'head')
        command.downgrade(cfg,'1253fb2e3ca6');command.upgrade(cfg,'head')
        table=Base.metadata.tables[name]
        values={}
        for column in table.columns:
            if column.nullable or column.default is not None: continue
            if isinstance(column.type, JSON): value={}
            elif isinstance(column.type, DateTime): value=datetime.now(timezone.utc)
            elif isinstance(column.type, Date): value=date(2026,1,1)
            elif isinstance(column.type, Numeric): value=Decimal('1.00')
            elif isinstance(column.type, Integer): value=1
            else: value='evidence'
            values[column.name]=value
        connection.execute(table.insert().values(**values))
        with pytest.raises(RuntimeError, match='Cannot downgrade saved v16 records'):
            command.downgrade(cfg,'1253fb2e3ca6')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+name))==1
    engine.dispose()


def test_v16_existing_session_cookies_preserved(tmp_path):
    from uuid import UUID
    engine=create_engine('sqlite:///'+str(tmp_path/'sessions.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'1253fb2e3ca6')
        for token in ('hash-one','hash-two'):
            connection.execute(text("INSERT INTO demo_sessions(token_hash,role,expires_at) VALUES (:token,'head','2030-01-01 00:00:00')"), {'token':token})
        connection.execute(text("INSERT INTO oidc_sessions(token_hash,subject,tenant_id,roles,expires_at) VALUES ('oidc-hash','person','tenant','[\"head\"]','2030-01-01 00:00:00')"))
        command.upgrade(cfg,'head')
        identifiers=list(connection.execute(text('SELECT public_id FROM demo_sessions')).scalars())
        assert len(set(identifiers))==2
        assert all(UUID(value) for value in identifiers)
        assert connection.scalar(text('SELECT token_hash FROM oidc_sessions'))=='oidc-hash'
        assert UUID(connection.scalar(text('SELECT public_id FROM oidc_sessions')))
        command.downgrade(cfg,'1253fb2e3ca6')
        assert connection.scalar(text('SELECT COUNT(*) FROM demo_sessions'))==2
        command.upgrade(cfg,'head')
        assert connection.scalar(text('SELECT COUNT(*) FROM demo_sessions'))==2
    engine.dispose()
