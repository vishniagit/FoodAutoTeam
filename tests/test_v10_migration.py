import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine,text

@pytest.mark.parametrize('used',['calendar','food','disposal','sla'])
def test_v10_migration_guard(tmp_path,used):
    engine=create_engine('sqlite:///'+str(tmp_path/'v10.db'));config=Config('alembic.ini')
    with engine.begin() as c:
        config.attributes['connection']=c;command.upgrade(config,'abaa0be8c191')
        c.execute(text("INSERT INTO tasks(id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES('old','demo','Old task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config,'head')
        assert c.execute(text("SELECT sla_snapshot FROM tasks WHERE id='old'")).scalar()=='{}'
        command.downgrade(config,'abaa0be8c191');command.upgrade(config,'head')
        queries={
          'calendar':"INSERT INTO business_calendars(id,tenant_id,timezone,workweek,start_minute,end_minute,overrides,version,created_at,updated_at) VALUES('c','demo','UTC','[0]',540,1020,'[]',1,'2026-01-01','2026-01-01')",
          'food':"INSERT INTO food_specifications(id,tenant_id,sku_id,version,facts_confirmed,created_at,updated_at) VALUES('f','demo','sku',1,false,'2026-01-01','2026-01-01')",
          'disposal':"INSERT INTO inventory_disposals(id,tenant_id,receipt_id,sku_id,reference,quantity,reason,disposition,receipt_version,status,decision_reason,execution_reference,history,version,created_at,updated_at) VALUES('d','demo','r','sku','REF',1,'Reason','other',1,'pending','','','[]',1,'2026-01-01','2026-01-01')",
          'sla':"UPDATE tasks SET sla_snapshot=:value WHERE id='old'"}
        c.execute(text(queries[used]),{'value':'{"basis":"business_minutes"}'})
        with pytest.raises(RuntimeError,match='Cannot downgrade'):command.downgrade(config,'abaa0be8c191')
        assert c.execute(text("SELECT title FROM tasks WHERE id='old'")).scalar()=='Old task'
    engine.dispose()
