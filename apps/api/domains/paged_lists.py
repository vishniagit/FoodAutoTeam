"""Additive bounded lists. Legacy routes remain unchanged.

created_at upper bounds exclude ordinary later insertions; mutable statuses and
backdated inserts mean this is a bookmark, not a repeatable-read snapshot.
"""

from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, or_

from ..models import now
from ..security import permissions
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc

router = APIRouter(tags=['paged-lists'])


def clean_search(q):
    if q is None:
        return None
    q = q.strip()
    if not q:
        raise HTTPException(422, 'Search cannot be blank')
    return q


def page(db, user, endpoint, query, model, filters, limit, token, serializer, response):
    digest = fingerprint(endpoint, user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), filters)
    try:
        bookmark = decode(token, digest) if token is not None else None
    except CursorError as error:
        raise HTTPException(422, str(error)) from None
    at = bookmark.as_of if bookmark else utc(now())
    query = query.where(model.created_at <= at)
    if bookmark:
        query = query.where(or_(model.created_at < bookmark.created_at,
            and_(model.created_at == bookmark.created_at, model.id < bookmark.identity)))
    records = db.scalars(query.order_by(model.created_at.desc(), model.id.desc()).limit(limit + 1)).all()
    has_more = len(records) > limit
    records = records[:limit]
    next_cursor = None
    if has_more:
        last = records[-1]
        try:
            next_cursor = encode(Cursor(utc(last.created_at), last.id, at, digest))
        except CursorError:
            raise HTTPException(422, 'Cannot create pagination bookmark') from None
    response.headers['Cache-Control'] = 'no-store'
    return {'items': serializer(records), 'next_cursor': next_cursor,
            'has_more': has_more, 'limit': limit, 'as_of': at.isoformat(),
            'consistency': 'created_at_upper_bound_current_rows_not_snapshot', 'cursor_signed': False}
