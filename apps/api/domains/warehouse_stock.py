"""Warehouse stock uploads and the fulfillment provider's stock receiver."""
import base64
import binascii
import hashlib
import json
import secrets
from uuid import uuid4
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import now, Notification
from ..security import db_session, permissions, require
from ..services import onec_attempts as attempts, onec_stock as stock
from ..services.audit import log
from ..services.queue_health import utc
from ..warehouse_stock_models import IntegrationKey

router = APIRouter(tags=['warehouse-stock'])


class FileInput(BaseModel):
    filename: str = Field(default='', max_length=255)
    content_base64: str = Field(min_length=1, max_length=7*1024*1024)
    as_of: date | None = None
    dry_run: bool = True


class RowInput(BaseModel):
    warehouse: str = Field(default='', max_length=200, pattern=r'^[^\x00]*$')
    code: str = Field(min_length=1, max_length=64, pattern=r'^[^\x00]*$')
    name: str = Field(default='', max_length=500, pattern=r'^[^\x00]*$')
    quantity: Decimal = Field(ge=-10**9, le=10**9, max_digits=18, decimal_places=3)

    @field_validator('warehouse', 'code', 'name')
    @classmethod
    def valid_unicode(cls, value):
        try:
            value.encode('utf-8')
        except UnicodeEncodeError:
            raise ValueError('Недопустимый символ Unicode') from None
        return value


class RowsInput(BaseModel):
    as_of: date
    rows: list[RowInput] = Field(min_length=1, max_length=stock.MAX_ROWS)
    dry_run: bool = False


def run(db, user, items, as_of, **options):
    try:
        result = stock.load(db, user, items, as_of, **options)
        db.commit()
    except stock.StockError as error:
        db.rollback()
        raise HTTPException(409 if isinstance(error, stock.Stale) else 422, str(error)) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Остатки изменились во время загрузки; повторите') from None
    return result


@router.get('/v2/supply/warehouse')
def overview(user=Depends(require('catalog.read')), db=Depends(db_session)):
    return stock.overview(db, user['tenant_id'])


@router.post('/v2/supply/warehouse/file')
def upload(body: FileInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    """A report saved from 1C (.xls, .xlsx or text). Check with dry_run first, then load."""
    try:
        data = base64.b64decode(body.content_base64, validate=True)
        items, as_of, warnings = stock.parse(stock.file_rows(data, body.filename))
    except (ValueError, binascii.Error) as error:
        raise HTTPException(422, str(error) if isinstance(error, stock.StockError) else 'Файл не прочитан: нужен base64') from None
    return run(db, user, items, body.as_of or as_of, source='file', filename=body.filename, warnings=warnings, dry_run=body.dry_run)


@router.post('/v2/supply/warehouse/rows')
def rows(body: RowsInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    try: items = stock.normalized([r.model_dump() for r in body.rows])
    except stock.StockError as error: raise HTTPException(422, str(error)) from None
    return run(db, user, items, body.as_of, source='api', dry_run=body.dry_run)


SYSTEM = attempts.SYSTEM


def active_key(db, tenant):
    return db.scalar(select(IntegrationKey).where(IntegrationKey.tenant_id == tenant, IntegrationKey.system == SYSTEM, IntegrationKey.revoked_at.is_(None)))


@router.get('/settings/onec-stock')
def settings(user=Depends(require('integrations.read')), db=Depends(db_session)):
    key = active_key(db, user['tenant_id'])
    metadata = None
    if key:
        metadata = {'prefix': key.prefix, 'created_at': utc(key.created_at),
                    'last_used_at': utc(key.last_used_at) if key.last_used_at else None}
        if 'integrations.write' in permissions(user):
            metadata['created_by'] = key.created_by
    return {'path': '/api/integrations/onec/stock',
            'key': metadata,
            'key_active': key is not None,
            'last_load': stock.last_load(db, user['tenant_id']),
            'freshness': stock.freshness(db, user['tenant_id'])}


def key_notice(db, user, action):
    # Durable inbox notices only; delivery workers own all external calls.
    title = 'Склад фулфилмента: ' + ('выпущен новый ключ' if action == 'issued' else 'ключ отозван')
    reference = 'onec_stock:' + uuid4().hex
    for role in ('head', 'admin'):
        db.add(Notification(tenant_id=user['tenant_id'], kind='integration.key_' + action,
                            object_ref=reference, role=role, title=title))


@router.post('/settings/onec-stock/key')
def issue(user=Depends(require('integrations.write')), db=Depends(db_session)):
    """A new key, shown once; the previous one stops working."""
    stock.integration_lock(db, user['tenant_id'])
    if old := active_key(db, user['tenant_id']): old.revoked_at = now()
    value = 'onec_' + secrets.token_urlsafe(32)
    db.add(IntegrationKey(tenant_id=user['tenant_id'], system=SYSTEM, key_hash=hashlib.sha256(value.encode()).hexdigest(), prefix=value[:10], created_by=str(user['id'])[:200]))
    log(db, user, 'integration.key_issued', {'system': SYSTEM, 'prefix': value[:10], 'replaced': bool(old)})
    key_notice(db, user, 'issued')
    db.commit()
    return {'key': value, 'prefix': value[:10]}


@router.delete('/settings/onec-stock/key')
def revoke(user=Depends(require('integrations.write')), db=Depends(db_session)):
    stock.integration_lock(db, user['tenant_id'])
    key = active_key(db, user['tenant_id'])
    if not key: raise HTTPException(404, 'Ключ не выпущен')
    key.revoked_at = now()
    log(db, user, 'integration.key_revoked', {'system': SYSTEM, 'prefix': key.prefix})
    key_notice(db, user, 'revoked')
    db.commit()
    return {'ok': True}


class PushError(BaseModel):
    code: str
    detail: str


def push_schema():
    schema = RowsInput.model_json_schema()
    schema['properties']['rows']['items'] = schema.pop('$defs')['RowInput']
    return {'requestBody': {'required': True, 'content': {'application/json': {'schema': schema}}}}


async def push_bytes(request: Request):
    return await request.body()


def validation_reason(error):
    location = error.errors(include_input=False, include_context=False, include_url=False)[0]['loc']
    if location == ('as_of',):
        return 'Укажите дату остатков в поле as_of в формате ГГГГ-ММ-ДД'
    if location == ('rows',):
        return f'Передайте непустой массив rows, до {stock.MAX_ROWS} строк'
    if location == ('dry_run',):
        return 'В поле dry_run передайте true или false'
    if len(location) >= 2 and location[0] == 'rows':
        field = location[2] if len(location) > 2 else ''
        rules = {'code': 'укажите артикул строкой длиной до 64 символов',
                 'quantity': 'укажите количество от −1 млрд до 1 млрд с точностью до трёх знаков',
                 'warehouse': 'укажите название склада строкой до 200 символов',
                 'name': 'укажите название товара строкой до 500 символов'}
        return f'Строка {location[1]+1}: ' + rules.get(field, 'передайте объект с полями code и quantity')
    return 'Ожидается JSON-объект с полями as_of и rows'


@router.post(attempts.PATH, response_model=dict[str, Any], openapi_extra=push_schema(), responses={
    status: {'model': PushError} for status in (400, 401, 403, 404, 409, 413, 415, 422, 429, 503)
})
def from_onec(request: Request, raw: bytes = Depends(push_bytes),
              key: str = Header(default='', alias='X-Integration-Key'), db=Depends(db_session)):
    credential = attempts.find_key(db, key)
    attempts.lock_scope(db, credential)
    metadata = {'size_bytes': len(raw)}
    if credential:
        db.refresh(credential)  # Rotation or revocation may have completed while we waited.

    def finish(status, code, reason, result=None):
        attempts.record(db, credential, status, code, reason, **metadata)
        db.commit()
        if result is not None:
            return {**result, 'code': code, 'message': reason}
        return attempts.error(status, code, reason)

    if not key:
        return finish(401, 'missing_key', 'Нужен заголовок X-Integration-Key')
    if credential and credential.revoked_at:
        return finish(401, 'revoked_key', 'Ключ отозван. Запросите действующий ключ у администратора')
    if not credential:
        if len(key) <= 200 and not db.scalar(select(IntegrationKey.id).where(
                IntegrationKey.system == SYSTEM, IntegrationKey.revoked_at.is_(None)).limit(1)):
            return finish(404, 'receiver_unconfigured', 'Приём остатков по API не настроен')
        return finish(401, 'invalid_key', 'Неверный ключ интеграции')

    credential.last_used_at = now()
    media = request.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if ((media and not (media == 'application/json' or (media.startswith('application/') and media.endswith('+json'))))
            or request.headers.get('content-encoding', 'identity').strip().lower() != 'identity'):
        return finish(415, 'unsupported_media_type', 'Отправьте JSON в UTF-8 без сжатия с Content-Type: application/json')
    try:
        value = json.loads(raw, parse_float=Decimal)
    except UnicodeDecodeError:
        return finish(422, 'invalid_encoding', 'JSON должен быть в кодировке UTF-8')
    except (ValueError, RecursionError):
        return finish(422, 'invalid_json', 'Не удалось прочитать JSON. Проверьте синтаксис и кодировку UTF-8')
    if isinstance(value, dict):
        if isinstance(value.get('rows'), list):
            metadata['row_count'] = len(value['rows'])
        if isinstance(value.get('as_of'), str):
            try:
                metadata['as_of'] = date.fromisoformat(value['as_of'])
            except ValueError:
                pass
    try:
        body = RowsInput.model_validate(value)
    except ValidationError as error:
        return finish(422, 'invalid_fields', validation_reason(error))
    metadata['as_of'] = body.as_of
    user = {'id': 'integration:onec', 'tenant_id': credential.tenant_id, 'roles': [], 'demo': False}
    try:
        with db.begin_nested():
            items = stock.normalized([row.model_dump() for row in body.rows])
            result = stock.load(db, user, items, body.as_of, source='integration', dry_run=body.dry_run)
            if not body.dry_run and not result.get('historical_replay'):
                stock.received(db, credential.tenant_id)
    except stock.FutureDate:
        return finish(422, 'future_date', 'Дата остатков не может быть в будущем по московскому времени')
    except stock.Stale as error:
        return finish(409, 'older_snapshot', str(error))
    except stock.StockError as error:
        return finish(422, 'invalid_stock', error.safe_reason)
    except IntegrityError:
        return finish(409, 'snapshot_conflict', 'Остатки изменились во время загрузки. Повторите отправку')

    if body.dry_run:
        return finish(200, 'dry_run', 'Проверка прошла. Снимок не записан', result)
    if result['unchanged']:
        return finish(200, 'already_received', 'Этот снимок уже получен', result)
    if result['warnings']:
        return finish(200, 'received_with_warnings', 'Снимок получен с предупреждениями', result)
    return finish(200, 'received', 'Снимок получен', result)


class FreshnessInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0, strict=True)
    warning_hours: int = Field(default=24, ge=1, le=720, strict=True)
    task_hours: int = Field(default=48, ge=1, le=1440, strict=True)
    notification_role: Literal['buyer', 'head', 'admin'] = 'buyer'

    @model_validator(mode='after')
    def ordered(self):
        if self.task_hours <= self.warning_hours:
            raise ValueError('Задача должна создаваться позже предупреждения')
        return self


@router.put('/settings/onec-stock/freshness')
def save_freshness(body: FreshnessInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    row = stock.monitor_settings(db, user['tenant_id'], create=True, expected_version=body.version)
    if row.notification_role != body.notification_role:
        from ..models import Task
        for task in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'],
                Task.source == 'onec_stock_stale', Task.status.not_in(['done', 'cancelled'])).with_for_update()):
            previous_role = task.role
            task.role = body.notification_role
            task.assignee_id = None
            task.version += 1
            log(db, user, 'integration.onec_freshness_task_rerouted', {'id': task.id, 'before': previous_role, 'after': task.role})
    row.warning_hours = body.warning_hours; row.task_hours = body.task_hours
    row.notification_role = body.notification_role
    row.version = body.version+1
    log(db, user, 'integration.onec_freshness_updated', body.model_dump())
    db.commit()
    return stock.monitor_dict(row)
