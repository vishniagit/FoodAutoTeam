"""Message history and atomic creation of ordinary tasks from selected evidence."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import load_only
from ..chat_models import ChatMessage as Message, ChatRevision as Revision, ChatEvent as Event, ChatFile as File, ChatMessageFile as FileLink, ChatTaskOrigin as Origin, GroupChat as Chat
from ..models import Task, now
from ..security import permissions
from . import group_chats as groups
from .chat_files import metadata
from .task_visibility import query_visible_tasks
from .task_transitions import record_created
from .audit import log
from .search import contains_text
from .sla import utc


def owned_message(db, user, chat_id, identity):
    row = db.scalar(select(Message).where(Message.tenant_id == user['tenant_id'], Message.chat_id == chat_id, Message.id == identity))
    if not row: raise HTTPException(404, 'Сообщение недоступно')
    return row


def files_query():
    return select(File).options(load_only(File.id, File.chat_id, File.file_name, File.mime_type, File.size))


def message_files(db, tenant, identities):
    result = {}
    rows = db.execute(select(FileLink.message_id, File).join(File, (File.id == FileLink.file_id) & (File.tenant_id == FileLink.tenant_id))
        .options(load_only(File.id, File.chat_id, File.file_name, File.mime_type, File.size))
        .where(FileLink.tenant_id == tenant, FileLink.message_id.in_(identities)).order_by(FileLink.position)) if identities else []
    for identity, row in rows: result.setdefault(identity, []).append(metadata(row))
    return result


def present_many(db, user, rows):
    ids = [r.id for r in rows]
    files = message_files(db, user['tenant_id'], ids)
    projected_ids = {*ids, *(r.reply_to_id for r in rows if r.reply_to_id)}
    event_seqs = dict(db.execute(select(Event.object_id, func.max(Event.seq)).where(Event.tenant_id == user['tenant_id'], Event.object_id.in_(projected_ids)).group_by(Event.object_id)).all()) if ids else {}
    replies = {r.id: r for r in db.scalars(select(Message).where(Message.tenant_id == user['tenant_id'], Message.id.in_([r.reply_to_id for r in rows if r.reply_to_id])))} if rows else {}
    links = {}
    origins = list(db.execute(select(Origin, Task.status).join(Task, (Task.id == Origin.task_id) & (Task.tenant_id == Origin.tenant_id))
        .where(Origin.tenant_id == user['tenant_id'], Origin.message_id.in_(ids)))) if ids else []
    visible_ids = set(db.scalars(query_visible_tasks(user).where(Task.id.in_([o.task_id for o, _ in origins])).with_only_columns(Task.id))) if origins else set()
    for origin, status in origins:
        links.setdefault(origin.message_id, []).append({'id': origin.task_id, 'title': origin.snapshot['task_title'], 'status': status,
            'href': '/tasks/' + origin.task_id if origin.task_id in visible_ids else None})
    result = []
    for row in rows:
        reply = replies.get(row.reply_to_id)
        if reply and reply.chat_id != row.chat_id: reply = None
        result.append({'id': row.id, 'chat_id': row.chat_id, 'seq': row.seq, 'event_seq': max(event_seqs.get(row.id, row.seq), event_seqs.get(reply.id, 0) if reply else 0), 'version': row.version, 'deleted': row.deleted,
            'author': row.author_label, 'mine': row.actor == user['id'], 'text': '' if row.deleted else row.text,
            'request_key': row.request_key if row.actor == user['id'] else None,
            'created_at': utc(row.created_at).isoformat(), 'edited': row.version > 1 and not row.deleted,
            'reply': {'id': reply.id, 'author': reply.author_label, 'text': 'Сообщение удалено' if reply.deleted else reply.text[:240] or 'Файл'} if reply else None,
            'files': [] if row.deleted else files.get(row.id, []), 'tasks': links.get(row.id, [])})
    return result


def revision(db, user, row):
    db.add(Revision(tenant_id=row.tenant_id, message_id=row.id, version=row.version, actor=user['id'],
        snapshot={'text': row.text, 'deleted': row.deleted, 'file_ids': list(db.scalars(select(FileLink.file_id).where(FileLink.tenant_id == row.tenant_id, FileLink.message_id == row.id)))}))


def send(db, user, chat, employee, body):
    fingerprint = groups.digest({'chat_id': chat.id, 'body': body.model_dump(mode='json')})
    old = db.scalar(select(Message).where(Message.tenant_id == user['tenant_id'], Message.actor == user['id'], Message.request_key == str(body.request_key)))
    if old:
        if old.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого сообщения')
        return present_many(db, user, [old])[0]
    groups.writable(db, user, chat, employee)
    if body.reply_to_id: owned_message(db, user, chat.id, body.reply_to_id)
    files = list(db.scalars(files_query().where(File.tenant_id == user['tenant_id'], File.chat_id == chat.id,
        File.actor == user['id'], File.id.in_(body.file_ids)))) if body.file_ids else []
    if len(files) != len(body.file_ids): raise HTTPException(422, 'Выберите собственные загруженные файлы этой группы')
    if body.file_ids and db.scalar(select(FileLink.id).where(FileLink.tenant_id == user['tenant_id'], FileLink.file_id.in_(body.file_ids)).limit(1)):
        raise HTTPException(409, 'Файл уже прикреплён к сообщению')
    identity = str(uuid4())
    row = Message(id=identity, tenant_id=user['tenant_id'], chat_id=chat.id, actor=user['id'], author_id=employee.id, author_label=employee.name,
        text=body.text, reply_to_id=body.reply_to_id, seq=groups.emit(db, chat, 'message', identity), request_key=str(body.request_key), request_hash=fingerprint)
    db.add(row); db.flush()
    for index, identity in enumerate(body.file_ids): db.add(FileLink(tenant_id=user['tenant_id'], message_id=row.id, file_id=identity, position=index))
    db.flush(); revision(db, user, row)
    log(db, user, 'chat.message_sent', {'chat_id': chat.id, 'id': row.id, 'seq': row.seq})
    return present_many(db, user, [row])[0]


def edit(db, user, chat, employee, row, body):
    groups.writable(db, user, chat, employee)
    if row.actor != user['id'] and not (body.action == 'delete' and groups.leader(user)): raise HTTPException(403, 'Править можно только своё сообщение')
    if row.version != body.version: raise HTTPException(409, 'Сообщение изменилось; черновик сохранён в форме')
    if row.deleted: raise HTTPException(422, 'Сообщение уже удалено')
    has_files = db.scalar(select(FileLink.id).where(FileLink.tenant_id == row.tenant_id, FileLink.message_id == row.id).limit(1))
    if body.action == 'edit' and not body.text and not has_files: raise HTTPException(422, 'Сообщение не может быть пустым')
    row.text = body.text if body.action == 'edit' else row.text
    row.deleted = body.action == 'delete'; row.version += 1
    groups.emit(db, chat, 'message_changed', row.id); revision(db, user, row)
    log(db, user, 'chat.message_' + ('deleted' if row.deleted else 'edited'), {'chat_id': chat.id, 'id': row.id, 'version': row.version})
    return present_many(db, user, [row])[0]


def history(db, user, chat, before=None, around=None):
    cursor = chat.seq
    query = select(Message).where(Message.tenant_id == user['tenant_id'], Message.chat_id == chat.id)
    if around:
        anchor = owned_message(db, user, chat.id, around)
        left = list(db.scalars(query.where(Message.seq <= anchor.seq).order_by(Message.seq.desc()).limit(26)))
        right = list(db.scalars(query.where(Message.seq > anchor.seq).order_by(Message.seq).limit(25)))
        rows = list(reversed(left)) + right
    else:
        if before is not None: query = query.where(Message.seq < before)
        rows = list(reversed(list(db.scalars(query.order_by(Message.seq.desc()).limit(51)))))
        if len(rows) > 50: rows = rows[1:]
    earliest = rows[0].seq if rows else None
    has_more = bool(earliest and db.scalar(select(Message.id).where(Message.tenant_id == user['tenant_id'], Message.chat_id == chat.id, Message.seq < earliest).limit(1)))
    latest_seq = db.scalar(select(Message.seq).where(Message.tenant_id == user['tenant_id'], Message.chat_id == chat.id).order_by(Message.seq.desc()).limit(1))
    return {'items': present_many(db, user, rows), 'before_seq': earliest, 'has_more': has_more, 'cursor': cursor,
            'at_latest': not rows or rows[-1].seq == latest_seq}


def updates(db, user, chat, after, visible_ids=()):
    if after > chat.seq: raise HTTPException(409, 'Перечитайте историю группы')
    events = list(db.scalars(select(Event).where(Event.tenant_id == user['tenant_id'], Event.chat_id == chat.id, Event.seq > after).order_by(Event.seq).limit(101)))
    events, more = events[:100], len(events) > 100
    ids = {e.object_id for e in events if e.object_id}
    creation_seqs = [e.seq for e in events if e.kind == 'message']
    rows = list(db.scalars(select(Message).where(Message.tenant_id == user['tenant_id'], Message.chat_id == chat.id,
        (Message.id.in_(ids)) | (Message.seq.in_(creation_seqs)) |
        (Message.id.in_(visible_ids) & Message.reply_to_id.in_(ids))))) if events else []
    return {'items': present_many(db, user, rows), 'cursor': events[-1].seq if events else after,
            'settings_changed': any(e.kind == 'settings' for e in events), 'has_more': more}


def create_task(db, user, chat, employee, message, body):
    fingerprint = groups.digest({'chat_id': chat.id, 'message_id': message.id, 'body': body.model_dump(mode='json')})
    old = db.scalar(select(Origin).where(Origin.tenant_id == user['tenant_id'], Origin.actor == user['id'], Origin.request_key == str(body.request_key)))
    if old:
        if old.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другой задачи')
        can_read = db.scalar(query_visible_tasks(user).where(Task.id == old.task_id).with_only_columns(Task.id))
        return {'task_id': old.task_id, 'href': '/tasks/' + old.task_id if can_read else None, 'unchanged': True}
    groups.writable(db, user, chat, employee)
    if message.deleted: raise HTTPException(422, 'Нельзя создать задачу из удалённого сообщения')
    if message.version != body.message_version: raise HTTPException(409, 'Исходное сообщение изменилось; проверьте новую версию перед созданием задачи')
    target = groups.employee_rows(db, user['tenant_id'], [body.assignee_id])[0]
    if not groups.membership(db, user, chat.id, target.id): raise HTTPException(422, 'Исполнитель должен быть участником группы')
    from .role_policies import bases_for_codes
    from .access_policy_runtime import resolve
    target_context = resolve(db, {'id': target.subject or 'employee:'+target.id, 'tenant_id': user['tenant_id'], 'roles': target.roles})
    if body.role not in bases_for_codes(db, user['tenant_id'], target.roles) or 'tasks.write' not in target_context.permissions: raise HTTPException(422, 'Выберите рабочую роль исполнителя')
    due = datetime.combine(body.due_on, time(18), tzinfo=ZoneInfo('Europe/Moscow'))
    if due <= now().astimezone(ZoneInfo('Europe/Moscow')): raise HTTPException(422, 'Укажите будущий срок задачи')
    if due > now().astimezone(ZoneInfo('Europe/Moscow')) + timedelta(days=366): raise HTTPException(422, 'Срок задачи не должен превышать год')
    files = message_files(db, user['tenant_id'], [message.id]).get(message.id, [])
    by_id = {f['id']: f for f in files}
    if any(identity not in by_id for identity in body.file_ids): raise HTTPException(422, 'Файл не принадлежит выбранному сообщению')
    task = Task(tenant_id=user['tenant_id'], title=body.title, role=body.role, assignee_id=target.id, due_at=due, priority=body.priority, source='manual')
    db.add(task)
    record_created(db, task, mode='manual', source_kind='task.chat_creation', actor=user['id'])
    db.flush()
    snapshot = {'chat_title': chat.title, 'author': message.author_label, 'message_text': message.text, 'message_version': message.version,
        'sent_at': utc(message.created_at).isoformat(), 'task_title': body.title, 'file_ids': body.file_ids,
        'files': [{**by_id[identity], 'href': '/api/v2/chats/task-files/' + task.id + '/' + identity} for identity in body.file_ids]}
    db.add(Origin(tenant_id=user['tenant_id'], chat_id=chat.id, message_id=message.id, task_id=task.id, actor=user['id'],
        request_key=str(body.request_key), request_hash=fingerprint, snapshot=snapshot))
    groups.emit(db, chat, 'message_changed', message.id)
    log(db, user, 'chat.task_created', {'chat_id': chat.id, 'message_id': message.id, 'task_id': task.id, 'assignee_id': target.id})
    can_read = db.scalar(query_visible_tasks(user).where(Task.id == task.id).with_only_columns(Task.id))
    return {'task_id': task.id, 'href': '/tasks/' + task.id if can_read else None, 'unchanged': False}


def task_origin(db, user, task):
    row = db.scalar(select(Origin).where(Origin.tenant_id == user['tenant_id'], Origin.task_id == task.id))
    if not row: return None
    href = None
    try:
        groups.access(db, user, row.chat_id)
        href = '/chats?chat=' + row.chat_id + '&message=' + row.message_id
    except HTTPException as error:
        if error.status_code not in (403, 404): raise
    return {**row.snapshot, 'href': href}


def task_states(db, user, chat, identities):
    return [{'id': task_id, 'message_id': message_id, 'status': status} for message_id, task_id, status in db.execute(
        select(Origin.message_id, Origin.task_id, Task.status).join(Task, (Task.id == Origin.task_id) & (Task.tenant_id == Origin.tenant_id))
        .where(Origin.tenant_id == user['tenant_id'], Origin.chat_id == chat.id, Origin.message_id.in_(identities)))] if identities else []


def search(db, user, q, chat_id=None, offset=0):
    employee = groups.person(db, user)
    query = select(Message).join(Chat, (Chat.id == Message.chat_id) & (Chat.tenant_id == Message.tenant_id)).where(
        Message.tenant_id == user['tenant_id'], groups.visible(user, employee.id), Message.deleted.is_(False),
        contains_text(db, [Message.text], q))
    if chat_id:
        groups.access(db, user, chat_id); query = query.where(Message.chat_id == chat_id)
    rows = list(db.scalars(query.order_by(Message.created_at.desc(), Message.id).offset(offset).limit(51)))
    titles = dict(db.execute(select(Chat.id, Chat.title).where(Chat.tenant_id == user['tenant_id'], Chat.id.in_({m.chat_id for m in rows}))).all()) if rows else {}
    items = present_many(db, user, rows[:50])
    for item in items: item['chat_title'] = titles.get(item['chat_id'])
    return {'items': items, 'has_more': len(rows) > 50}
