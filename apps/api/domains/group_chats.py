"""Private work groups, files and explicit tasks from message evidence."""
import hashlib
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require, permissions
from ..workspace_models import Employee
from ..chat_models import ChatRevision, ChatRead
from ..chat_schemas import CreateChat, EditChat, SendMessage, EditMessage, ReadChat, MuteChat, UploadFile, MessageTask
from ..services import group_chats as groups, chat_messages as messages, chat_files as files
from ..services.search import contains_text
from ..services.sla import utc


def no_store(response: Response): response.headers['Cache-Control'] = 'no-store'


router = APIRouter(prefix='/v2/chats', tags=['group-chats'], dependencies=[Depends(no_store)])


def commit(db, operation):
    try:
        result = operation(); db.commit(); return result
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Запись сохраняется параллельно. Повторите тот же запрос или перечитайте версию.') from None


@router.get('/identity')
def identity(user=Depends(require('tasks.read')), db=Depends(db_session)):
    try: employee = groups.person(db, user)
    except HTTPException: return {'available': False, 'reason': 'Для чатов свяжите личный вход с активным сотрудником', 'can_create': False}
    return {'available': True, 'employee_id': employee.id, 'name': employee.name, 'leader': groups.leader(user),
            'can_create': 'tasks.write' in permissions(user) and 'team.read' in permissions(user)}


@router.get('/summary')
def summary(user=Depends(require('tasks.read')), db=Depends(db_session)):
    try: return {'available': True, **groups.summary(db, user)}
    except HTTPException as error:
        if error.status_code != 403: raise
        return {'available': False, 'unread_count': 0}


@router.get('/people')
def people(q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000), user=Depends(require('team.read')), db=Depends(db_session)):
    groups.person(db, user)
    query = select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.active.is_(True), Employee.subject.is_not(None))
    if q: query = query.where(contains_text(db, [Employee.name], q))
    rows = list(db.scalars(query.order_by(Employee.name, Employee.id).offset(offset).limit(51)))
    return {'items': [{'id': e.id, 'name': e.name, 'roles': e.roles, 'active': True} for e in rows[:50]], 'has_more': len(rows) > 50}


@router.get('/search')
def search(q: str = Query(min_length=2, max_length=120), chat_id: str | None = Query(None, max_length=64), offset: int = Query(0, ge=0, le=100000), user=Depends(require('tasks.read')), db=Depends(db_session)):
    return messages.search(db, user, q, chat_id, offset)


@router.get('')
def listing(q: str = Query('', max_length=120), scope: str = Query('mine', pattern='^(mine|all)$'), archived: bool = False,
            offset: int = Query(0, ge=0, le=100000), user=Depends(require('tasks.read')), db=Depends(db_session)):
    return groups.listing(db, user, q, scope, archived, offset)


@router.post('', status_code=201)
def create(body: CreateChat, user=Depends(require('tasks.write')), db=Depends(db_session)):
    if 'team.read' not in permissions(user): raise HTTPException(403, 'Нет доступа к выбору участников')
    return commit(db, lambda: groups.create(db, user, body))


def download(row, inline=False):
    if row.size != len(row.data) or hashlib.sha256(row.data).hexdigest() != row.sha256: raise HTTPException(409, 'Файл повреждён')
    return Response(row.data, media_type=row.mime_type, headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'; sandbox", 'Content-Disposition': ('inline' if inline and row.mime_type in {'image/png', 'image/jpeg'} else 'attachment') + "; filename*=UTF-8''" + quote(row.file_name, safe='')})


@router.get('/task-files/{task_id}/{file_id}')
def task_file(task_id: str, file_id: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    return download(files.task_file(db, user, task_id, file_id))


@router.get('/{chat_id}')
def detail(chat_id: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id)
    return groups.detail(db, user, row)


@router.patch('/{chat_id}')
def settings(chat_id: str, body: EditChat, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: groups.settings(db, user, row, employee, body))


@router.post('/{chat_id}/join')
def join(chat_id: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: groups.join(db, user, row, employee))


@router.post('/{chat_id}/leave')
def leave(chat_id: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: groups.leave(db, user, row, employee))


@router.post('/{chat_id}/read')
def read(chat_id: str, body: ReadChat, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: groups.mark_read(db, user, row, body.last_message_seq))


@router.post('/{chat_id}/mute')
def mute(chat_id: str, body: MuteChat, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id, lock=True)
    def save():
        receipt = groups.receipt(db, user, row); receipt.muted = body.muted
        return {'muted': receipt.muted}
    return commit(db, save)


@router.get('/{chat_id}/messages')
def history(chat_id: str, before_seq: int | None = Query(None, ge=1), around: str | None = Query(None, max_length=64), user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id)
    return messages.history(db, user, row, before_seq, around)


@router.get('/{chat_id}/updates')
def updates(chat_id: str, after_seq: int = Query(ge=0), message_ids: str = Query('', max_length=6500), user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id)
    identities = message_ids.split(',') if message_ids else []
    if len(identities) > 100: raise HTTPException(422, 'Показано слишком много сообщений')
    result = messages.updates(db, user, row, after_seq, identities)
    result['task_states'] = messages.task_states(db, user, row, identities)
    return result


@router.post('/{chat_id}/messages', status_code=201)
def send(chat_id: str, body: SendMessage, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: messages.send(db, user, row, employee, body))


@router.patch('/{chat_id}/messages/{message_id}')
def edit(chat_id: str, message_id: str, body: EditMessage, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    message = messages.owned_message(db, user, row.id, message_id)
    return commit(db, lambda: messages.edit(db, user, row, employee, message, body))


@router.get('/{chat_id}/messages/{message_id}/history')
def revisions(chat_id: str, message_id: str, offset: int = Query(0, ge=0, le=100000), user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id)
    message = messages.owned_message(db, user, row.id, message_id)
    if message.actor != user['id'] and not groups.leader(user): raise HTTPException(403, 'Историю видят автор и руководитель')
    rows = list(db.scalars(select(ChatRevision).where(ChatRevision.tenant_id == user['tenant_id'], ChatRevision.message_id == message.id)
        .order_by(ChatRevision.version.desc()).offset(offset).limit(51)))
    return {'items': [{'version': r.version, 'created_at': utc(r.created_at), **r.snapshot} for r in rows[:50]], 'has_more': len(rows) > 50}


@router.post('/{chat_id}/messages/{message_id}/tasks', status_code=201)
def create_task(chat_id: str, message_id: str, body: MessageTask, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    message = messages.owned_message(db, user, row.id, message_id)
    return commit(db, lambda: messages.create_task(db, user, row, employee, message, body))


@router.post('/{chat_id}/files', status_code=201)
def upload(chat_id: str, body: UploadFile, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: files.upload(db, user, row, employee, body))


@router.get('/{chat_id}/files/{file_id}')
def file(chat_id: str, file_id: str, inline: bool = False, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id)
    return download(files.readable(db, user, row, file_id), inline)
