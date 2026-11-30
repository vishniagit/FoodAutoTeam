"""Work group ACL, durable cursors, files and manual task provenance."""
import base64
from datetime import date, timedelta
import io
from uuid import uuid4
import zipfile
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.security import actor
from apps.api.workspace_models import Employee
from apps.api.chat_models import ChatMessage, ChatRevision, ChatTaskOrigin, ChatFile
from apps.api.models import Task


@pytest.fixture
def people(client):
    login(client)
    subject = client.get('/v3/me').json()['id']
    with Session(app.state.engine) as db:
        head = db.scalar(select(Employee).where(Employee.tenant_id == 'demo', Employee.subject == subject))
        if not head:
            head = Employee(tenant_id='demo', name='Руководитель', roles=['head'], subject=subject, active=True); db.add(head)
        rows = {'head': head}
        for role in ['buyer', 'designer', 'analyst', 'viewer']:
            row = Employee(tenant_id='demo', name='Тест ' + role, roles=[role], subject='chat-test:' + role, active=True)
            db.add(row); rows[role] = row
        db.commit()
        return {role: {'id': r.subject, 'employee_id': r.id, 'roles': r.roles, 'tenant_id': 'demo', 'demo': False} for role, r in rows.items()}


def as_user(people, role):
    app.dependency_overrides[actor] = lambda: people[role]


def group(client, people, members=('buyer', 'designer')):
    as_user(people, 'head')
    body = {'title': 'Запуск гранолы', 'member_ids': [people[r]['employee_id'] for r in members], 'request_key': str(uuid4())}
    r = client.post('/v3/team/chats', json=body)
    assert r.status_code == 201, r.text
    return r.json()['data']


def send(client, chat, text='Проверьте макет упаковки', **values):
    body = {'text': text, 'request_key': str(uuid4()), **values}
    r = client.post(f'/v3/team/chats/{chat['id']}/messages', json=body)
    assert r.status_code == 201, r.text
    return r.json()['data'], body


def upload(client, chat, name='Основание.txt', mime='text/plain', data=b'Order evidence'):
    body = {'file_name': name, 'mime_type': mime, 'content_base64': base64.b64encode(data).decode(), 'request_key': str(uuid4())}
    r = client.post(f'/v3/team/chats/{chat['id']}/files', json=body)
    assert r.status_code == 201, r.text
    return r.json(), body


def task_body(people, message, **values):
    return {'message_version': message['version'], 'title': 'Проверить макет упаковки', 'assignee_id': people['designer']['employee_id'],
            'role': 'designer', 'due_on': str(date.today() + timedelta(days=3)), 'request_key': str(uuid4()), **values}


def test_messages_replies_versions_and_immutable_revisions(client, people):
    chat = group(client, people); first, body = send(client, chat)
    path = '/v3/team/chats/' + chat['id'] + '/messages'
    assert client.post(path, json=body).json()['data']['id'] == first['id']
    assert client.post(path, json={**body, 'text': 'Другая реплика'}).status_code == 409
    second, _ = send(client, chat, 'Ответ', reply_to_id=first['id'])
    assert second['reply']['text'] == first['text']
    edited = client.patch(path + '/' + first['id'], json={'version': 1, 'action': 'edit', 'text': 'Проверьте также состав'}).json()
    assert edited['version'] == 2
    assert client.patch(path + '/' + first['id'], json={'version': 1, 'action': 'edit', 'text': 'Старая правка'}).status_code == 409
    with Session(app.state.engine) as db:
        revisions = list(db.scalars(select(ChatRevision).where(ChatRevision.message_id == first['id']).order_by(ChatRevision.version.desc())))
        assert [r.version for r in revisions] == [2, 1]
    assert client.patch(path + '/' + first['id'], json={'version': 2, 'action': 'delete'}).status_code == 200
    assert next(item for item in client.get(path).json()['data']['items'] if item['id'] == first['id'])['deleted']
    with pytest.raises(Exception, match='append-only'):
        with app.state.engine.begin() as connection: connection.execute(text('DELETE FROM group_chat_revisions'))


def test_files_and_replies_cannot_cross_groups(client, people):
    first = group(client, people); file, payload = upload(client, first)
    assert client.post(f'/v3/team/chats/{first['id']}/files', json=payload).json()['id'] == file['id']
    message, _ = send(client, first, file_ids=[file['id']])
    second = group(client, people)
    path = '/v3/team/chats/' + second['id']
    assert client.post(path + '/messages', json={'text': 'Чужой файл', 'file_ids': [file['id']], 'request_key': str(uuid4())}).status_code == 422
    assert client.post(path + '/messages', json={'text': 'Чужой ответ', 'reply_to_id': message['id'], 'request_key': str(uuid4())}).status_code == 404
    as_user(people, 'analyst'); assert client.get(file['href'].removeprefix('/api')).status_code == 404


def test_office_documents_and_wrong_format(client, people):
    chat = group(client, people)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types/>'); archive.writestr('xl/workbook.xml', '<workbook/>')
    file, _ = upload(client, chat, 'Расчёт.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', stream.getvalue())
    assert file['size'] > 0
    body = {'file_name': 'Расчёт.xlsx', 'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'content_base64': base64.b64encode(b'not a spreadsheet').decode(), 'request_key': str(uuid4())}
    assert client.post(f'/v3/team/chats/{chat['id']}/files', json=body).status_code == 422


def test_visible_reply_refreshes_its_quote_after_source_edit_and_deletion(client, people):
    chat = group(client, people)
    source, _ = send(client, chat, 'Первоначальная цитата')
    reply, _ = send(client, chat, 'Ответ на цитату', reply_to_id=source['id'])
    path = '/v3/team/chats/' + chat['id']
    for version, action, expected in [(1, 'edit', 'Изменённая цитата'), (2, 'delete', 'Сообщение удалено')]:
        assert client.patch(path + '/messages/' + source['id'], json={'version': version, 'action': action, 'text': 'Изменённая цитата'}).status_code == 200
        messages = client.get(path + '/messages').json()['data']['items']
        projected = next(m for m in messages if m['id'] == reply['id'])
        assert projected['reply']['text'] == expected
        assert projected['event_seq'] > reply['event_seq'] and projected['version'] == 1


def test_sqlite_concurrent_retry_uses_one_message_and_cursor(client, people):
    from apps.api.chat_schemas import SendMessage
    from apps.api.services import group_chats as groups, chat_messages as messages
    chat = group(client, people)
    user = people['head']
    payload = SendMessage(text='Одно сообщение при повторе', request_key=uuid4())
    def attempt(_):
        with Session(app.state.engine) as db:
            row, employee = groups.access(db, user, chat['id'], lock=True)
            result = messages.send(db, user, row, employee, payload)
            db.commit()
            return result['id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len(set(pool.map(attempt, range(2)))) == 1
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.chat_id == chat['id'])) == 1
