"""Concurrent publication deduplication, confined to the owned P10c cluster."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import os
from threading import Barrier
from uuid import uuid4
import pytest
from PIL import Image
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Audit
from apps.api.workspace_models import DesignAsset
from apps.api.published_media_models import PublishedMedia
from apps.api.services import published_media


def test_concurrent_identical_assets_publish_once_with_atomic_audit(monkeypatch):
    value = os.getenv('TEST_P10C_DATABASE_URL')
    if not value:
        pytest.skip('Requires owned P10c PostgreSQL')
    url = make_url(value)
    assert url.host == '127.0.0.1' and url.database == 'codex_p10c'
    monkeypatch.setenv('PUBLIC_MEDIA_BASE_URL', 'http://127.0.0.1:13125')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'test')
    admin = create_engine(url, hide_parameters=True)
    schema = 'p10c_media_'+uuid4().hex
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'}, hide_parameters=True)
    try:
        migrate(engine)
        output = io.BytesIO(); Image.new('RGB', (900, 1200), 'white').save(output, 'PNG')
        data = output.getvalue()
        with Session(engine) as db:
            for identity in ('one', 'two'):
                db.add(DesignAsset(id=identity, tenant_id='test', sku_id='sku', name='Image', kind='render', rights='Test',
                    data=data, width=900, height=1200, sha256=hashlib.sha256(data).hexdigest(), creator='owner'))
            db.commit()
        barrier = Barrier(2)
        def publish(identity):
            with Session(engine) as db:
                barrier.wait(timeout=10)
                row = published_media.publish(db, {'id': 'owner', 'roles': ['head'], 'tenant_id': 'test'}, identity)
                result = row.id
                db.commit()
                return result
        with ThreadPoolExecutor(max_workers=2) as pool:
            identities = list(pool.map(publish, ('one', 'two')))
        assert identities[0] == identities[1]
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(PublishedMedia)) == 1
            assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'media.published')) == 1
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
