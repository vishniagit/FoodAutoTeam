"""Shared screen cache, isolated by identity, effective ACL and payroll grant."""
from ..security import permissions
from .access_scope_guard import context_for_actor
from .cash_ledger import can_payroll
from .marketplace_reports import today
from . import durable_read_cache as shared, platform_watermarks as marks
from .serialized_cache import SerializedCache

TTL = 30
SIZE = 64
SUPPLY_SCREENS = {'replenishment', 'stock', 'wb-stock', 'stuck', 'turnover', 'ozon-regions', 'orders', 'lots'}
_store = SerializedCache(size=SIZE)


def cached(db, user, screen, compute, *args, audit_prefixes=()):
    if not shared.cacheable(db):
        return compute()
    domain = 'supply' if screen in SUPPLY_SCREENS else 'products' if 'product' in screen else 'sales' if 'sales' in screen else 'finance'
    prefixes = tuple(audit_prefixes) or {'supply': marks.SUPPLY, 'products': marks.PRODUCTS, 'sales': marks.SALES, 'finance': marks.FINANCE}[domain]
    fingerprint = shared.key([user['tenant_id'], user['id'], sorted(user['roles']),
        sorted(permissions(user)), context_for_actor(user).policy_hash, can_payroll(db, user),
        str(today()), screen, args, prefixes, 'F4-v1'])
    mark = marks.version(db, user['tenant_id'], domain=domain, prefixes=prefixes)
    key = (db.get_bind(), fingerprint)
    hit = _store.get(key, mark, TTL)
    if hit is not None:
        return hit
    hit = shared.read(db, user['tenant_id'], fingerprint, mark)
    if hit is not None:
        _store.put(key, mark, hit)
        return hit
    value = compute()
    # Do not serialize uncommitted mutations into a cross-process cache.
    if shared.cacheable(db):
        shared.write(db.get_bind(), user['tenant_id'], fingerprint, mark, value, TTL)
        _store.put(key, mark, value)
    return value


def clear():
    _store.clear()
