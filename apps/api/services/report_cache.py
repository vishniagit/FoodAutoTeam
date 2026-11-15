"""Heavy reports share an indexed, request-local source version."""
from ..security import permissions
from .access_scope_guard import context_for_actor
from .marketplace_reports import today
from . import durable_read_cache as shared, platform_watermarks as marks
from .serialized_cache import SerializedCache

TTL = 600
SIZE = 64
_store = SerializedCache(size=SIZE)


def stamp(db, tenant):
    return (str(today()), marks.request_version(db, tenant, domain='sales', prefixes=marks.SALES))


def cached(db, user, name, compute, *args):
    fingerprint = shared.key([name, user['tenant_id'], user['id'], sorted(permissions(user)),
                              context_for_actor(user).policy_hash, args, 'F4-v1'])
    mark = shared.key(stamp(db, user['tenant_id']))
    key = (db.get_bind(), fingerprint)
    hit = _store.get(key, mark, TTL)
    if hit is not None:
        return hit
    hit = shared.read(db, user['tenant_id'], fingerprint, mark)
    if hit is not None:
        _store.put(key, mark, hit)
        return hit
    value = compute()
    if not db.new and not db.dirty and not db.deleted:
        shared.write(db.get_bind(), user['tenant_id'], fingerprint, mark, value, TTL)
        _store.put(key, mark, value)
    return value


def clear():
    _store.clear()
