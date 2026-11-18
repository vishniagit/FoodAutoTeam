"""Safe metadata shared by the receiver and early HTTP rejections."""
import hashlib

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from ..models import Audit
from ..warehouse_stock_models import IntegrationKey, OnecStockAttempt
from .onec_stock import integration_lock
from .request_path import app_path

PATH = '/integrations/onec/stock'
SYSTEM = 'onec_stock'
LIMIT = 50


def is_push(scope):
    return scope.get('method') == 'POST' and app_path(scope) == PATH


def find_key(db, value):
    if not value or len(value) > 200:
        return None
    digest = hashlib.sha256(value.encode()).hexdigest()
    return db.scalar(select(IntegrationKey).where(IntegrationKey.system == SYSTEM, IntegrationKey.key_hash == digest))


def lock_scope(db, key):
    integration_lock(db, key.tenant_id if key else '')


def ordered(tenant):
    return select(OnecStockAttempt).where(OnecStockAttempt.tenant_id == tenant).order_by(
        OnecStockAttempt.created_at.desc(), OnecStockAttempt.id.desc())


def history(db, tenant):
    return list(db.scalars(ordered(tenant).limit(LIMIT)))


def record(db, key, status, code, reason, *, size_bytes=None, row_count=None, as_of=None):
    tenant = key.tenant_id if key else None
    db.add(OnecStockAttempt(tenant_id=tenant, status=status, code=code, reason=reason,
        size_bytes=size_bytes, row_count=row_count, as_of=as_of, key_prefix=key.prefix if key else None))
    if tenant is not None:
        # Diagnostics do not change business data or invalidate screen snapshots.
        db.add(Audit(tenant_id=tenant, actor='integration:onec', action='integration.onec_attempt',
                     detail={'status': status, 'code': code}))
    db.flush()
    expired = list(db.scalars(ordered(tenant).with_only_columns(OnecStockAttempt.id).offset(LIMIT)))
    if expired:
        db.execute(delete(OnecStockAttempt).where(OnecStockAttempt.id.in_(expired)))


def error(status, code, reason, headers=None):
    return JSONResponse({'code': code, 'detail': reason}, status, headers=headers)


def transport_rejection(scope, status, code, reason, size_bytes):
    """The body limit and rate limiter can reject a request before routing."""
    engine = getattr(scope['app'].state, 'engine', None)
    if engine is not None:
        with Session(engine) as db:
            supplied = next((value for name, value in scope['headers'] if name == b'x-integration-key'), b'')
            key = find_key(db, supplied.decode('latin-1'))
            lock_scope(db, key)
            record(db, key, status, code, reason, size_bytes=size_bytes)
            db.commit()
