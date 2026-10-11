from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, JSON, DateTime, Date, Numeric, Integer
from apps.api.models import Base
from apps.api import rfq_models, quality_expiry_models

TABLES = ['rfq_requests', 'rfq_events', 'quality_expiry_policies', 'quality_expiry_milestones']

@pytest.mark.parametrize('name', TABLES)
def test_v20_preserves_saved_evidence(tmp_path, name):
    engine=create_engine('sqlite:///'+str(tmp_path/'v20.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'75c70f31eea8');command.upgrade(cfg,'head')
        command.downgrade(cfg,'75c70f31eea8');command.upgrade(cfg,'head')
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
        with pytest.raises(RuntimeError, match='Cannot downgrade saved v20 records'):
            command.downgrade(cfg,'75c70f31eea8')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+name))==1
    engine.dispose()




@pytest.mark.parametrize('name', ['rfq_events', 'quality_expiry_milestones'])
def test_v20_evidence_rejects_direct_mutation(tmp_path, name):
    from sqlalchemy.exc import DatabaseError
    engine=create_engine('sqlite:///'+str(tmp_path/'immutable.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection;command.upgrade(cfg,'head')
        table=Base.metadata.tables[name];values={}
        for column in table.columns:
            if column.nullable or column.default is not None:continue
            if isinstance(column.type,JSON):value={}
            elif isinstance(column.type,DateTime):value=datetime.now(timezone.utc)
            elif isinstance(column.type,Date):value=date(2026,1,1)
            elif isinstance(column.type,Integer):value=1
            else:value='evidence'
            values[column.name]=value
        connection.execute(table.insert().values(**values))
        for statement in ('UPDATE '+name+" SET tenant_id='changed'",'DELETE FROM '+name):
            with pytest.raises(DatabaseError,match='append-only'):
                connection.execute(text(statement))
        assert connection.scalar(text('SELECT COUNT(*) FROM '+name))==1
    engine.dispose()
