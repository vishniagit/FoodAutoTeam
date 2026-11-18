"""Work-group membership, personal unread state and durable per-group cursors."""
from ..security import effective_roles
import hashlib
import json
from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select, update
from ..chat_models import GroupChat as Chat, ChatMember as Member, ChatRead as Read, ChatMessage as Message, ChatEvent as Event
from ..workspace_models import Employee
from ..security import permissions
from .audit import log
from .search import contains_text
from .sla import utc


def digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def leader(user): return bool(effective_roles(user) & {'head', 'admin'})


def person(db, user):
    row = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'], Employee.active.is_(True)))
    if not row: raise HTTPException(403, 'Для чатов нужен личный вход, связанный с активным сотрудником')
    return row


def membership(db, user, chat_id, employee_id):
    return db.scalar(select(Member).where(Member.tenant_id == user['tenant_id'], Member.chat_id == chat_id,
        Member.employee_id == employee_id, Member.active.is_(True)))


def visible(user, employee_id):
    if leader(user): return Chat.tenant_id == user['tenant_id']
    return (Chat.tenant_id == user['tenant_id']) & exists(select(Member.id).where(Member.tenant_id == user['tenant_id'],
        Member.chat_id == Chat.id, Member.employee_id == employee_id, Member.active.is_(True)))


def access(db, user, identity, *, lock=False):
    employee = person(db, user)
    row = db.scalar(select(Chat).where(Chat.id == identity, visible(user, employee.id)).with_for_update() if lock else
                    select(Chat).where(Chat.id == identity, visible(user, employee.id)))
    if not row: raise HTTPException(404, 'Рабочая группа недоступна')
    if lock:
        # Serializes membership, messages and reads on SQLite as well as PostgreSQL.
        db.execute(update(Chat).where(Chat.id == row.id, Chat.tenant_id == user['tenant_id']).values(seq=Chat.seq, updated_at=Chat.updated_at))
        db.refresh(row)
        if not leader(user) and not membership(db, user, row.id, employee.id): raise HTTPException(404, 'Рабочая группа недоступна')
    return row, employee


def writable(db, user, row, employee):
    if 'tasks.write' not in permissions(user): raise HTTPException(403, 'Нет права отправлять сообщения')
    if not membership(db, user, row.id, employee.id): raise HTTPException(403, 'Вступите в группу для отправки сообщений')
    if row.archived: raise HTTPException(422, 'Группа в архиве; переписка доступна только для чтения')


def emit(db, row, kind, identity=None):
    row.seq += 1
    db.add(Event(tenant_id=row.tenant_id, chat_id=row.id, seq=row.seq, kind=kind, object_id=identity))
    return row.seq


def employee_rows(db, tenant, ids):
    if len(ids) != len(set(ids)): raise HTTPException(422, 'Участник повторяется')
    rows = list(db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.id.in_(ids), Employee.active.is_(True), Employee.subject.is_not(None)))) if ids else []
    if len(rows) != len(ids): raise HTTPException(422, 'Выберите активных сотрудников с личным входом')
    return rows


def create(db, user, body):
    employee = person(db, user)
    fingerprint = digest(body.model_dump(mode='json'))
    old = db.scalar(select(Chat).where(Chat.tenant_id == user['tenant_id'], Chat.creator == user['id'], Chat.request_key == str(body.request_key)))
    if old:
        if old.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другой группы')
        access(db, user, old.id)
        return detail(db, user, old)
    if len({employee.id, *body.member_ids}) > 100: raise HTTPException(422, 'В группе может быть до 100 участников')
    selected = employee_rows(db, user['tenant_id'], body.member_ids)
    row = Chat(tenant_id=user['tenant_id'], title=body.title, creator=user['id'], owner_id=employee.id,
        request_key=str(body.request_key), request_hash=fingerprint)
    db.add(row); db.flush()
    for identity in {employee.id, *(e.id for e in selected)}:
        db.add(Member(tenant_id=user['tenant_id'], chat_id=row.id, employee_id=identity))
    emit(db, row, 'settings'); db.flush()
    log(db, user, 'chat.created', {'id': row.id, 'member_count': len({employee.id, *body.member_ids})})
    return detail(db, user, row)


def settings(db, user, row, employee, body):
    if 'tasks.write' not in permissions(user) or not (leader(user) or row.owner_id == employee.id): raise HTTPException(403, 'Состав группы меняет её создатель или руководитель')
    if row.version != body.version: raise HTTPException(409, 'Настройки группы изменились; введённые значения сохранены в форме')
    employee_rows(db, user['tenant_id'], body.member_ids)
    if body.owner_id not in body.member_ids: raise HTTPException(422, 'Владелец должен оставаться участником группы')
    members = {m.employee_id: m for m in db.scalars(select(Member).where(Member.tenant_id == row.tenant_id, Member.chat_id == row.id))}
    for identity, member in members.items(): member.active = identity in body.member_ids
    for identity in set(body.member_ids) - members.keys(): db.add(Member(tenant_id=row.tenant_id, chat_id=row.id, employee_id=identity))
    row.title, row.owner_id, row.archived = body.title, body.owner_id, body.archived
    row.version += 1; emit(db, row, 'settings'); db.flush()
    log(db, user, 'chat.settings_changed', {'id': row.id, 'version': row.version, 'archived': row.archived, 'member_ids': body.member_ids})
    # The owner may transfer the group and remove themself; return only saved metadata.
    return {'id': row.id, 'version': row.version}


def join(db, user, row, employee):
    if not leader(user): raise HTTPException(403, 'Добавить в группу может её владелец')
    old = db.scalar(select(Member).where(Member.tenant_id == row.tenant_id, Member.chat_id == row.id, Member.employee_id == employee.id))
    if not old or not old.active:
        count = db.scalar(select(func.count()).select_from(Member).where(Member.tenant_id == row.tenant_id, Member.chat_id == row.id, Member.active.is_(True)))
        if count >= 100: raise HTTPException(422, 'В группе может быть до 100 участников')
    if not old: db.add(Member(tenant_id=row.tenant_id, chat_id=row.id, employee_id=employee.id))
    elif old.active: return {'ok': True}
    else: old.active = True
    row.version += 1; emit(db, row, 'settings'); log(db, user, 'chat.joined', {'id': row.id})
    return {'ok': True}


def leave(db, user, row, employee):
    if row.owner_id == employee.id: raise HTTPException(422, 'Перед выходом передайте группу другому участнику')
    member = membership(db, user, row.id, employee.id)
    if member:
        member.active = False; row.version += 1; emit(db, row, 'settings'); log(db, user, 'chat.left', {'id': row.id})
    return {'ok': True}


def receipt(db, user, row):
    result = db.scalar(select(Read).where(Read.tenant_id == user['tenant_id'], Read.chat_id == row.id, Read.actor == user['id']))
    if not result:
        result = Read(tenant_id=user['tenant_id'], chat_id=row.id, actor=user['id']); db.add(result); db.flush()
    return result


def mark_read(db, user, row, seq):
    message = db.scalar(select(Message.id).where(Message.tenant_id == row.tenant_id, Message.chat_id == row.id, Message.seq == seq))
    if not message: raise HTTPException(422, 'Показанное сообщение не принадлежит группе')
    read = receipt(db, user, row)
    read.last_read_seq = max(read.last_read_seq, seq)
    return {'ok': True, 'last_read_seq': read.last_read_seq}


def view(db, user, row, employee):
    member = membership(db, user, row.id, employee.id)
    read = db.scalar(select(Read).where(Read.tenant_id == row.tenant_id, Read.chat_id == row.id, Read.actor == user['id']))
    last = db.scalar(select(Message).where(Message.tenant_id == row.tenant_id, Message.chat_id == row.id).order_by(Message.seq.desc()).limit(1))
    unread = db.scalar(select(func.count()).select_from(Message).where(Message.tenant_id == row.tenant_id, Message.chat_id == row.id,
        Message.actor != user['id'], Message.deleted.is_(False), Message.seq > (read.last_read_seq if read else 0))) if member else 0
    return {'id': row.id, 'title': row.title, 'owner_id': row.owner_id, 'archived': row.archived, 'version': row.version,
        'last_event_seq': row.seq, 'joined': bool(member), 'muted': read.muted if read else False, 'unread_count': unread,
        'last_read_seq': read.last_read_seq if read else 0,
        'last_message': {'text': 'Сообщение удалено' if last.deleted else last.text[:180] or 'Файл', 'at': utc(last.created_at).isoformat(), 'author': last.author_label} if last else None,
        'can_manage': 'tasks.write' in permissions(user) and (leader(user) or row.owner_id == employee.id),
        'can_send': bool(member) and not row.archived and 'tasks.write' in permissions(user), 'can_join': leader(user) and not member}


def detail(db, user, row):
    employee = person(db, user)
    # Capture the event cursor before reading related records; later events replay safely.
    result = view(db, user, row, employee)
    result['members'] = [{'id': e.id, 'name': e.name, 'roles': e.roles, 'active': e.active and bool(e.subject)} for e in db.scalars(select(Employee).join(Member,
        (Member.employee_id == Employee.id) & (Member.tenant_id == Employee.tenant_id)).where(Member.tenant_id == row.tenant_id,
        Member.chat_id == row.id, Member.active.is_(True)).order_by(Employee.name))]
    return result


def listing(db, user, q='', scope='mine', archived=False, offset=0):
    employee = person(db, user)
    query = select(Chat).where(visible(user, employee.id))
    if scope != 'all' or not leader(user):
        query = query.where(exists(select(Member.id).where(Member.tenant_id == user['tenant_id'], Member.chat_id == Chat.id, Member.employee_id == employee.id, Member.active.is_(True))))
    if not archived: query = query.where(Chat.archived.is_(False))
    if q: query = query.where(contains_text(db, [Chat.title], q))
    rows = list(db.scalars(query.order_by(Chat.updated_at.desc(), Chat.id).offset(offset).limit(51)))
    return {'items': [view(db, user, row, employee) for row in rows[:50]], 'has_more': len(rows) > 50, 'leader': leader(user), 'employee_id': employee.id}


def summary(db, user):
    employee = person(db, user)
    chats = select(Chat.id).join(Member, (Member.chat_id == Chat.id) & (Member.tenant_id == Chat.tenant_id)).where(
        Chat.tenant_id == user['tenant_id'], Member.employee_id == employee.id, Member.active.is_(True), Chat.archived.is_(False))
    count = db.scalar(select(func.count()).select_from(Message).outerjoin(Read, (Read.tenant_id == Message.tenant_id) & (Read.chat_id == Message.chat_id) & (Read.actor == user['id']))
        .where(Message.tenant_id == user['tenant_id'], Message.chat_id.in_(chats), Message.actor != user['id'], Message.deleted.is_(False),
               Message.seq > func.coalesce(Read.last_read_seq, 0), or_(Read.muted.is_(False), Read.id.is_(None))))
    return {'unread_count': count}
