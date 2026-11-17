"""Personal blocks: SQLite only; no network, provider clients or real credentials."""
import socket
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.domains.platform_v3.schemas import Prefs, readable_prefs
from test_platform_v3 import client, login_owner, create_user, token, PASSWORD  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError('L12 forbids external connections')
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)


def pin(index=0, **patch):
    return {'block_id': f'sales.trends.chart-{index}', 'route': '/sales', 'tab': 'trends',
            'filters': {}, 'added_at': '2026-11-17T12:00:00Z', **patch}


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_pins_and_tab_layouts_roundtrip_are_personal_and_audited(client, role):
    assert client.put('/api/v3/me/prefs', json={'pinned_blocks': [pin()]}).status_code == 401
    login_owner(client)
    invitation = create_user(client, 'l12-' + role, [role]).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': PASSWORD}).status_code == 200
    me = client.get('/api/v3/me').json()
    assert me['prefs']['pinned_blocks'] == []
    body = {**me['prefs'], 'pinned_blocks': [pin()], 'screen_layouts': {
        'sales:overview': {'blocks': [{'id': 'trend', 'width': 'half', 'hidden': True}]},
        'sales:trends': {'blocks': [{'id': 'chart-weekly', 'width': 'third'}]},
        'finance:pnl': {'blocks': [{'id': 'summary'}]},
        'home': {'blocks': [{'id': 'pin:012345', 'width': 'half'}]}}}
    written = client.put('/api/v3/me/prefs', json=body)
    assert written.status_code == 200, written.text
    saved = written.json()
    assert client.get('/api/v3/me').json()['prefs'] == saved
    assert saved['pinned_blocks'] == [pin()]
    with Session(client.app.state.engine) as db:
        event = db.scalar(select(Audit).where(Audit.actor == me['id'], Audit.action == 'platform.prefs.updated'))
        assert event.detail == saved
    # The limit is inclusive; removing pins and resetting one tab preserve all others.
    saved['pinned_blocks'] = [pin(i) for i in range(12)]
    assert client.put('/api/v3/me/prefs', json=saved).status_code == 200
    saved['pinned_blocks'] = []
    del saved['screen_layouts']['sales:trends']
    assert client.put('/api/v3/me/prefs', json=saved).status_code == 200
    assert client.get('/api/v3/me').json()['prefs']['screen_layouts'] == saved['screen_layouts']
    login_owner(client, tenant='other', login='other-owner')
    assert client.get('/api/v3/me').json()['prefs']['pinned_blocks'] == []


@pytest.mark.parametrize('pins', [
    [pin(i) for i in range(13)], [pin(), pin()], [pin(route='//external.example')],
    [pin(route='/finance?tab=pnl')], [pin(route='/settings')], [pin(tab='../pnl')],
    [pin(block_id='<script>')], [pin(added_at='yesterday')],
    [pin(filters={'token': 'do-not-store'})], [pin(filters={'period': 'x'*201})],
    [pin(permission='admin')],
])
def test_invalid_pins_are_422_and_do_not_write(client, pins):
    login_owner(client)
    before = client.get('/api/v3/me').json()['prefs']
    response = client.put('/api/v3/me/prefs', json={**before, 'pinned_blocks': pins})
    assert response.status_code == 422, response.text
    assert client.get('/api/v3/me').json()['prefs'] == before
    with Session(client.app.state.engine) as db:
        assert not db.scalars(select(Audit).where(Audit.action == 'platform.prefs.updated')).all()


def test_migration_preserves_old_prefs_and_valid_pins_on_read():
    legacy = {'theme': 'dark', 'screen_layouts': {'sales': {'blocks': [{'id': 'trend', 'hidden': True}]}}, 'future': {'keep': True}}
    assert Prefs.model_validate(readable_prefs(legacy)).pinned_blocks == []
    migrated = Prefs.model_validate(readable_prefs({**legacy, 'pinned_blocks': [pin(), pin(), pin(route='https://external'), pin(1)]}))
    assert [item.block_id for item in migrated.pinned_blocks] == [pin()['block_id'], pin(1)['block_id']]
    assert migrated.screen_layouts['sales'].blocks[0].hidden
    assert migrated.model_dump()['future'] == {'keep': True}
