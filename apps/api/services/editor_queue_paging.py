"""E4 keyset pagination. Bookmarks are scoped to actor, ACL and filters."""
from datetime import datetime, timezone
from fastapi import HTTPException
from ..security import permissions
from . import pagination as p


def scope(user, endpoint, filters, cursor):
    digest = p.fingerprint(endpoint, user['tenant_id'], user['id'], user['roles'], permissions(user), filters)
    try:
        mark = p.decode(cursor, digest) if cursor else None
    except p.CursorError:
        raise HTTPException(422, 'Курсор недействителен: начните с первой страницы') from None
    return digest, mark, mark.as_of if mark else datetime.now(timezone.utc)


def bookmark(digest, as_of, updated_at, identity):
    return p.encode(p.Cursor(p.utc(updated_at), identity, as_of, digest))
