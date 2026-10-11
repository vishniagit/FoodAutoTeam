import base64
from datetime import datetime, timezone
import json

import pytest
from apps.api.services.pagination import Cursor, CursorError, decode, encode, fingerprint

AT = datetime(2030, 1, 1, tzinfo=timezone.utc)
DIGEST = fingerprint('tasks', 'tenant-private', 'actor-private', ['buyer'], ['tasks.read'], {'status': None})


def token(payload):
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip('=')


def valid():
    return {'v': 1, 'created_at': AT.isoformat(), 'id': 'row', 'as_of': AT.isoformat(), 'fingerprint': DIGEST}


def test_codec_roundtrip_and_context_only_as_fingerprint():
    cursor = Cursor(AT, 'row', AT, DIGEST)
    encoded = encode(cursor)
    assert decode(encoded, DIGEST) == cursor
    raw = base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)).decode()
    assert 'tenant-private' not in raw and 'actor-private' not in raw
    assert fingerprint('tasks','tenant-private','actor-private',['buyer','buyer'],['tasks.read'],{'status':None}) == DIGEST


@pytest.mark.parametrize('value', ['', 'x'*2049, '=', 'not+base64', 'abcd', 'null', 'W10'])
def test_malformed_tokens_never_echo_input(value):
    with pytest.raises(CursorError) as error:
        decode(value, DIGEST)
    assert str(error.value) == 'Invalid pagination bookmark'


@pytest.mark.parametrize('patch', [
    {'v': True}, {'v': 2}, {'id': ''}, {'id': 'x'*129}, {'id': 'private\nsecret'},
    {'created_at': '2030-01-01T00:00:00'}, {'as_of': []}, {'fingerprint': 'g'*64},
    {'created_at': '2031-01-01T00:00:00Z'}, {'extra': 'private'},
])
def test_invalid_decoded_shapes_and_time_order(patch):
    payload = valid(); payload.update(patch)
    with pytest.raises(CursorError):
        decode(token(payload), DIGEST)


def test_duplicate_json_keys_rejected():
    raw = json.dumps(valid())[:-1]+',"id":"another"}'
    encoded = base64.urlsafe_b64encode(raw.encode()).decode().rstrip('=')
    with pytest.raises(CursorError):
        decode(encoded, DIGEST)


@pytest.mark.parametrize('context', [
    ('audit', 'tenant-private', 'actor-private', ['buyer'], ['tasks.read'], {'status':None}),
    ('tasks', 'other', 'actor-private', ['buyer'], ['tasks.read'], {'status':None}),
    ('tasks', 'tenant-private', 'other', ['buyer'], ['tasks.read'], {'status':None}),
    ('tasks', 'tenant-private', 'actor-private', ['head'], ['tasks.read'], {'status':None}),
    ('tasks', 'tenant-private', 'actor-private', ['buyer'], ['tasks.read','tasks.write'], {'status':None}),
    ('tasks', 'tenant-private', 'actor-private', ['buyer'], ['tasks.read'], {'status':'done'}),
])
def test_scope_change_requires_restart(context):
    with pytest.raises(CursorError, match='scope changed'):
        decode(encode(Cursor(AT,'row',AT,DIGEST)), fingerprint(*context))
