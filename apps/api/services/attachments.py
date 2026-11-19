from ..security import effective_roles
import base64
import binascii
import hashlib
import re
import struct
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Task
from ..sample_models import SupplierSample
from ..contract_models import SupplierContract
from ..workspace_models import PurchaseOrder, QualityDocument, ContentCard
from ..security import permissions
from .task_access import can_work

MAX_BYTES = 5 * 1024 * 1024
MAX_ENCODED = 4 * ((MAX_BYTES + 2) // 3)
SPECS = {'sample': (SupplierSample, 'samples'), 'contract': (SupplierContract, 'suppliers'),
         'quality_claim': (Task, 'procurement'), 'quality_document': (QualityDocument, 'compliance'), 'content_card': (ContentCard, 'content')}
EXTENSIONS = {'application/pdf': ('.pdf',), 'image/png': ('.png',),
              'image/jpeg': ('.jpg', '.jpeg'), 'text/plain': ('.txt',)}


def can_upload(db, user, kind, row, *, identity=None):
    if kind == 'supplier_idea_offer': return False  # Write through the atomic PP2 upload route.
    if kind == 'task':
        return 'tasks.write' in permissions(user) and row.status not in {'done', 'cancelled'} and can_work(db, row, user)
    if kind == 'discussion_message':
        from ..discussion_models import DiscussionMessage
        from ..domains.discussions import WRITE
        message = db.scalar(select(DiscussionMessage).where(DiscussionMessage.id == identity, DiscussionMessage.tenant_id == user['tenant_id']))
        return bool(message and message.actor == user['id'] and WRITE[message.object_type] in permissions(user))
    if kind in {'product', 'approval'}:
        from ..domains.discussions import WRITE
        return WRITE[kind] in permissions(user)
    if kind == 'cash_operation': return 'finance.write' in permissions(user)
    if kind == 'pnl_month': return 'finance.write' in permissions(user) and row.status != 'closed'
    if kind == 'quality_document': return False
    if kind == 'content_card': return 'content.write' in permissions(user)
    if SPECS[kind][1] + '.write' not in permissions(user): return False
    if kind == 'contract': return row.status not in {'approved', 'signed'}
    if kind == 'sample':
        return row.status not in {'accepted', 'rejected'} and bool(effective_roles(user) & {'head', 'admin', 'product_manager'} or
            can_work(db, Task(role='buyer', assignee_id=row.assignee_id), user))
    return row.status not in {'done', 'cancelled'} and can_work(db, row, user)


def parent(db, user, kind, identity, write=False):
    if kind == 'supplier_idea_offer':
        from . import supplier_idea_offers as offers
        offers.guard(user, 'private')
        if write:
            raise HTTPException(403, 'Загружайте КП через карточку запроса')
        return offers.get_offer(db, user, identity)
    if kind in {'task', 'product', 'approval', 'discussion_message'}:
        from ..domains.discussions import visible_object
        if kind == 'discussion_message':
            from ..discussion_models import DiscussionMessage
            message = db.scalar(select(DiscussionMessage).where(DiscussionMessage.id == identity, DiscussionMessage.tenant_id == user['tenant_id']))
            if not message: raise HTTPException(404, 'Комментарий не найден')
            row = visible_object(db, user, message.object_type, message.object_id)
            if write and message.actor != user['id']: raise HTTPException(403, 'Файл добавляет автор комментария')
            if write:
                from ..domains.discussions import WRITE
                if WRITE[message.object_type] not in permissions(user): raise HTTPException(403)
        else:
            row = visible_object(db, user, kind, identity)
            if write and not can_upload(db, user, kind, row): raise HTTPException(403, 'Нет прав на добавление вложения')
        if write:
            # Lock the same parent used by its ordinary writers and reload its CAS version.
            db.refresh(row, with_for_update=True)
            if kind == 'discussion_message': visible_object(db, user, message.object_type, message.object_id)
            if kind != 'discussion_message' and not can_upload(db, user, kind, row): raise HTTPException(403, 'Нет прав на добавление вложения')
        return row
    if kind == 'cash_operation':
        from .cash_ledger import owned
        if 'finance.' + ('write' if write else 'read') not in permissions(user): raise HTTPException(403)
        row = owned(db, user, identity)
        if write:
            from .pnl_period_lock import assert_entry_open
            assert_entry_open(db, user['tenant_id'], row)
        return row
    if kind == 'pnl_month':
        from ..pnl_models import PnlMonth
        if 'finance.' + ('write' if write else 'read') not in permissions(user): raise HTTPException(403)
        query = select(PnlMonth).where(PnlMonth.id == identity, PnlMonth.tenant_id == user['tenant_id'])
        row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if write else query)
        if not row: raise HTTPException(404, 'Месяц P&L не найден')
        if write and row.status == 'closed': raise HTTPException(422, 'Месяц закрыт; документы добавляются после открытия корректировки')
        return row
    if kind not in SPECS: raise HTTPException(404, 'Тип вложения не найден')
    model, domain = SPECS[kind]
    if domain + ('.write' if write else '.read') not in permissions(user): raise HTTPException(403)
    query = select(model).where(model.id == identity, model.tenant_id == user['tenant_id'])
    if write: query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if not row or kind == 'quality_claim' and row.source != 'quality_claim': raise HTTPException(404, 'Объект не найден')
    if kind == 'quality_claim':
        linked = db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.id == row.object_ref,
            PurchaseOrder.tenant_id == user['tenant_id']))
        if not linked: raise HTTPException(404, 'Заказ претензии не найден')
    if write and (kind == 'contract' and row.status in {'approved', 'signed'} or
            kind == 'sample' and row.status in {'accepted', 'rejected'} or
            kind == 'quality_claim' and row.status in {'done', 'cancelled'}):
        raise HTTPException(422, 'Объект завершён или утверждён; новые вложения недоступны')
    if write and not can_upload(db, user, kind, row): raise HTTPException(403, 'Вложения добавляет ответственный сотрудник')
    return row


def validate_jpeg(data):
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'): raise ValueError()
    pos = 2; found_frame = found_scan = False
    while pos < len(data):
        if data[pos] != 255: raise ValueError()
        while pos < len(data) and data[pos] == 255: pos += 1
        if pos >= len(data): raise ValueError()
        marker = data[pos]; pos += 1
        if marker == 0xd9:
            if pos != len(data) or not found_frame or not found_scan: raise ValueError()
            return
        if marker in (0, 0xd8) or 0xd0 <= marker <= 0xd7: raise ValueError()
        size = int.from_bytes(data[pos:pos+2], 'big')
        if size < 2 or pos + size > len(data): raise ValueError()
        segment = data[pos+2:pos+size]; pos += size
        if marker in (0xc0, 0xc1, 0xc2):
            if len(segment) < 6: raise ValueError()
            depth, height, width, components = struct.unpack('>BHHB', segment[:6])
            if depth != 8 or not 1 <= width <= 4096 or not 1 <= height <= 4096 or width*height > 4000000 or components not in (1, 3, 4) or len(segment) != 6+components*3: raise ValueError()
            found_frame = True
        if marker == 0xda:
            if not found_frame or len(segment) < 6 or len(segment) != 1+segment[0]*2+3: raise ValueError()
            found_scan = True
            while pos < len(data):
                if data[pos] != 255: pos += 1; continue
                start = pos
                while pos < len(data) and data[pos] == 255: pos += 1
                if pos >= len(data): raise ValueError()
                if data[pos] == 0 or 0xd0 <= data[pos] <= 0xd7: pos += 1; continue
                pos = start; break
    raise ValueError()


def decode_file(name, mime, encoded, *, max_bytes=MAX_BYTES):
    if name != name.strip() or not name or any(c in name for c in '/\\:') or any(ord(c) < 32 or c in '\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069' for c in name):
        raise HTTPException(422, 'Нужно имя файла без пути и управляющих символов')
    if mime not in EXTENSIONS or not name.lower().endswith(EXTENSIONS[mime]): raise HTTPException(422, 'Тип и расширение файла должны совпадать: PDF, PNG, JPEG или TXT')
    if len(encoded) > 4*((max_bytes+2)//3): raise HTTPException(413, f'Файл превышает {max_bytes//1024//1024} МБ')
    try: data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError): raise HTTPException(422, 'Некорректный base64')
    if not data or len(data) > max_bytes: raise HTTPException(413 if data else 422, f'Нужен непустой файл до {max_bytes//1024//1024} МБ')
    try:
        if mime == 'image/png':
            from ..domains.design import png_info
            png_info(data, max_bytes=max_bytes)
        elif mime == 'image/jpeg': validate_jpeg(data)
        elif mime == 'application/pdf':
            if not re.match(rb'%PDF-(?:1\.[0-7]|2\.0)[\r\n]', data) or not data.rstrip().endswith(b'%%EOF') or not re.search(rb'/Type\s*/Catalog\b', data): raise ValueError()
            offsets = re.findall(rb'startxref\s+(\d+)\s+%%EOF', data)
            if not offsets: raise ValueError()
            offset = int(offsets[-1])
            if offset >= len(data) or not (data[offset:].startswith(b'xref') or re.match(rb'\d+\s+\d+\s+obj', data[offset:])): raise ValueError()
        else:
            text = data.decode('utf-8')
            if any(ord(c) < 32 and c not in '\t\n\r' for c in text) or re.match(r'\s*(?:<!doctype\s+html|<html|<svg)', text, re.I): raise ValueError()
    except (ValueError, UnicodeError, struct.error): raise HTTPException(422, 'Содержимое не соответствует заявленному формату')
    return data, hashlib.sha256(data).hexdigest()
