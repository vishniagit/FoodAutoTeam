from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, JSON, DateTime, Date, Numeric, Integer
from apps.api.models import Base
from apps.api import change_models, review_analysis_models, analytics_models

TABLES = ['price_change_reviews','advertising_change_reviews','advertising_control_policies','analytics_snapshots','data_source_freshness','review_analyses','review_idea_links','review_lexicons','approval_policies']

@pytest.mark.parametrize('name', TABLES)
def test_v15_preserves_saved_evidence(tmp_path, name):
    engine=create_engine('sqlite:///'+str(tmp_path/'v15.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'0f9f0b390d40');command.upgrade(cfg,'head')
        command.downgrade(cfg,'0f9f0b390d40');command.upgrade(cfg,'head')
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
        if name=='approval_policies': values['change_pct_threshold']=Decimal('10.00')
        connection.execute(table.insert().values(**values))
        with pytest.raises(RuntimeError, match='Cannot downgrade saved v15 records'):
            command.downgrade(cfg,'0f9f0b390d40')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+name))==1
    engine.dispose()
