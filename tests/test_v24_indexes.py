from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine,inspect,text
from apps.api.database import migrate


def test_list_indexes_roundtrip_preserves_saved_audit(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'indexes.db'))
    migrate(engine)
    cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        connection.execute(text("INSERT INTO audit(id,tenant_id,created_at,updated_at,actor,action,detail) VALUES ('keep','tenant','2026-10-06','2026-10-06','test','index.check','{}')"))
        for table in ('tasks','audit','notifications','skus'):
            assert any(index['name']==f'ix_{table}_tenant_created_id' and index['column_names']==['tenant_id','created_at','id'] for index in inspect(connection).get_indexes(table))
        command.downgrade(cfg,'f6425bd54394')
        assert connection.scalar(text("SELECT COUNT(*) FROM audit WHERE id='keep'"))==1
        assert not any(index['name']=='ix_audit_tenant_created_id' for index in inspect(connection).get_indexes('audit'))
        command.upgrade(cfg,'head')
        assert connection.scalar(text("SELECT COUNT(*) FROM audit WHERE id='keep'"))==1
        assert any(index['name']=='ix_audit_tenant_created_id' for index in inspect(connection).get_indexes('audit'))
    engine.dispose()
