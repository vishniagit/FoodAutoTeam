"""F4 index/cache/price evidence roundtrip; PostgreSQL only in an isolated schema."""
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

PARENT = 'f3c4d5e6a7b8'
HEAD = ScriptDirectory.from_config(Config('alembic.ini')).get_current_head()
INDEXES = {'marketplace_facts': 'ix_marketplace_facts_tenant_updated', 'audit': 'ix_audit_business_version', 'marketplace_sync_jobs': 'ix_marketplace_jobs_tenant_updated',
           'fact_sku_day': 'ix_fact_sku_day_tenant_updated'}


@pytest.fixture(params=['sqlite', 'postgresql'])
def migrated(request, tmp_path):
    admin = schema = None
    if request.param == 'postgresql':
        url = os.getenv('TEST_F4_DATABASE_URL')
        if not url:
            pytest.skip('TEST_F4_DATABASE_URL not configured')
        from sqlalchemy.engine import make_url
        assert make_url(url).database.startswith('codex_f4_'), 'F4 migrations require their disposable database'
        schema = 'f4_roundtrip_' + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as conn:
            conn.execute(text('CREATE SCHEMA ' + schema))
        engine = create_engine(url, connect_args={'options': '-csearch_path='+schema})
    else:
        engine = create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config = Config('alembic.ini')
    try:
        yield engine, config
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as conn:
                conn.execute(text('DROP SCHEMA '+schema+' CASCADE'))
            admin.dispose()


def test_f4_roundtrip_and_metadata(migrated):
    engine, config = migrated
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, PARENT); conn.commit()
        # Business data survives both directions; only disposable cache is dropped.
        conn.execute(text("INSERT INTO audit(id,tenant_id,created_at,updated_at,actor,action,detail) VALUES ('f4','f4',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'f4','pnl.saved','{}')"))
        conn.commit()
        command.upgrade(config, HEAD); conn.commit()
        for table, name in INDEXES.items():
            assert name in {i['name'] for i in inspect(conn).get_indexes(table)}
        assert {'platform_read_cache', 'platform_data_versions'} <= set(inspect(conn).get_table_names())
        assert {'seller_units','seller_amount','buyer_amount'} <= {c['name'] for c in inspect(conn).get_columns('fact_sku_day')}
        command.check(config); conn.commit()
        command.downgrade(config, PARENT); conn.commit()
        assert conn.scalar(text("SELECT count(*) FROM audit WHERE id='f4'")) == 1
        assert 'platform_read_cache' not in inspect(conn).get_table_names()
        for table, name in INDEXES.items():
            assert name not in {i['name'] for i in inspect(conn).get_indexes(table)}
        conn.commit()
        command.upgrade(config, HEAD); conn.commit()
        assert conn.scalar(text('SELECT version_num FROM alembic_version')) == HEAD


def test_worker_cold_nested_snapshot_is_visible_in_repeatable_read(migrated, monkeypatch):
    from sqlalchemy.orm import Session
    from apps.api.local_account_models import LocalAccount
    from apps.api.platform_snapshot_models import PlatformReadSnapshot
    from apps.api.services import platform_snapshots as service
    engine, config = migrated
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, HEAD); conn.commit()
    with Session(engine) as db:
        db.add(LocalAccount(id='f4-head', tenant_id='f4', login='f4-head', roles=['head'], password_hash='synthetic'))
        db.commit()
        user = service.current_actor(db, 'local:f4-head', 'f4')
    def compute(db, actor, kind, params):
        if kind == 'myday':
            return {'nested': service.read(db, actor, 'pnl_month', {'month': '2026-10'}, lambda: None)}
        return {'marker': 'published'}
    monkeypatch.setattr(service, 'compute', compute)
    key = service.enqueue(engine, user, 'myday', {'role': 'head'})
    assert service.refresh(engine, key)
    with Session(engine) as db:
        assert db.get(PlatformReadSnapshot, key).payload['nested']['marker'] == 'published'
