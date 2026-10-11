import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


@pytest.mark.parametrize('used',['radar','checklist'])
def test_v08_preserves_old_tasks_and_blocks_loss(tmp_path,used):
    engine=create_engine('sqlite:///'+str(tmp_path/'v08.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'bb5a55b78099')
        connection.execute(text("INSERT INTO tasks (id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES ('old','demo','Existing task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config,'head')
        assert connection.execute(text("SELECT checklist FROM tasks WHERE id='old'")).scalar()=='[]'
        assert connection.execute(text("SELECT type_code FROM tasks WHERE id='old'")).scalar() is None
        command.downgrade(config,'bb5a55b78099');command.upgrade(config,'head')
        if used=='radar':
            connection.execute(text("INSERT INTO radar_configs (id,tenant_id,factors,version,created_at,updated_at) VALUES ('config','demo','{}',1,'2026-01-01','2026-01-01')"))
            expected='Cannot downgrade saved radar policy'
        else:
            connection.execute(text("UPDATE tasks SET type_code='sample_evaluation',checklist=:value WHERE id='old'"), {'value':'[{"key":"inspect","label":"Inspect","done":true}]'})
            expected='Cannot downgrade task checklists'
        with pytest.raises(RuntimeError,match=expected):command.downgrade(config,'bb5a55b78099')
        assert connection.execute(text("SELECT title FROM tasks WHERE id='old'")).scalar()=='Existing task'
    engine.dispose()
