"""Shared, bounded JSON cache. Never commits a caller's transaction."""
from datetime import timedelta, timezone
from hashlib import sha256
import json
from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, defer
from ..models import now
from ..platform_models import PlatformReadCache as Entry

MAX_BYTES = 32*1024*1024  # Per tenant, across every screen and API process.
MAX_ENTRIES = 128


def key(value):
    return sha256(json.dumps(value, default=str, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read(db, tenant, fingerprint, mark):
    row = db.get(Entry, (tenant, fingerprint))
    if row and row.watermark == mark and row.expires_at.replace(tzinfo=timezone.utc) > now():
        return json.loads(row.payload)
    return None


def write(engine, tenant, fingerprint, mark, value, ttl):
    blob = json.dumps(jsonable_encoder(value), ensure_ascii=False, separators=(',', ':')).encode()
    if len(blob) > MAX_BYTES:
        return
    at = now()
    with Session(engine) as db:
        # Serialize quota enforcement across the three API workers.
        if engine.dialect.name == 'postgresql':
            from sqlalchemy import text
            number = int.from_bytes(sha256(('read-cache:'+tenant).encode()).digest()[:8], 'big', signed=True)
            db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': number})
        db.execute(delete(Entry).where(Entry.expires_at <= at))
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        insert = pg_insert if engine.dialect.name == 'postgresql' else sqlite_insert
        values = dict(tenant_id=tenant, key=fingerprint, watermark=mark, payload=blob,
                      size_bytes=len(blob), computed_at=at, expires_at=at+timedelta(seconds=ttl))
        db.execute(insert(Entry).values(**values).on_conflict_do_update(
            index_elements=['tenant_id', 'key'], set_=values))
        rows = list(db.scalars(select(Entry).options(defer(Entry.payload)).where(
            Entry.tenant_id == tenant).order_by(Entry.computed_at.desc(), Entry.key)))
        total = 0
        for i, row in enumerate(rows):
            total += row.size_bytes
            if i >= MAX_ENTRIES or total > MAX_BYTES:
                db.delete(row)
        db.commit()
