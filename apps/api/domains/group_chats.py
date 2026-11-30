"""Private work groups, files and explicit tasks from message evidence."""
import hashlib
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..chat_schemas import EditChat, EditMessage, UploadFile
from ..services import group_chats as groups, chat_messages as messages, chat_files as files


def no_store(response: Response): response.headers['Cache-Control'] = 'no-store'


router = APIRouter(prefix='/v2/chats', tags=['group-chats'], dependencies=[Depends(no_store)])
compat_router = APIRouter(prefix='/v2/chats', tags=['group-chats'], dependencies=[Depends(no_store)])


def commit(db, operation):
    try:
        result = operation(); db.commit(); return result
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Запись сохраняется параллельно. Повторите тот же запрос или перечитайте версию.') from None


def download(row, inline=False):
    if row.size != len(row.data) or hashlib.sha256(row.data).hexdigest() != row.sha256: raise HTTPException(409, 'Файл повреждён')
    return Response(row.data, media_type=row.mime_type, headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'; sandbox", 'Content-Disposition': ('inline' if inline and row.mime_type in {'image/png', 'image/jpeg'} else 'attachment') + "; filename*=UTF-8''" + quote(row.file_name, safe='')})


@compat_router.get('/task-files/{task_id}/{file_id}')
def task_file(task_id: str, file_id: str, user=Depends(require('tasks.read')), db=Depends(db_session)):
    return download(files.task_file(db, user, task_id, file_id))


# The platform's stand scenario archives the chat it creates.
@compat_router.patch('/{chat_id}')
def settings(chat_id: str, body: EditChat, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: groups.settings(db, user, row, employee, body))


@router.patch('/{chat_id}/messages/{message_id}')
def edit(chat_id: str, message_id: str, body: EditMessage, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    message = messages.owned_message(db, user, row.id, message_id)
    return commit(db, lambda: messages.edit(db, user, row, employee, message, body))


@router.post('/{chat_id}/files', status_code=201)
def upload(chat_id: str, body: UploadFile, user=Depends(require('tasks.write')), db=Depends(db_session)):
    row, employee = groups.access(db, user, chat_id, lock=True)
    return commit(db, lambda: files.upload(db, user, row, employee, body))


@compat_router.get('/{chat_id}/files/{file_id}')
@router.get('/{chat_id}/files/{file_id}')
def file(chat_id: str, file_id: str, inline: bool = False, user=Depends(require('tasks.read')), db=Depends(db_session)):
    row, _ = groups.access(db, user, chat_id)
    return download(files.readable(db, user, row, file_id), inline)
