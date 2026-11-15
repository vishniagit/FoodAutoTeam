"""Private, immutable work documents. Chat and task downloads use separate ACLs."""
import base64
import binascii
import hashlib
import io
import zipfile
from fastapi import HTTPException
from sqlalchemy import select
from ..chat_models import ChatFile as File, ChatMessageFile as Link, ChatMessage as Message, ChatTaskOrigin as Origin
from ..models import Task
from .attachments import MAX_BYTES, MAX_ENCODED, decode_file
from . import group_chats as groups
from .task_visibility import query_visible_tasks

OFFICE = {'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ('.xlsx', 'xl/workbook.xml'),
          'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ('.docx', 'word/document.xml')}


def decode(name, mime, encoded):
    if mime not in OFFICE and mime != 'text/csv': return decode_file(name, mime, encoded)
    if not name or len(name) > 200 or name != name.strip() or any(c in name for c in '/\\:') or any(ord(c) < 32 or c in '\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069' for c in name):
        raise HTTPException(422, 'Нужно имя файла без пути и управляющих символов')
    extension = '.csv' if mime == 'text/csv' else OFFICE[mime][0]
    if not name.lower().endswith(extension): raise HTTPException(422, 'Тип и расширение файла не совпадают')
    if len(encoded) > MAX_ENCODED: raise HTTPException(413, 'Файл превышает 5 МБ')
    try: data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError): raise HTTPException(422, 'Некорректный файл') from None
    if not data or len(data) > MAX_BYTES: raise HTTPException(413, 'Нужен непустой файл до 5 МБ')
    try:
        if mime in OFFICE:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist(); names = {e.filename for e in entries}
                if len(entries) > 5000 or sum(e.file_size for e in entries) > 100 * 1024 * 1024: raise ValueError()
                if '[Content_Types].xml' not in names or OFFICE[mime][1] not in names: raise ValueError()
                if any(e.flag_bits & 1 or e.filename.startswith('/') or '..' in e.filename.split('/') or '\\' in e.filename or 'vbaproject' in e.filename.casefold() for e in entries): raise ValueError()
                if archive.testzip() is not None: raise ValueError()
        else:
            try: text = data.decode('utf-8-sig')
            except UnicodeError: text = data.decode('cp1251')
            if any(ord(c) < 32 and c not in '\t\n\r' for c in text): raise ValueError()
    except (ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise HTTPException(422, 'Содержимое не соответствует формату документа') from None
    return data, hashlib.sha256(data).hexdigest()


def metadata(row):
    return {'id': row.id, 'file_name': row.file_name, 'mime_type': row.mime_type, 'size': row.size,
            'href': '/api/v2/chats/' + row.chat_id + '/files/' + row.id}


def upload(db, user, chat, employee, body):
    fingerprint = groups.digest(body.model_dump(mode='json'))
    old = db.scalar(select(File).where(File.tenant_id == user['tenant_id'], File.actor == user['id'], File.request_key == str(body.request_key)))
    if old:
        if old.chat_id != chat.id or old.request_hash != fingerprint: raise HTTPException(409, 'Ключ загрузки уже использован')
        return metadata(old)
    groups.writable(db, user, chat, employee)
    data, digest = decode(body.file_name, body.mime_type, body.content_base64)
    row = File(tenant_id=user['tenant_id'], chat_id=chat.id, actor=user['id'], file_name=body.file_name, mime_type=body.mime_type,
        data=data, size=len(data), sha256=digest, request_key=str(body.request_key), request_hash=fingerprint)
    db.add(row); db.flush()
    from .audit import log
    log(db, user, 'chat.file_uploaded', {'id': row.id, 'chat_id': chat.id, 'sha256': row.sha256, 'size': row.size})
    return metadata(row)


def readable(db, user, chat, identity):
    row = db.scalar(select(File).where(File.tenant_id == user['tenant_id'], File.chat_id == chat.id, File.id == identity))
    if not row: raise HTTPException(404, 'Файл недоступен')
    attached = db.scalar(select(Link.id).join(Message, (Message.id == Link.message_id) & (Message.tenant_id == Link.tenant_id))
        .where(Link.tenant_id == user['tenant_id'], Link.file_id == row.id, Message.chat_id == chat.id, Message.deleted.is_(False)))
    if not attached and row.actor != user['id']: raise HTTPException(404, 'Файл недоступен')
    return row


def task_file(db, user, task_id, file_id):
    task = db.scalar(query_visible_tasks(user).where(Task.id == task_id))
    if not task: raise HTTPException(404, 'Задача недоступна')
    origin = db.scalar(select(Origin).where(Origin.tenant_id == user['tenant_id'], Origin.task_id == task.id))
    if not origin or file_id not in origin.snapshot['file_ids']: raise HTTPException(404, 'Файл не передан в эту задачу')
    row = db.scalar(select(File).where(File.tenant_id == user['tenant_id'], File.id == file_id, File.chat_id == origin.chat_id))
    if not row: raise HTTPException(404, 'Файл недоступен')
    return row
