"""Small private cache for expensive legacy financial projections.

The cache never authorizes a request. Callers authorize first; each key includes
the actor, current permissions and current payroll access. Audit/source changes
invalidate the snapshot, and the TTL bounds changes made outside audited writers.
"""
from copy import deepcopy
from hashlib import sha256
from threading import Lock
from time import monotonic
from sqlalchemy import func, literal, select, union_all
from ..models import Audit, SKU
from ..report_models import FactSKUDay
from ..marketplace_work_models import MarketplaceJob, MarketplaceOffer
from ..security import permissions
from .cash_ledger import can_payroll

TTL = 30
SIZE = 32
_entries, _lock = {}, Lock()


def stamp(db, tenant):
    models = (Audit, FactSKUDay, MarketplaceJob, SKU, MarketplaceOffer)
    queries = [select(literal(i), func.count(), func.max(model.updated_at if hasattr(model, 'updated_at') else model.created_at))
               .where(model.tenant_id == tenant) for i, model in enumerate(models)]
    return tuple(tuple(r) for r in db.execute(union_all(*queries)))


def cached(db, user, name, compute):
    database = sha256(str(db.get_bind().url).encode()).hexdigest()
    key = (database, user['tenant_id'], user['id'], tuple(sorted(user['roles'])), frozenset(permissions(user)),
           can_payroll(db, user), name)
    mark = stamp(db, user['tenant_id'])
    with _lock:
        hit = _entries.get(key)
        if hit and hit[0] == mark and monotonic()-hit[1] < TTL: return deepcopy(hit[2])
    value = compute()
    if stamp(db, user['tenant_id']) == mark:
        with _lock:
            if len(_entries) >= SIZE: _entries.pop(min(_entries, key=lambda k: _entries[k][1]))
            _entries[key] = (mark, monotonic(), deepcopy(value))
    return value


def clear():
    with _lock: _entries.clear()
