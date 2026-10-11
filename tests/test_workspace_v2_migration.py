from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,text,inspect
from apps.api.models import Base
from apps.api.main import app


def test_additive_migration_roundtrip_and_head_drift(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'copy.db'));config=Config('alembic.ini')
    with engine.begin() as conn:
        config.attributes['connection']=conn;command.upgrade(config,'96ffdcb485e2')
        conn.execute(text("INSERT INTO skus (id,tenant_id,created_at,updated_at,code,name,category,stock,price,cost,channels,brand,status,version) VALUES ('old','one',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'SKU','Existing','Food',7,100,20,'[]','','active',1)"))
        command.upgrade(config,'head')
        assert conn.execute(text("SELECT stock FROM skus WHERE id='old'")).scalar()==7
        assert 'workspace_product_details' in inspect(conn).get_table_names()
        assert not compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True}),Base.metadata)
        command.downgrade(config,'96ffdcb485e2')
        assert 'workspace_signal_rules' not in inspect(conn).get_table_names()
        assert conn.execute(text("SELECT stock FROM skus WHERE id='old'")).scalar()==7
        command.upgrade(config,'head')
        assert not compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True}),Base.metadata)
    engine.dispose()
