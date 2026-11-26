"""PREPARATION: cooperative tenant/code locks, not yet used by live writers.

Call before any mutable business row locks, in the SAME transaction as the
reservation/code mutation. Caller owns authorization, source CAS, rollback and
SKU uniqueness. Internal owner overrides must never come directly from HTTP.
"""
import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from fastapi import HTTPException
from sqlalchemy import BigInteger,bindparam,func,select,update
from sqlalchemy.exc import OperationalError
from ..models import SKU
from ..sku_launch_models import SKULaunchRequest

MAX_CODES=500


def canonical_code(value):
    if not isinstance(value,str):raise HTTPException(422,'Внутренний код должен быть строкой')
    normalized=value.strip().upper()
    if not 2<=len(normalized)<=64 or re.fullmatch(r'[\w.-]+',normalized) is None:
        raise HTTPException(422,'Некорректный нормализованный внутренний код')
    return normalized


def canonical_codes(values:Iterable[str]):
    # Do not materialize an unbounded generator or treat one string as a batch.
    if isinstance(values,(str,bytes)):raise HTTPException(422,'Требуется список кодов')
    result=set()
    for index,value in enumerate(values):
        if index>=MAX_CODES:raise HTTPException(422,'Не более 500 кодов в одной транзакции')
        result.add(canonical_code(value))
    if not result:raise HTTPException(422,'Выберите хотя бы один внутренний код')
    return tuple(sorted(result))


def tenant_identity(value):
    if not isinstance(value,str) or not 1<=len(value)<=100 or value!=value.strip() or any(ord(char)<32 for char in value):
        raise HTTPException(422,'Некорректная организация для резервирования кода')
    return value


def advisory_key(tenant,code):
    """Stable signed bigint key; hash collision only conservatively serializes.

    Tenant predicates remain separate. An advisory hash is never authorization
    or a proof of global uniqueness, and no financial/user information is hashed.
    """
    value=json.dumps(['slimteam.catalog-code.v1',tenant_identity(tenant),canonical_code(code)],ensure_ascii=False,separators=(',',':')).encode()
    return int.from_bytes(hashlib.sha256(value).digest()[:8],byteorder='big',signed=True)


def lock_codes(db,tenant,codes):
    tenant=tenant_identity(tenant);normalized=canonical_codes(codes)
    dialect=db.get_bind().dialect.name
    try:
        if dialect=='sqlite':
            writer_lease(db)
        elif dialect=='postgresql':
            for code in normalized:
                key=bindparam('catalog_code_lock',advisory_key(tenant,code),type_=BigInteger)
                db.execute(select(func.pg_advisory_xact_lock(key)))
        else:raise HTTPException(422,'Резервирование поддерживает SQLite и PostgreSQL')
    except OperationalError as error:
        original=error.orig;sqlite_code=getattr(original,'sqlite_errorcode',None)
        if getattr(original,'sqlstate',None) in {'55P03','40P01','40001'} or (type(sqlite_code) is int and sqlite_code&255 in {sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED}):
            raise HTTPException(409,'Код обрабатывается другой транзакцией; повторите проверку после обновления') from None
        raise
    return normalized


def writer_lease(db):
    """SQLite only: take write serialization before the first source read."""
    if db.get_bind().dialect.name=='sqlite':
        try:db.execute(update(SKU).where(False).values(version=SKU.version,updated_at=SKU.updated_at),execution_options={'synchronize_session':False})
        except OperationalError as error:
            code=getattr(error.orig,'sqlite_errorcode',None)
            if type(code) is int and code&255 in {sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED}:
                raise HTTPException(409,'Код обрабатывается другой транзакцией; повторите проверку после обновления') from None
            raise


def guard_codes(db,tenant,codes,*,owner_request_id=None,existing_sku_id=None):
    """Acquire common locks, then batch-check permanent reservations.

    No commit, rollback, creation, source inference or external writes. An
    existing SKU can retain its own reserved code; an approved request can
    create its first draft. Rejected/pending/historical codes stay reserved.
    """
    normalized=lock_codes(db,tenant,codes)
    rows=db.execute(select(SKULaunchRequest.id,SKULaunchRequest.internal_code,SKULaunchRequest.status,SKULaunchRequest.sku_id)
        .where(SKULaunchRequest.tenant_id==tenant,SKULaunchRequest.internal_code.in_(normalized))).mappings().all()
    for row in rows:
        owns_uncreated=owner_request_id is not None and row['id']==owner_request_id and row['status']=='approved' and row['sku_id'] is None
        owns_existing=existing_sku_id is not None and row['sku_id']==existing_sku_id and row['status']=='draft_created'
        if not (owns_uncreated or owns_existing):raise HTTPException(409,'Внутренний код зарезервирован другой заявкой')
    from ..catalog_matrix_models import SKUCodeAlias
    aliases = db.execute(select(SKUCodeAlias.code, SKU.id, SKU.code, SKU.name)
        .join(SKU, (SKU.id == SKUCodeAlias.sku_id) & (SKU.tenant_id == SKUCodeAlias.tenant_id))
        .where(SKUCodeAlias.tenant_id == tenant, SKUCodeAlias.code.in_(normalized))).all()
    for previous, identity, current, name in aliases:
        if identity != existing_sku_id:
            raise HTTPException(409, f'Старый код {previous} зарезервирован товаром {current} · {name} ({identity})')
    return normalized
