from uuid import uuid4
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Approval, ApprovalTemplate, Base, Notification, Rule, SKU, Task, now
from apps.api.security import actor
from apps.api.database import migrate
from apps.api.services.automation import scheduler_tick
from test_api import client, login

def product(**changes):
    return {'code':'ST-NEW','name':'Новый продукт','category':'Снеки','brand':'Slim Team','price':'149.90','cost':'55.05','stock':40,'channels':['WB','Ozon'],'ean':'4601234567893',**changes}

def create_sku(client,**changes):
    response=client.post('/v3/quick-create/product',json=product(**changes))
    assert response.status_code==201,response.text
    return response.json()

def test_migration_adopts_previous_database_without_data_loss(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'old.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'0001')
        connection.execute(text("INSERT INTO skus (id,tenant_id,code,name,category,stock,price,cost,channels,created_at,updated_at) VALUES ('old','old-tenant','OLD','Existing product','Existing',17,10.25,3.10,'[]',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        connection.execute(text('DROP TABLE alembic_version'))
    migrate(engine)
    with engine.connect() as connection:
        row=connection.execute(text("SELECT code,stock,version,status FROM skus WHERE id='old'")).one()
        assert tuple(row)==('OLD',17,1,'active')
        assert compare_metadata(MigrationContext.configure(connection),Base.metadata)==[]
    migrate(engine)
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.downgrade(config,'0001')
        assert 'version' not in {c['name'] for c in inspect(connection).get_columns('skus')}
        command.upgrade(config,'head')
        assert connection.scalar(text("SELECT stock FROM skus WHERE id='old'"))==17

def test_unknown_database_is_not_silently_adopted(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'unknown.db'))
    with engine.begin() as connection:connection.execute(text('CREATE TABLE custom_table (id INTEGER PRIMARY KEY)'))
    with pytest.raises(RuntimeError,match='Неизвестная исходная схема'):
        migrate(engine)
    with engine.connect() as connection:assert inspect(connection).get_table_names()==['custom_table']
