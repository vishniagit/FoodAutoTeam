import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from apps.api.attachment_models import Attachment
from apps.api.packaging_models import PackagingLabel
from apps.api.content_quality_models import ContentRequirement, ContentModeration


@pytest.mark.parametrize('kind',['attachment','packaging','requirement','moderation'])
def test_v13_safe_roundtrip_and_used_guard(tmp_path,kind):
    engine=create_engine('sqlite:///'+str(tmp_path/'v13.db'));cfg=Config('alembic.ini')
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        command.upgrade(cfg,'38efa74448e5')
        connection.execute(text("INSERT INTO tasks(id,tenant_id,title,role,status,priority,source,due_at,version,created_at,updated_at) VALUES('old','demo','Old task','buyer','open','normal','manual','2030-01-01',1,'2026-01-01','2026-01-01')"))
        command.upgrade(cfg,'head');command.downgrade(cfg,'38efa74448e5');command.upgrade(cfg,'head')
    factories={
        'attachment':lambda:Attachment(object_type='sample',object_id='parent',object_version=1,file_name='test.txt',mime_type='text/plain',size=1,sha256='a'*64,creator='person',data=b'x'),
        'packaging':lambda:PackagingLabel(sku_id='sku',title='Label',width_mm=120,height_mm=200,source_snapshot={},svg='<svg/>'),
        'requirement':lambda:ContentRequirement(channel='WB',category='category',source_note='Manual rules'),
        'moderation':lambda:ContentModeration(card_id='card',card_version=1,status='in_review',reference='Manual reference',source_note='Manual source',actor='person'),
    }
    with Session(engine) as db:
        row=factories[kind]();row.tenant_id='demo';db.add(row);db.commit()
    with engine.begin() as connection:
        cfg.attributes['connection']=connection
        with pytest.raises(RuntimeError,match='Cannot downgrade saved v13 records'):
            command.downgrade(cfg,'38efa74448e5')
        assert connection.scalar(text('SELECT COUNT(*) FROM '+row.__tablename__))==1
        assert connection.scalar(text("SELECT title FROM tasks WHERE id='old'"))=='Old task'
    engine.dispose()
