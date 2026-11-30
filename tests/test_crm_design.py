import base64
import struct
import zlib
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from apps.api.main import app
from apps.api.security import actor, ROLES
from test_api import client, login
from test_workspace import sku


def png(width=64,height=64):
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    raw=(b'\x00'+b'\x30\x80\x50\xff'*width)*height
    data=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
    return 'data:image/png;base64,'+base64.b64encode(data).decode()


def test_crm_design_migration_preserves_existing_data_and_blocks_loss(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'creative-migration.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection
        command.upgrade(config,'b00042313aeb')
        connection.execute(text("INSERT INTO tasks (id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES ('old','demo','Existing task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(config,'head')
        command.downgrade(config,'b00042313aeb')
        command.upgrade(config,'head')
        connection.execute(text("INSERT INTO crm_customers (id,tenant_id,name,company,email,phone,source,note,active,version,created_at,updated_at) VALUES ('customer','demo','Synthetic customer','','','','demo','',1,1,'2026-01-01','2026-01-01')"))
        with pytest.raises(RuntimeError,match='Cannot downgrade used CRM/design'):
            command.downgrade(config,'b00042313aeb')
        assert connection.execute(text('SELECT COUNT(*) FROM crm_customers')).scalar()==1
        assert connection.execute(text("SELECT title FROM tasks WHERE id='old'")).scalar()=='Existing task'
    engine.dispose()


def creative(client):
    from sqlalchemy.orm import Session
    from apps.api.domains.design import AssetInput, make_asset
    from apps.api.workspace_models import BrandPreset

    product = sku(client)
    user = {'id': 'demo:head', 'tenant_id': 'demo'}
    with Session(client.app.state.engine) as db:
        preset = BrandPreset(tenant_id='demo', name='Тестовый бренд', background='#F3F1E9',
                             accent='#25644B', text_color='#20392C', font='Arial')
        db.add(preset)
        asset = make_asset(db, user, AssetInput(sku_id=product['id'], name='Фото товара',
                                               rights='Тестовая лицензия', png=png()))
        body = {'sku_id': product['id'], 'preset_id': preset.id, 'preset_version': 1,
                'source_asset_id': asset.id, 'title': 'Карточка товара', 'brief': 'Проверка композиции',
                'composition': {'headline': 'Гранола с миндалём', 'layout': 'portrait'}, 'png': png(1200, 1500)}
        db.commit()
        return body
