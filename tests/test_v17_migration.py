from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, JSON, DateTime, Date, Numeric, Integer
from apps.api.models import Base
from apps.api import effort_models, ai_models, prompt_models

TABLES = ['ai_budget_alerts', 'ai_budgets', 'ai_calls', 'ai_month_ledgers', 'ai_routes', 'effort_baselines', 'prompt_eval_runs', 'prompt_families', 'prompt_versions', 'task_efforts']

@pytest.mark.parametrize('name', TABLES)
def test_v17_preserves_saved_evidence(tmp_path, name):
    engine=create_engine('sqlite:///'+str(tmp_path/'v17.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'93c34b5623ac');command.upgrade(cfg,'head')
        command.downgrade(cfg,'93c34b5623ac');command.upgrade(cfg,'head')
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
        with pytest.raises(RuntimeError, match='Cannot downgrade saved v17 records'):
            command.downgrade(cfg,'93c34b5623ac')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+name))==1
    engine.dispose()



def test_legacy_ai_amounts_backfilled_to_exact_units(tmp_path):
    from sqlalchemy import Table, MetaData
    engine=create_engine('sqlite:///'+str(tmp_path/'units.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'f2f3c6e52b5e')
        fields={'ai_budgets':['monthly_limit'],'ai_calls':['reservation','actual_cost','incurred_cost'],'ai_month_ledgers':['spent','reserved']}
        for name in fields:
            table=Table(name,MetaData(),autoload_with=connection);values={}
            for column in table.columns:
                if column.nullable or column.server_default is not None:continue
                if isinstance(column.type,DateTime): value=datetime.now(timezone.utc)
                elif isinstance(column.type,Numeric):value=Decimal('1.2345')
                elif isinstance(column.type,Integer):value=1
                else:value='evidence'
                values[column.name]=value
            connection.execute(table.insert().values(**values))
        command.upgrade(cfg,'head')
        for name,columns in fields.items():
            for field in columns:
                assert connection.scalar(text(f'SELECT {field}_units FROM {name}'))==12345
        with pytest.raises(RuntimeError,match='Cannot downgrade saved v17 records'):
            command.downgrade(cfg,'f2f3c6e52b5e')
    engine.dispose()
