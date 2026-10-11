import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


@pytest.mark.parametrize('used_domain',['samples','parallel'])
def test_v07_migration_preserves_previous_data_and_refuses_loss(tmp_path,used_domain):
    engine=create_engine('sqlite:///'+str(tmp_path/'v07.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'323d5f34e77e')
        connection.execute(text("INSERT INTO approval_templates (id,tenant_id,name,roles,version,created_at,updated_at) VALUES ('old','demo','Existing route','[\"head\"]',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config,'head')
        assert connection.execute(text("SELECT mode FROM approval_templates WHERE id='old'")).scalar()=='sequential'
        command.downgrade(config,'323d5f34e77e')
        command.upgrade(config,'head')
        if used_domain=='parallel':
            connection.execute(text("UPDATE approval_templates SET mode='parallel' WHERE id='old'"))
            expected='Cannot downgrade parallel approvals'
        else:
            connection.execute(text("INSERT INTO supplier_samples (id,tenant_id,supplier_id,sku_id,assignee_id,request_key,request_hash,quantity,due_on,criteria,note,tracking,status,evaluation,decision_reason,decided_by,history,version,created_at,updated_at) VALUES ('sample','demo','supplier','sku',NULL,'test-key','hash',1,'2030-01-01','[\"Quality\"]','','','requested','{}','',NULL,'[]',1,'2026-01-01','2026-01-01')"))
            expected='Cannot downgrade used supplier samples'
        with pytest.raises(RuntimeError,match=expected):
            command.downgrade(config,'323d5f34e77e')
        assert connection.execute(text("SELECT name FROM approval_templates WHERE id='old'")).scalar()=='Existing route'
        assert connection.execute(text("SELECT mode FROM approval_templates WHERE id='old'")).scalar() in ('parallel','sequential')
        if used_domain=='samples':assert connection.execute(text('SELECT COUNT(*) FROM supplier_samples')).scalar()==1
    engine.dispose()
