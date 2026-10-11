from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, JSON, DateTime, Date, Numeric, Integer
from apps.api.models import Base
from apps.api import queue_models, knowledge_models

TABLES = ['queue_settings', 'queue_deliveries', 'worker_cycles', 'knowledge_documents', 'knowledge_versions']

@pytest.mark.parametrize('name', TABLES)
def test_v18_preserves_saved_evidence(tmp_path, name):
    engine=create_engine('sqlite:///'+str(tmp_path/'v18.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'3b2b2e1175c8');command.upgrade(cfg,'head')
        command.downgrade(cfg,'3b2b2e1175c8');command.upgrade(cfg,'head')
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
        with pytest.raises(RuntimeError, match='Cannot downgrade saved v18 records'):
            command.downgrade(cfg,'3b2b2e1175c8')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+name))==1
    engine.dispose()



