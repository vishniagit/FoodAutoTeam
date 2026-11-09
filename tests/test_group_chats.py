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
    subject = client.get('/me').json()['id']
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
    r = client.post('/v2/chats', json=body)
    assert r.status_code == 201, r.text
    return r.json()


def send(client, chat, text='Проверьте макет упаковки', **values):
    body = {'text': text, 'request_key': str(uuid4()), **values}
    r = client.post('/v2/chats/' + chat['id'] + '/messages', json=body)
    assert r.status_code == 201, r.text
    return r.json(), body


def upload(client, chat, name='Основание.txt', mime='text/plain', data=b'Order evidence'):
    body = {'file_name': name, 'mime_type': mime, 'content_base64': base64.b64encode(data).decode(), 'request_key': str(uuid4())}
    r = client.post('/v2/chats/' + chat['id'] + '/files', json=body)
    assert r.status_code == 201, r.text
    return r.json(), body


def settings(client, chat, **changes):
    current = client.get('/v2/chats/' + chat['id']).json()
    body = {'version': current['version'], 'title': current['title'], 'member_ids': [m['id'] for m in current['members']],
            'owner_id': current['owner_id'], 'archived': current['archived'], **changes}
    return client.patch('/v2/chats/' + chat['id'], json=body), body


def task_body(people, message, **values):
    return {'message_version': message['version'], 'title': 'Проверить макет упаковки', 'assignee_id': people['designer']['employee_id'],
            'role': 'designer', 'due_on': str(date.today() + timedelta(days=3)), 'request_key': str(uuid4()), **values}


def test_personal_entry_and_creation_replay(client, people):
    as_user(people, 'head')
    body = {'title': 'Рабочая группа', 'member_ids': [people['buyer']['employee_id']], 'request_key': str(uuid4())}
    first = client.post('/v2/chats', json=body)
    assert first.status_code == 201
    assert client.post('/v2/chats', json=body).json()['id'] == first.json()['id']
    assert client.post('/v2/chats', json={**body, 'title': 'Другая группа'}).status_code == 409
    app.dependency_overrides[actor] = lambda: {'id': 'unlinked', 'tenant_id': 'demo', 'roles': ['head']}
    assert not client.get('/v2/chats/identity').json()['available']
    assert client.get('/v2/chats').status_code == 403


def test_participant_leader_and_other_tenant_access(client, people):
    chat = group(client, people)
    as_user(people, 'buyer'); assert client.get('/v2/chats/' + chat['id']).status_code == 200
    as_user(people, 'analyst'); assert client.get('/v2/chats/' + chat['id']).status_code == 404
    assert client.get('/v2/chats/search', params={'q': 'макет'}).json()['items'] == []
    with Session(app.state.engine) as db:
        db.add(Employee(tenant_id='other', name='Другой руководитель', subject='other', roles=['head'], active=True)); db.commit()
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    assert client.get('/v2/chats/' + chat['id']).status_code == 404


def test_leader_observes_then_joins_explicitly(client, people):
    as_user(people, 'buyer')
    r = client.post('/v2/chats', json={'title': 'Закупки', 'member_ids': [people['designer']['employee_id']], 'request_key': str(uuid4())})
    assert r.status_code == 201; chat = r.json()
    as_user(people, 'head')
    assert client.get('/v2/chats/' + chat['id']).json()['can_join']
    assert client.post('/v2/chats/' + chat['id'] + '/messages', json={'text': 'Без вступления', 'request_key': str(uuid4())}).status_code == 403
    assert client.post('/v2/chats/' + chat['id'] + '/join').status_code == 200
    send(client, chat)


def test_messages_replies_versions_and_immutable_revisions(client, people):
    chat = group(client, people); first, body = send(client, chat)
    path = '/v2/chats/' + chat['id'] + '/messages'
    assert client.post(path, json=body).json()['id'] == first['id']
    assert client.post(path, json={**body, 'text': 'Другая реплика'}).status_code == 409
    second, _ = send(client, chat, 'Ответ', reply_to_id=first['id'])
    assert second['reply']['text'] == first['text']
    edited = client.patch(path + '/' + first['id'], json={'version': 1, 'action': 'edit', 'text': 'Проверьте также состав'}).json()
    assert edited['version'] == 2
    assert client.patch(path + '/' + first['id'], json={'version': 1, 'action': 'edit', 'text': 'Старая правка'}).status_code == 409
    history = client.get(path + '/' + first['id'] + '/history').json()['items']
    assert [r['version'] for r in history] == [2, 1]
    assert client.patch(path + '/' + first['id'], json={'version': 2, 'action': 'delete'}).status_code == 200
    assert client.get(path).json()['items'][0]['deleted']
    with pytest.raises(Exception, match='append-only'):
        with app.state.engine.begin() as connection: connection.execute(text('DELETE FROM group_chat_revisions'))


def test_read_markers_are_personal_monotone_and_muting_is_personal(client, people):
    chat = group(client, people); first, _ = send(client, chat); second, _ = send(client, chat)
    as_user(people, 'buyer'); path = '/v2/chats/' + chat['id']
    assert client.get('/v2/chats/summary').json()['unread_count'] == 2
    assert client.post(path + '/mute', json={'muted': True}).status_code == 200
    assert client.get('/v2/chats/summary').json()['unread_count'] == 0
    client.post(path + '/read', json={'last_message_seq': second['seq']})
    client.post(path + '/read', json={'last_message_seq': first['seq']})
    assert client.get(path).json()['last_read_seq'] == second['seq']
    as_user(people, 'designer'); assert client.get('/v2/chats/summary').json()['unread_count'] == 2


def test_cursor_replays_edits_deletions_and_exclusion_revokes_access(client, people):
    chat = group(client, people); cursor = chat['last_event_seq']
    first, _ = send(client, chat)
    path = '/v2/chats/' + chat['id']
    client.patch(path + '/messages/' + first['id'], json={'version': 1, 'action': 'edit', 'text': 'Изменённый макет'})
    delta = client.get(path + '/updates', params={'after_seq': cursor}).json()
    assert delta['items'][0]['version'] == 2 and delta['cursor'] > cursor
    response, old = settings(client, chat, member_ids=[people['head']['employee_id'], people['designer']['employee_id']])
    assert response.status_code == 200
    assert client.patch(path, json=old).status_code == 409
    as_user(people, 'buyer')
    assert client.get(path + '/updates', params={'after_seq': delta['cursor']}).status_code == 404
    assert client.get(path + '/messages').status_code == 404


def test_files_and_replies_cannot_cross_groups(client, people):
    first = group(client, people); file, payload = upload(client, first)
    assert client.post('/v2/chats/' + first['id'] + '/files', json=payload).json()['id'] == file['id']
    message, _ = send(client, first, file_ids=[file['id']])
    second = group(client, people)
    path = '/v2/chats/' + second['id']
    assert client.post(path + '/messages', json={'text': 'Чужой файл', 'file_ids': [file['id']], 'request_key': str(uuid4())}).status_code == 422
    assert client.post(path + '/messages', json={'text': 'Чужой ответ', 'reply_to_id': message['id'], 'request_key': str(uuid4())}).status_code == 404
    as_user(people, 'analyst'); assert client.get(file['href'].removeprefix('/api')).status_code == 404


def test_participant_delegates_task_and_evidence_survives_edit_delete_and_removal(client, people):
    chat = group(client, people); as_user(people, 'buyer')
    file, _ = upload(client, chat); message, _ = send(client, chat, file_ids=[file['id']])
    body = task_body(people, message, file_ids=[file['id']]); path = '/v2/chats/' + chat['id'] + '/messages/' + message['id']
    first = client.post(path + '/tasks', json=body)
    assert first.status_code == 201, first.text
    task_id = first.json()['task_id']
    assert client.post(path + '/tasks', json=body).json()['task_id'] == task_id
    assert client.post('/tasks', json={'title': 'Старые права сохранены', 'role': 'designer', 'assignee_id': people['designer']['employee_id']}).status_code == 403
    client.patch(path, json={'version': 1, 'action': 'edit', 'text': 'Другие требования'})
    client.patch(path, json={'version': 2, 'action': 'delete'})
    as_user(people, 'designer')
    detail = client.get('/v2/tasks/' + task_id).json()
    assert detail['chat_origin']['message_text'] == message['text']
    assert client.patch('/tasks/' + task_id, json={'version': detail['version'], 'status': 'in_progress'}).status_code == 200
    states = client.get('/v2/chats/' + chat['id'] + '/updates', params={'after_seq': 0, 'message_ids': message['id']}).json()['task_states']
    assert states[0]['status'] == 'in_progress'
    as_user(people, 'head'); response, _ = settings(client, chat, member_ids=[people['head']['employee_id'], people['buyer']['employee_id']]); assert response.status_code == 200
    as_user(people, 'designer')
    assert client.get('/v2/chats/' + chat['id']).status_code == 404
    detail = client.get('/v2/tasks/' + task_id).json()
    assert detail['chat_origin']['href'] is None
    assert client.get(detail['chat_origin']['files'][0]['href'].removeprefix('/api')).content == b'Order evidence'


def test_task_preview_conflict_and_non_member_assignment_do_not_create_tasks(client, people):
    chat = group(client, people); message, _ = send(client, chat)
    path = '/v2/chats/' + chat['id'] + '/messages/' + message['id']
    client.patch(path, json={'version': 1, 'action': 'edit', 'text': 'Новая версия'})
    assert client.post(path + '/tasks', json=task_body(people, message)).status_code == 409
    assert client.post(path + '/tasks', json=task_body(people, message, message_version=2, assignee_id=people['analyst']['employee_id'], role='analyst')).status_code == 422
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(ChatTaskOrigin)) == 0


def test_archive_is_read_only_and_owner_must_be_transferred_before_leaving(client, people):
    chat = group(client, people)
    assert client.post('/v2/chats/' + chat['id'] + '/leave').status_code == 422
    assert settings(client, chat, archived=True)[0].status_code == 200
    assert client.post('/v2/chats/' + chat['id'] + '/messages', json={'text': 'Нельзя', 'request_key': str(uuid4())}).status_code == 422
    assert client.get('/v2/chats/' + chat['id'] + '/messages').status_code == 200


def test_office_documents_and_wrong_format(client, people):
    chat = group(client, people)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types/>'); archive.writestr('xl/workbook.xml', '<workbook/>')
    file, _ = upload(client, chat, 'Расчёт.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', stream.getvalue())
    assert file['size'] > 0
    body = {'file_name': 'Расчёт.xlsx', 'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'content_base64': base64.b64encode(b'not a spreadsheet').decode(), 'request_key': str(uuid4())}
    assert client.post('/v2/chats/' + chat['id'] + '/files', json=body).status_code == 422


def test_message_history_and_search_are_bounded(client, people):
    chat = group(client, people)
    for index in range(52): send(client, chat, 'Макет номер ' + str(index))
    path = '/v2/chats/' + chat['id']
    history = client.get(path + '/messages').json()
    assert len(history['items']) == 50 and history['has_more']
    earlier = client.get(path + '/messages', params={'before_seq': history['before_seq']}).json()
    assert len(earlier['items']) == 2
    assert len(client.get('/v2/chats/search', params={'q': 'Макет'}).json()['items']) == 50


def test_search_is_case_insensitive_for_cyrillic_and_wildcards_are_literal(client, people):
    chat = group(client, people)
    message, _ = send(client, chat, 'МАКЕТ скидки 10%_готово')
    other, _ = send(client, chat, 'Макет скидки 1000готово')
    rows = client.get('/v2/chats/search', params={'q': 'макет'}).json()['items']
    assert {m['id'] for m in rows} == {message['id'], other['id']}
    rows = client.get('/v2/chats/search', params={'q': '%_'}).json()['items']
    assert [m['id'] for m in rows] == [message['id']]
    assert client.get('/v2/chats/people', params={'q': 'ТЕСТ DESIGNER'}).json()['items'][0]['id'] == people['designer']['employee_id']


def test_message_times_keep_explicit_utc_after_sqlite_reload(client, people):
    chat = group(client, people)
    message, _ = send(client, chat)
    assert message['created_at'].endswith('+00:00')
    page = client.get('/v2/chats/' + chat['id'] + '/messages').json()
    assert page['items'][0]['created_at'] == message['created_at']
    rows = client.get('/v2/chats/' + chat['id'] + '/messages/' + message['id'] + '/history').json()['items']
    assert rows[0]['created_at'].endswith('+00:00')


def test_visible_reply_refreshes_its_quote_after_source_edit_and_deletion(client, people):
    chat = group(client, people)
    source, _ = send(client, chat, 'Первоначальная цитата')
    reply, _ = send(client, chat, 'Ответ на цитату', reply_to_id=source['id'])
    path = '/v2/chats/' + chat['id']
    cursor = client.get(path).json()['last_event_seq']
    for version, action, expected in [(1, 'edit', 'Изменённая цитата'), (2, 'delete', 'Сообщение удалено')]:
        assert client.patch(path + '/messages/' + source['id'], json={'version': version, 'action': action, 'text': 'Изменённая цитата'}).status_code == 200
        delta = client.get(path + '/updates', params={'after_seq': cursor, 'message_ids': reply['id']}).json()
        projected = next(m for m in delta['items'] if m['id'] == reply['id'])
        assert projected['reply']['text'] == expected
        assert projected['event_seq'] > reply['event_seq'] and projected['version'] == 1
        cursor = delta['cursor']


def test_read_only_participant_and_disabled_employee_cannot_write_or_retain_access(client, people):
    chat = group(client, people)
    settings(client, chat, member_ids=[people[r]['employee_id'] for r in ('head', 'viewer', 'buyer')])
    as_user(people, 'viewer')
    path = '/v2/chats/' + chat['id']
    assert client.get(path + '/messages').status_code == 200
    assert client.post(path + '/messages', json={'text': 'Не разрешено', 'request_key': str(uuid4())}).status_code == 403
    as_user(people, 'buyer')
    with Session(app.state.engine) as db:
        db.get(Employee, people['buyer']['employee_id']).active = False
        db.commit()
    assert client.get(path).status_code == 403
    assert client.get('/v2/chats/search', params={'q': 'макет'}).status_code == 403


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
