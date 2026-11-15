"""Own warehouse stock from 1C: file upload, rows over the API and a key for 1C itself.

1C calls POST /integrations/onec/stock with the header X-Integration-Key. The key
is issued in Settings → «Фулфилмент: остатки»; only its SHA-256 is kept, and the
key's organization is where the stock loads. Without an active key the
endpoint answers 404; a previously issued but revoked key answers 401.
"""
import base64
import binascii
import hashlib
import secrets
from uuid import uuid4
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import now, Notification
from ..security import db_session, require, permissions
from ..services import onec_stock as stock
from ..services.audit import log
from ..warehouse_stock_models import IntegrationKey, WarehouseStockSnapshot as Snapshot

router = APIRouter(tags=['warehouse-stock'])


class FileInput(BaseModel):
    filename: str = Field(default='', max_length=255)
    content_base64: str = Field(min_length=1, max_length=7*1024*1024)
    as_of: date | None = None
    dry_run: bool = True


class RowInput(BaseModel):
    warehouse: str = Field(default='', max_length=200)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(default='', max_length=500)
    quantity: Decimal = Field(ge=-10**9, le=10**9, max_digits=18, decimal_places=3)


class RowsInput(BaseModel):
    as_of: date
    rows: list[RowInput] = Field(min_length=1, max_length=stock.MAX_ROWS)
    dry_run: bool = False


def run(db, user, items, as_of, **options):
    try:
        result = stock.load(db, user, items, as_of, **options)
        if options.get('source') == 'integration' and not options.get('dry_run', True):
            stock.received(db, user['tenant_id'])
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


SYSTEM = 'onec_stock'


def integration(key: str = Header(default='', alias='X-Integration-Key'), db=Depends(db_session)):
    if not key: raise HTTPException(401, 'Нужен заголовок X-Integration-Key')
    # Header validation errors must never echo an integration credential.
    if len(key) > 200: raise HTTPException(401, 'Неверный ключ интеграции')
    row = db.scalar(select(IntegrationKey).where(IntegrationKey.key_hash == hashlib.sha256(key.encode()).hexdigest(), IntegrationKey.system == SYSTEM))
    if row and row.revoked_at:
        raise HTTPException(401, 'Неверный ключ интеграции')
    if not row:
        if not db.scalar(select(IntegrationKey.id).where(IntegrationKey.system == SYSTEM, IntegrationKey.revoked_at.is_(None)).limit(1)): raise HTTPException(404)
        raise HTTPException(401, 'Неверный ключ интеграции')
    stock.integration_lock(db, row.tenant_id)
    # A rotation can finish while this request is waiting for the tenant lock.
    db.refresh(row)
    if row.revoked_at:
        raise HTTPException(401, 'Неверный ключ интеграции')
    row.last_used_at = now()
    return {'id': 'integration:onec', 'tenant_id': row.tenant_id, 'roles': [], 'demo': False}


def active_key(db, tenant):
    return db.scalar(select(IntegrationKey).where(IntegrationKey.tenant_id == tenant, IntegrationKey.system == SYSTEM, IntegrationKey.revoked_at.is_(None)))


@router.get('/settings/onec-stock')
def settings(user=Depends(require('integrations.read')), db=Depends(db_session)):
    key = active_key(db, user['tenant_id'])
    last = db.scalar(select(Snapshot).where(Snapshot.tenant_id == user['tenant_id'], Snapshot.source == 'integration').order_by(Snapshot.created_at.desc()).limit(1))
    return {'path': '/api/integrations/onec/stock',
            'key': {k: getattr(key, k) for k in ('prefix', 'created_by', 'created_at', 'last_used_at')} if key and 'integrations.write' in permissions(user) else None,
            'last_load': {'as_of': last.as_of, 'loaded_at': last.created_at, 'rows': last.row_count} if last else None,
            'freshness': stock.freshness(db, user['tenant_id'])}


def key_notice(db, user, action):
    # Durable inbox notices only; delivery workers own all external calls.
    title = 'Выпущен новый ключ 1С' if action == 'issued' else 'Отозван ключ 1С'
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


@router.post('/integrations/onec/stock')
def from_onec(body: RowsInput, user=Depends(integration), db=Depends(db_session)):
    try: items = stock.normalized([r.model_dump() for r in body.rows])
    except stock.StockError as error: raise HTTPException(422, str(error)) from None
    return run(db, user, items, body.as_of, source='integration', dry_run=body.dry_run)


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
