"""Migration preserves legacy shared reads and starts personal receipts empty."""
from datetime import datetime, timezone

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from types import SimpleNamespace
from tests.historical_operating_schema import historical_table
from test_postgres import postgres as postgres

from apps.api.database import migrate
from apps.api.models import Notification, NotificationRead

PARENT='r4b8d0f3c5a2'
REVISION='s5c9e1a4d6b3'


def historical_notification(db, identity):
    table = historical_table(db.connection(), Notification)
    return SimpleNamespace(**db.execute(select(table).where(table.c.id == identity)).mappings().one())


def step(engine,revision,direction='upgrade'):
    config=Config('alembic.ini')
    with engine.connect() as connection:
        config.attributes['connection']=connection
        getattr(command,direction)(config,revision)


def legacy_insert_after_upgrade(engine,identity):
    # Execute SQL directly: the current ORM's Python default must not make
    # this pass on behalf of an API/worker still running the previous model.
    column=next(value for value in inspect(engine).get_columns('notifications') if value['name']=='last_event_at')
    assert not column['nullable'] and 'CURRENT_TIMESTAMP' in str(column['default']).upper()
    with engine.begin() as db:
        db.execute(text("INSERT INTO notifications(id,tenant_id,kind,object_ref,role,title,event_count,created_at,updated_at) "
            "VALUES (:identity,'one','task.discussion',:identity,'head','Legacy writer after migration',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),
            {'identity':identity})
    with Session(engine) as db:
        row=historical_notification(db,identity)
        assert row.last_event_at is not None and row.read_at is None and row.read_by is None
        original=historical_notification(db,'legacy-read')
        assert original.read_by=='reader' and original.event_count==5
        assert list(db.scalars(select(NotificationRead)))==[]


def check(engine):
    step(engine,PARENT,'downgrade')
    created=datetime(2026,1,1,10,tzinfo=timezone.utc)
    modified=datetime(2026,1,3,10,tzinfo=timezone.utc)
    with engine.begin() as db:
        db.execute(text("INSERT INTO notifications(id,tenant_id,kind,object_ref,role,title,event_count,read_at,read_by,created_at,updated_at) "
            "VALUES ('legacy-read','one','task.discussion','task','head','Legacy',5,:modified,'reader',:created,:modified)"),
            {'created':created,'modified':modified})
    step(engine,REVISION)
    with Session(engine) as db:
        row=historical_notification(db,'legacy-read')
        assert row.last_event_at.replace(tzinfo=timezone.utc)==created
        assert row.read_at.replace(tzinfo=timezone.utc)==modified and row.read_by=='reader'
        assert list(db.scalars(select(NotificationRead)))==[]
    assert 'last_event_at' in {column['name'] for column in inspect(engine).get_columns('notifications')}
    legacy_insert_after_upgrade(engine,'legacy-writer-after-upgrade')
    step(engine,PARENT,'downgrade');step(engine,REVISION)
    legacy_insert_after_upgrade(engine,'legacy-writer-after-roundtrip')


def test_sqlite_inbox_migration_and_empty_downgrade(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'inbox-migration.db'))
    try:migrate(engine);check(engine)
    finally:engine.dispose()


def test_native_inbox_migration_and_empty_downgrade(postgres):check(postgres)


def test_sqlite_downgrade_refuses_to_discard_personal_receipts(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'inbox-receipts.db'))
    try:
        migrate(engine)
        with Session(engine) as db:
            db.add(NotificationRead(tenant_id='one',subject='reader',notification_id='legacy',seen_event_count=1,read_at=datetime.now(timezone.utc)))
            db.commit()
        with pytest.raises(RuntimeError,match='Export personal notification receipts'):step(engine,PARENT,'downgrade')
        with Session(engine) as db:assert db.scalar(select(NotificationRead.seen_event_count))==1
    finally:engine.dispose()
