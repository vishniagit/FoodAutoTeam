"""A short cache of heavy read-only reports, per tenant and set of permissions.

The weekly focus page asks for ten reports at once; computed one after
another they took 8 seconds. A report is computed again when anything it
reads may have changed: a marketplace load finished or the number of loaded
rows changed, products, offers,
product details or rule settings changed (a product's cost lives on the
product), the Moscow day turned — and at least every 10 minutes anyway.
Each caller gets its own copy.
"""
from copy import deepcopy
from threading import Lock
from time import monotonic
from sqlalchemy import select, func
from ..models import SKU
from ..security import permissions
from ..marketplace_work_models import MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..workspace_v2_models import WorkspaceSignalRule as Rule
from .marketplace_reports import today as moscow_today

TTL = 600
SIZE = 64
_store, _lock = {}, Lock()


def stamp(db, tenant):
    """What the reports read, as a few last-change marks."""
    from ..workspace_v2_models import WorkspaceProductDetail as Detail
    marks = [db.scalar(select(func.max(m.updated_at)).where(m.tenant_id == tenant)) for m in (Job, Offer, SKU, Detail, Rule)]
    rows = db.scalar(select(func.count(Fact.id)).where(Fact.tenant_id == tenant))
    return (str(moscow_today()), rows, *map(str, marks))


def cached(db, user, name, compute, *args):
    """compute() once per name, arguments, tenant and permissions while the data stands."""
    key = (name, user['tenant_id'], frozenset(permissions(user)), args)
    mark = stamp(db, user['tenant_id'])
    with _lock:
        hit = _store.get(key)
        if hit and hit[0] == mark and monotonic()-hit[1] < TTL: return deepcopy(hit[2])
    value = compute()
    with _lock:
        if len(_store) >= SIZE: _store.pop(min(_store, key=lambda k: _store[k][1]))
        _store[key] = (mark, monotonic(), value)
    return deepcopy(value)


def clear():
    with _lock: _store.clear()
