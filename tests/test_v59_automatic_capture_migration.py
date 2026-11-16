"""Actual59 frozen additive DDL in synthetic databases only."""
from tests.historical_operating_schema import post_v60_object, historical_table
from importlib import import_module
import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, create_engine, inspect, select, text
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base, SKU, Rule, now
from apps.api.automatic_capture_models import CapturePolicy as Policy, CaptureConfiguration as Configuration, CaptureEvidence as Evidence

HEAD = 'c9591479dad0'
PARENT = 'c9580368c9c0'
MODELS = (Policy, Configuration, Evidence)
TABLES = {model.__tablename__ for model in MODELS}
FUTURE = {'access_policies', 'access_policy_evidence'}


@pytest.fixture(params=['sqlite', 'postgresql'])
def database(request, tmp_path):
    admin = None
    schema = None
    if request.param == 'sqlite':
        engine = create_engine('sqlite:///' + str(tmp_path / 'v59.db'))
    else:
        raw = os.getenv('TEST_DATABASE_URL')
        if not raw:
            pytest.skip('Owned PostgreSQL session unavailable')
        schema = 'capture_actual_' + uuid4().hex
        admin = create_engine(raw)
        with admin.begin() as conn:
            conn.execute(text('CREATE SCHEMA ' + schema))
        engine = create_engine(raw, connect_args={'options': '-csearch_path=' + schema})
    try:
        yield engine
    finally:
        engine.dispose()
        if admin:
            assert schema.startswith('capture_actual_') and len(schema) == len('capture_actual_') + 32
            with admin.begin() as conn:
                conn.execute(text('DROP SCHEMA ' + schema + ' CASCADE'))
            admin.dispose()


def migrate(engine, revision, downgrade=False):
    config = Config('alembic.ini')
    with engine.begin() as conn:
        config.attributes['connection'] = conn
        (command.downgrade if downgrade else command.upgrade)(config, revision)


def values(model):
    stamp = now()
    common = {'id': {Policy: 'synthetic-policy', Configuration: 'synthetic-config', Evidence: 'synthetic-evidence'}[model],
              'tenant_id': 'synthetic', 'created_at': stamp}
    if model is Policy:
        return dict(**common, kind='role_dashboard', profile_role='buyer', requires_finance=False, version=1, enabled=False,
                    configuration={'synthetic': True}, configuration_hash='a'*64, last_attempt_at=None, updated_at=stamp)
    common['policy_id'] = 'synthetic-policy'
    if model is Configuration:
        return dict(**common, version=1, actor='synthetic', idempotency_key=str(uuid4()), request_hash='a'*64,
                    configuration_hash='b'*64, snapshot={'synthetic': True})
    return dict(**common, kind='role_dashboard', profile_role='buyer', requires_finance=False, business_period='2026-10-06',
                policy_version=1, source_hash='a'*64, snapshot_hash='b'*64, snapshot={'synthetic': True})


def test_actual59_full_metadata_indexes_and_empty_roundtrip(database):
    migrate(database, PARENT)
    with database.connect() as conn:
        original = set(inspect(conn).get_table_names())
    migrate(database, HEAD)
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        if table.name not in FUTURE and table.name not in TABLES:
            table.to_metadata(metadata)
    for model in MODELS:
        model.__table__.to_metadata(metadata)
    def historical(obj, name, kind, *_):
        if post_v60_object(obj,name,kind):return False
        table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
        return table not in FUTURE
    with database.connect() as conn:
        assert set(inspect(conn).get_table_names()) - original == TABLES
        assert compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True, 'include_object': historical}), metadata) == []
        assert {item['name'] for item in inspect(conn).get_unique_constraints(Policy.__tablename__)} == {'uq_capture_profile'}
        assert {item['name'] for item in inspect(conn).get_unique_constraints(Configuration.__tablename__)} == {'uq_capture_config_key', 'uq_capture_config_version'}
        assert {item['name'] for item in inspect(conn).get_unique_constraints(Evidence.__tablename__)} == {'uq_capture_period'}
        for model, expected in ((Policy, {'ix_capture_scan'}), (Configuration, set()), (Evidence, {'ix_capture_history'})):
            assert {item['name'] for item in inspect(conn).get_indexes(model.__tablename__) if not item.get('duplicates_constraint')} == expected
    migrate(database, PARENT, True)
    with database.connect() as conn:
        assert set(inspect(conn).get_table_names()) == original
    migrate(database, HEAD)


@pytest.mark.parametrize('model', MODELS)
def test_actual59_each_populated_table_prevents_any_downgrade_ddl(database, model):
    migrate(database, HEAD)
    with database.begin() as conn:
        conn.execute(model.__table__.insert().values(**values(model)))
    with pytest.raises(RuntimeError, match='must be preserved'):
        migrate(database, PARENT, True)
    with database.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision() == HEAD
        assert TABLES <= set(inspect(conn).get_table_names())
        assert conn.scalar(text('SELECT COUNT(*) FROM ' + model.__tablename__)) == 1


def test_actual59_parent_values_preserved(database):
    migrate(database, PARENT)
    with database.begin() as conn:
        conn.execute(historical_table(conn, SKU).insert().values(id='legacy', tenant_id='synthetic', code='LEGACY', name='Synthetic original',
            category='Synthetic', stock=5, price='10.13', cost='4.01', status='draft', version=7))
        conn.execute(Rule.__table__.insert().values(id='legacy-rule', tenant_id='synthetic', kind='stock_low', enabled=False,
            threshold=777, schedule_minutes=0, config_version=3))
    with database.connect() as conn:
        old = [dict(conn.execute(select(historical_table(conn, model))).mappings().one()) for model in (SKU, Rule)]
    migrate(database, HEAD)
    with database.connect() as conn:
        assert [dict(conn.execute(select(historical_table(conn, model))).mappings().one()) for model in (SKU, Rule)] == old


def test_actual59_sql_guards_and_technical_update(database):
    migrate(database, HEAD)
    with database.begin() as conn:
        for model in MODELS:
            conn.execute(model.__table__.insert().values(**values(model)))
        conn.execute(text('UPDATE automatic_capture_policies SET last_attempt_at=created_at'))
    for sql in ("UPDATE automatic_capture_policies SET profile_role='designer'", 'DELETE FROM automatic_capture_policies',
                "UPDATE automatic_capture_configurations SET snapshot='{}'", 'DELETE FROM automatic_capture_configurations',
                "UPDATE automatic_capture_evidence SET snapshot='{}'", 'DELETE FROM automatic_capture_evidence'):
        with pytest.raises(DatabaseError):
            with database.begin() as conn:
                conn.execute(text(sql))


@pytest.mark.parametrize('model,field,size', [(Policy, 'configuration', 32769), (Configuration, 'snapshot', 32769), (Evidence, 'snapshot', 2097153)])
def test_actual59_sql_insert_size_caps_roll_back(database, model, field, size):
    migrate(database, HEAD)
    payload = values(model)
    payload[field] = {'oversized': 'x'*size}
    with pytest.raises(DatabaseError):
        with database.begin() as conn:
            conn.execute(model.__table__.insert().values(**payload))
    with database.connect() as conn:
        assert conn.scalar(text('SELECT COUNT(*) FROM ' + model.__tablename__)) == 0


def test_actual59_revision_is_literal_not_metadata_dependent():
    module = import_module('apps.api.migrations.versions.c9591479dad0_automatic_capture')
    assert module.revision == HEAD and module.down_revision == PARENT
    assert not hasattr(module, 'Base') and not hasattr(module, 'CaptureBase')
