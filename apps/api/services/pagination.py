"""Bounded opaque keyset bookmarks, not signed authorization tokens.

Clients can alter bookmarks. Tenant and permission predicates must always be
applied separately to database reads. Fingerprints prevent accidental reuse
across actors, filters or permission changes; they are not authenticity proofs.
"""
import base64
import binascii
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Mapping, Sequence

MAX_CURSOR_LENGTH = 2048


class CursorError(ValueError):
    """Invalid bookmark; messages contain no decoded identifiers or input."""


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Cursor:
    created_at: datetime
    identity: str
    as_of: datetime
    fingerprint: str


def fingerprint(endpoint: str, tenant: str, actor: str, roles: Sequence[str],
                permissions: Sequence[str], filters: Mapping[str, str | bool | None]) -> str:
    data = {'endpoint': endpoint, 'tenant': tenant, 'actor': actor,
            'roles': sorted(set(roles)), 'permissions': sorted(set(permissions)), 'filters': dict(filters)}
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise CursorError('Invalid pagination bookmark')
        result[key] = value
    return result


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise CursorError('Invalid pagination bookmark')
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        raise CursorError('Invalid pagination bookmark') from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise CursorError('Invalid pagination bookmark')
    return utc(result)


def decode(token: str, expected_fingerprint: str) -> Cursor:
    if not token or len(token) > MAX_CURSOR_LENGTH or not re.fullmatch(r'[A-Za-z0-9_-]+', token):
        raise CursorError('Invalid pagination bookmark')
    try:
        raw = base64.b64decode(token + '=' * (-len(token) % 4), altchars=b'-_', validate=True)
        payload: object = json.loads(raw, object_pairs_hook=_pairs)
    except (ValueError, binascii.Error, UnicodeDecodeError, RecursionError):
        raise CursorError('Invalid pagination bookmark') from None
    if not isinstance(payload, dict) or set(payload) != {'v', 'created_at', 'id', 'as_of', 'fingerprint'}:
        raise CursorError('Invalid pagination bookmark')
    identity = payload['id']
    digest = payload['fingerprint']
    if type(payload['v']) is not int or payload['v'] != 1:
        raise CursorError('Invalid pagination bookmark')
    if not isinstance(identity, str) or not 1 <= len(identity) <= 128 or any(ord(c) < 32 for c in identity):
        raise CursorError('Invalid pagination bookmark')
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise CursorError('Invalid pagination bookmark')
    if digest != expected_fingerprint:
        raise CursorError('Pagination scope changed; start a new page')
    created = _timestamp(payload['created_at'])
    as_of = _timestamp(payload['as_of'])
    if created > as_of:
        raise CursorError('Invalid pagination bookmark')
    return Cursor(created, identity, as_of, digest)


def encode(cursor: Cursor) -> str:
    payload = {'v': 1, 'created_at': utc(cursor.created_at).isoformat(), 'id': cursor.identity,
               'as_of': utc(cursor.as_of).isoformat(), 'fingerprint': cursor.fingerprint}
    token = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).decode().rstrip('=')
    # Validate generated bookmarks too; reject invalid persisted IDs without leaks.
    decode(token, cursor.fingerprint)
    return token
