"""Bounded screen cache, isolated by login, effective ACL and payroll grant.

Normal writes are audited in their transaction; synchronisation also updates
MarketplaceJob. Those two marks invalidate heavy projections immediately.
The short TTL bounds freshness for out-of-band maintenance as well.
"""
from copy import deepcopy
from threading import Lock
from time import monotonic

from sqlalchemy import func, or_, select

from ..models import Audit
from ..marketplace_work_models import MarketplaceJob
from ..security import permissions
from .access_scope_guard import context_for_actor
from .cash_ledger import can_payroll
from .marketplace_reports import today

TTL = 30
SIZE = 64
_store = {}
_lock = Lock()


def cached(db, user, screen, compute, *args, audit_prefixes=()):
    # Never cache mutations or share personal/financial payloads across logins.
    key = (db.get_bind(), user['tenant_id'], user['id'], tuple(sorted(user['roles'])),
           tuple(sorted(permissions(user))), context_for_actor(user).policy_hash,
           can_payroll(db, user), str(today()), screen, args, tuple(audit_prefixes))
    audit_query = select(Audit.created_at, Audit.id).where(Audit.tenant_id == user['tenant_id'])
    if audit_prefixes:
        audit_query = audit_query.where(or_(*(Audit.action.startswith(prefix, autoescape=True) for prefix in audit_prefixes)))
    audit = db.execute(audit_query.order_by(Audit.created_at.desc(), Audit.id.desc()).limit(1)).first()
    jobs = db.scalar(select(func.max(MarketplaceJob.updated_at)).where(MarketplaceJob.tenant_id == user['tenant_id']))
    mark = (tuple(audit) if audit else None, jobs)
    with _lock:
        hit = _store.get(key)
        if hit and hit[0] == mark and monotonic() - hit[1] < TTL:
            return deepcopy(hit[2])
    value = compute()
    with _lock:
        if len(_store) >= SIZE:
            del _store[min(_store, key=lambda k: _store[k][1])]
        _store[key] = (mark, monotonic(), deepcopy(value))
    return value


def clear():
    with _lock:
        _store.clear()
