"""Database-only cash history. Snapshot reads must use the payroll-aware owner guard."""
from hashlib import sha256
from copy import deepcopy
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import select
from ..cash_audit_models import CashEntryRevision


def save_revision(db,user,row):
    if row.tenant_id!=user['tenant_id']:raise HTTPException(404,'Операция не найдена')
    if not isinstance(user.get('id'),str) or not user['id']:raise HTTPException(403,'Нужна подтверждённая личность')
    db.flush()
    from .cash_ledger import present
    deleted=row.deleted_at
    if deleted is not None:
        deleted=(deleted.replace(tzinfo=timezone.utc) if deleted.tzinfo is None else deleted).astimezone(timezone.utc).isoformat()
    snapshot=deepcopy({**present(row),'deleted_at':deleted})
    # A repeated invocation for the same version is safe, but a changed monetary
    # snapshot without a version bump is an error rather than an overwritten fact.
    existing=db.scalar(select(CashEntryRevision).where(CashEntryRevision.tenant_id==user['tenant_id'],
        CashEntryRevision.entry_id==row.id,CashEntryRevision.entry_version==row.version))
    if existing:
        if existing.snapshot!=snapshot:raise HTTPException(409,'Снимок этой версии операции уже записан')
        return existing
    revision=CashEntryRevision(tenant_id=user['tenant_id'],entry_id=row.id,entry_version=row.version,
        snapshot=snapshot,actor_hash=sha256(user['id'].encode()).hexdigest())
    db.add(revision);db.flush()
    return revision
