"""Chat schema matches its models, empty roundtrips and populated evidence survives."""
import base64
from datetime import date, timedelta
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Base
from apps.api.chat_models import ChatTaskOrigin
from apps.api.workspace_models import Employee
from apps.api.chat_schemas import CreateChat, SendMessage, UploadFile, MessageTask
from apps.api.services import group_chats as groups, chat_messages as messages, chat_files as files

PARENT = 'u7e1a3c6f8d5'


def step(engine, revision, direction):
    config = Config('alembic.ini')
    with engine.connect() as connection:
        config.attributes['connection'] = connection
        getattr(command, direction)(config, revision)


def schema_and_empty_roundtrip(engine):
    inspector = inspect(engine)
    for name, table in Base.metadata.tables.items():
        if not name.startswith('group_chat'): continue
        columns = {column['name']: column for column in inspector.get_columns(name)}
        assert set(columns) == set(table.columns.keys())
        for column in table.columns:
            assert columns[column.name]['nullable'] == column.nullable
            assert getattr(columns[column.name]['type'], 'length', None) == getattr(column.type, 'length', None)
        assert {i['name'] for i in inspector.get_indexes(name) if not i.get('duplicates_constraint')} == {i.name for i in table.indexes}
        assert {tuple(i['column_names']) for i in inspector.get_unique_constraints(name)} == {
            tuple(c.name for c in constraint.columns) for constraint in table.constraints if constraint.__class__.__name__ == 'UniqueConstraint'}
    step(engine, PARENT, 'downgrade')
    assert 'group_chats' not in inspect(engine).get_table_names()
    step(engine, 'head', 'upgrade')


def populated_evidence(engine):
    user = {'id': 'migration-owner', 'tenant_id': 'chat-migration', 'roles': ['head']}
    with Session(engine) as db:
        employee = Employee(tenant_id=user['tenant_id'], name='Тест', subject=user['id'], roles=['head'], active=True)
        db.add(employee); db.flush()
        chat = groups.create(db, user, CreateChat(title='Тест истории', request_key=uuid4()))
        row, employee = groups.access(db, user, chat['id'], lock=True)
        file = files.upload(db, user, row, employee, UploadFile(file_name='evidence.txt', mime_type='text/plain',
            content_base64=base64.b64encode(b'Immutable requirements').decode(), request_key=uuid4()))
        message = messages.send(db, user, row, employee, SendMessage(text='Требования', file_ids=[file['id']], request_key=uuid4()))
        task = messages.create_task(db, user, row, employee, messages.owned_message(db, user, row.id, message['id']),
            MessageTask(message_version=1, title='Проверить требования', assignee_id=employee.id, role='head',
                due_on=date.today() + timedelta(days=2), file_ids=[file['id']], request_key=uuid4()))
        db.commit()
    for table in ('group_chat_revisions', 'group_chat_events', 'group_chat_files', 'group_chat_message_files', 'group_chat_task_origins'):
        for verb in ('UPDATE', 'DELETE'):
            statement = f'UPDATE {table} SET tenant_id=tenant_id' if verb == 'UPDATE' else f'DELETE FROM {table}'
            with pytest.raises(Exception, match='append-only'):
                with engine.begin() as connection: connection.execute(text(statement))
    with pytest.raises(RuntimeError, match='Export group chats'): step(engine, PARENT, 'downgrade')
    with Session(engine) as db:
        origin = db.scalar(select(ChatTaskOrigin).where(ChatTaskOrigin.task_id == task['task_id']))
        assert origin.snapshot['message_text'] == 'Требования'


def test_sqlite_chat_schema_roundtrip_and_immutable_evidence(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'chat-migration.db'))
    try:
        migrate(engine); schema_and_empty_roundtrip(engine); populated_evidence(engine)
    finally: engine.dispose()
