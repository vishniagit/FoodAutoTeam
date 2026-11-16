"""Actual frozen revision proof; only synthetic temporary databases/schemas."""
from importlib import import_module
import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, create_engine, inspect, select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from tests.historical_operating_schema import historical_table

from apps.api.models import SKU, Rule, now
from apps.api.buyer_conversation_models import BuyerThread, BuyerMessage, BuyerThreadEvent

HEAD = 'c956e156a7a0'
PARENT = 'c955d0459690'
MODELS = (BuyerThread, BuyerMessage, BuyerThreadEvent)
TABLES = {model.__tablename__ for model in MODELS}


@pytest.fixture(params=['sqlite', 'postgresql'])
def database(request, tmp_path):
    admin = None
    schema = None
    if request.param == 'sqlite':
        engine = create_engine('sqlite:///' + str(tmp_path / 'v56.db'))
    else:
        raw = os.getenv('TEST_DATABASE_URL')
        if not raw:
            pytest.skip('TEST_DATABASE_URL not configured')
        schema = 'conversation_migration_' + uuid4().hex
        admin = create_engine(raw)
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(raw, connect_args={'options': f'-csearch_path={schema}'})
    try:
        yield engine
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def migrate(engine, revision, downgrade=False):
    config = Config('alembic.ini')
    with engine.begin() as conn:
        config.attributes['connection'] = conn
        (command.downgrade if downgrade else command.upgrade)(config, revision)


def values(model):
    stamp = now()
    common = dict(id='synthetic-' + model.__tablename__, tenant_id='migration', created_at=stamp)
    if model is BuyerThread:
        return dict(**common, sku_id='synthetic-sku', channel='WB', kind='question',
                    source_id='synthetic-source', source_ref='Synthetic test register',
                    idempotency_key=str(uuid4()), request_hash='a' * 64,
                    received_at=stamp, status='new', version=1, safety_flag=False,
                    draft=None, sla=None, due_at=None, first_reply_at=None,
                    chain_hash='b' * 64, updated_at=stamp)
    common['thread_id'] = 'synthetic-buyer_threads'
    if model is BuyerMessage:
        return dict(**common, direction='incoming', source_id='synthetic-source',
                    source_ref='Synthetic test register', text='Synthetic question', occurred_at=stamp)
    return dict(**common, version=1, action='created', actor='synthetic',
                idempotency_key=str(uuid4()), request_hash='a' * 64,
                previous_hash=None, fingerprint='b' * 64, snapshot={'synthetic': True})


def only_owned(obj, name, kind, *_):
    table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
    return table is None or table in TABLES


def test_actual_v56_roundtrip_owned_metadata_indexes_and_no_extra_tables(database):
    migrate(database, PARENT)
    with database.connect() as conn:
        original = set(inspect(conn).get_table_names())
    migrate(database, HEAD)
    metadata = MetaData()
    for model in MODELS:
        model.__table__.to_metadata(metadata)
    with database.connect() as conn:
        assert set(inspect(conn).get_table_names()) - original == TABLES
        assert compare_metadata(MigrationContext.configure(conn, opts={
            'compare_type': True, 'include_object': only_owned}), metadata) == []
        for model, index, unique in (
            (BuyerThread, 'ix_buyer_thread_page', {'uq_buyer_thread_source', 'uq_buyer_thread_key'}),
            (BuyerMessage, 'ix_buyer_message_page', {'uq_buyer_message_source'}),
            (BuyerThreadEvent, 'ix_buyer_event_page', {'uq_buyer_event_version', 'uq_buyer_event_key'}),
        ):
            assert {row['name'] for row in inspect(conn).get_indexes(model.__tablename__)
                    if not row.get('duplicates_constraint')} == {index}
            assert {row['name'] for row in inspect(conn).get_unique_constraints(model.__tablename__)} == unique
    migrate(database, PARENT, True)
    with database.connect() as conn:
        assert set(inspect(conn).get_table_names()) == original
    migrate(database, HEAD)


def test_actual_v56_preserves_parent_sku_and_rule(database):
    migrate(database, PARENT)
    with Session(database) as db:
        db.execute(historical_table(db.connection(), SKU).insert().values(id='legacy-sku', tenant_id='migration', code='LEGACY', name='Registered',
                   category='Legacy', stock=9, price='25.13', cost='4.01', status='active', version=7))
        db.add(Rule(id='legacy-rule', tenant_id='migration', kind='stock_low', enabled=False,
                    threshold=777, schedule_minutes=0, config_version=3))
        db.commit()
    with database.connect() as conn:
        before = [dict(conn.execute(select(historical_table(conn, model))).mappings().one()) for model in (SKU, Rule)]
    migrate(database, HEAD)
    with database.connect() as conn:
        assert [dict(conn.execute(select(historical_table(conn, model))).mappings().one()) for model in (SKU, Rule)] == before


@pytest.mark.parametrize('model', MODELS)
def test_actual_v56_each_populated_table_refuses_downgrade_before_ddl(database, model):
    migrate(database, HEAD)
    with database.begin() as conn:
        conn.execute(model.__table__.insert().values(**values(model)))
    with pytest.raises(RuntimeError, match='must be preserved'):
        migrate(database, PARENT, True)
    with database.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision() == HEAD
        assert TABLES <= set(inspect(conn).get_table_names())
        assert conn.scalar(text('SELECT COUNT(*) FROM ' + model.__tablename__)) == 1


def test_actual_v56_sql_immutability_and_operational_update(database):
    migrate(database, HEAD)
    with database.begin() as conn:
        for model in MODELS:
            conn.execute(model.__table__.insert().values(**values(model)))
    for sql in (
        "UPDATE buyer_threads SET safety_flag=true,status='escalated',version=2",
    ):
        with database.begin() as conn:
            conn.execute(text(sql))
    for sql in (
        "UPDATE buyer_threads SET source_ref='Changed source'", "UPDATE buyer_threads SET sla='{}'",
        'DELETE FROM buyer_threads', "UPDATE buyer_messages SET text='Changed'", 'DELETE FROM buyer_messages',
        "UPDATE buyer_thread_events SET fingerprint='changed'", 'DELETE FROM buyer_thread_events',
    ):
        with pytest.raises(DatabaseError):
            with database.begin() as conn:
                conn.execute(text(sql))
    with database.connect() as conn:
        assert conn.scalar(text('SELECT version FROM buyer_threads')) == 2


@pytest.mark.parametrize('model,field,value', [
    (BuyerMessage, 'text', 'x' * 4001),
    (BuyerThreadEvent, 'snapshot', {'oversized': 'я' * 65536}),
])
def test_actual_v56_insert_caps_roll_back(database, model, field, value):
    migrate(database, HEAD)
    payload = values(model)
    payload[field] = value
    with pytest.raises(DatabaseError):
        with database.begin() as conn:
            conn.execute(model.__table__.insert().values(**payload))
    with database.connect() as conn:
        assert conn.scalar(text('SELECT COUNT(*) FROM ' + model.__tablename__)) == 0


def test_actual_v56_literal_revision_has_no_mutable_metadata_dependency():
    module = import_module('apps.api.migrations.versions.c956e156a7a0_buyer_conversations')
    assert module.revision == HEAD and module.down_revision == PARENT
    assert not hasattr(module, 'Base') and not hasattr(module, 'ConversationBase')
