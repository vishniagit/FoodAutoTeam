import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


@pytest.mark.parametrize('table', ['approval_policies','approval_policy_bindings','approval_executions','task_time_norms'])
def test_v12_roundtrip_and_saved_record_guard(tmp_path, table):
    engine=create_engine('sqlite:///'+str(tmp_path/'v12.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'29aa97eeb0b3')
        connection.execute(text("INSERT INTO tasks(id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES('old','demo','Old task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(cfg,'head');command.downgrade(cfg,'29aa97eeb0b3');command.upgrade(cfg,'head')
        columns={
            'approval_policies':"object_type,enabled,roles,mode,amount_threshold,threshold_roles,version",
            'approval_policy_bindings':"approval_id,policy_version,requirements",
            'approval_executions':"approval_id,object_type,object_id,object_version,action,actor,policy_snapshot,object_snapshot",
            'task_time_norms':"code,minutes,source_note,enabled,version",
        }
        values={
            'approval_policies':"'idea',false,'[\"head\"]','sequential',NULL,'[]',1",
            'approval_policy_bindings':"'review',1,'{}'",
            'approval_executions':"'review','idea','object',1,'approve','person','{}','{}'",
            'task_time_norms':"'stock_low',1.25,'Measured sample',true,1",
        }
        connection.execute(text(f"INSERT INTO {table}(id,tenant_id,created_at,updated_at,{columns[table]}) VALUES('used','demo','2026-01-01','2026-01-01',{values[table]})"))
        with pytest.raises(RuntimeError,match='Cannot downgrade saved v12 records'):
            command.downgrade(cfg,'29aa97eeb0b3')
        assert connection.scalar(text(f'SELECT COUNT(*) FROM {table}'))==1
        assert connection.scalar(text("SELECT title FROM tasks WHERE id='old'"))=='Old task'
    engine.dispose()
