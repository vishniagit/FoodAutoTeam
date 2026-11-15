"""Real Alembic roundtrip and metadata comparison in an isolated database."""
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Base
from apps.api.published_media_models import PublishedMedia


def test_public_media_roundtrip_and_populated_downgrade_guard(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'media.db'))
    config = Config('alembic.ini')
    migrate(engine)
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
        command.downgrade(config, 'd6b2a8f4c0e1')
        command.upgrade(config, 'head')
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
    with Session(engine) as db:
        db.add(PublishedMedia(tenant_id='test', asset_id='asset', token='x'*32, sha256='a'*64,
            content_type='image/png', bytes=3, width=32, height=32, data=b'png', published_by='owner'))
        db.commit()
    with pytest.raises(RuntimeError, match='must be preserved'):
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.downgrade(config, 'd6b2a8f4c0e1')
    engine.dispose()
