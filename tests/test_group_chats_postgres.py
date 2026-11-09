"""Native concurrency and immutable chat evidence in an owned schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.workspace_models import Employee
from apps.api.chat_models import ChatMessage, ChatRevision, ChatTaskOrigin
from apps.api.chat_schemas import CreateChat, SendMessage, EditMessage, MessageTask
from apps.api.services import group_chats as groups, chat_messages as messages
from test_group_chats_migration import schema_and_empty_roundtrip, populated_evidence


def test_native_chat_migration_and_immutable_evidence(postgres):
    schema_and_empty_roundtrip(postgres)
    populated_evidence(postgres)


def test_concurrent_send_edit_and_immutable_history(postgres):
    user={'id':'chat-owner','roles':['head'],'tenant_id':'one'}
    with Session(postgres) as db:
        db.add(Employee(tenant_id='one',name='Владелец',subject=user['id'],roles=['head'],active=True));db.commit()
        group=groups.create(db,user,CreateChat(title='Рабочая группа',member_ids=[],request_key=uuid4()));db.commit();identity=group['id']
    payload=SendMessage(text='Первое сообщение',request_key=uuid4())
    def send(_):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='15s'"));chat,employee=groups.access(db,user,identity,lock=True)
            result=messages.send(db,user,chat,employee,payload);db.commit();return result['id']
    with ThreadPoolExecutor(max_workers=2) as pool: sent=list(pool.map(send,range(2)))
    assert len(set(sent))==1
    def edit(index):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='15s'"));chat,employee=groups.access(db,user,identity,lock=True)
            row=messages.owned_message(db,user,identity,sent[0])
            try:
                result=messages.edit(db,user,chat,employee,row,EditMessage(version=1,action='edit',text='Правка '+str(index)));db.commit();return result['version']
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: assert sorted(pool.map(edit,range(2)))==[2,409]
    with Session(postgres) as db:
        assert len(list(db.scalars(select(ChatMessage))))==1
        assert len(list(db.scalars(select(ChatRevision))))==2
        employee_id = db.scalar(select(Employee.id))
    task_body=MessageTask(message_version=2,title='Проверить макет',assignee_id=employee_id,role='head',
        due_on=date.today()+timedelta(days=2),request_key=uuid4())
    def task(_):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='15s'"));chat,employee=groups.access(db,user,identity,lock=True)
            row=messages.owned_message(db,user,identity,sent[0])
            result=messages.create_task(db,user,chat,employee,row,task_body);db.commit();return result['task_id']
    with ThreadPoolExecutor(max_workers=2) as pool: assert len(set(pool.map(task,range(2))))==1
    with Session(postgres) as db: assert len(list(db.scalars(select(ChatTaskOrigin))))==1
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as connection:connection.execute(text('DELETE FROM group_chat_revisions'))
