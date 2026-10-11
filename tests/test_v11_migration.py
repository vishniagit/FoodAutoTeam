import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine,text
from sqlalchemy.exc import IntegrityError


def test_v11_index_upgrade_and_downgrade_guard(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'v11.db'));cfg=Config('alembic.ini')
    with engine.begin() as c:
        cfg.attributes['connection']=c;command.upgrade(cfg,'b5cbc025d6d9');command.upgrade(cfg,'head');command.downgrade(cfg,'b5cbc025d6d9');command.upgrade(cfg,'head')
        insert=text("INSERT INTO approvals(id,tenant_id,title,description,requester,requester_roles,template_id,route,current_step,status,version,object_type,object_id,object_version,snapshot,created_at,updated_at) VALUES(:id,'demo','Review','','person','[]','template','[\"head\"]',0,'pending',1,:kind,'same',1,'{}','2026-01-01','2026-01-01')")
        c.execute(insert,{'id':'one','kind':'idea'})
        c.execute(insert,{'id':'two','kind':'contract'})
        with pytest.raises(IntegrityError):
            with c.begin_nested():c.execute(insert,{'id':'three','kind':'idea'})
        with pytest.raises(RuntimeError,match='Cannot downgrade object reviews'):command.downgrade(cfg,'b5cbc025d6d9')
        assert c.scalar(text('SELECT COUNT(*) FROM approvals'))==2
    engine.dispose()
