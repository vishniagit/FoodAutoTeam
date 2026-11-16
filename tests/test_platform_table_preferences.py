"""D1: personal table views use the existing audited preference transaction."""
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
        raise AssertionError('D1 forbids outbound connections')
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_table_settings_are_personal_and_audited(client, role):
    assert client.put('/api/v3/me/prefs', json={'tables': {}}).status_code == 401
    login_owner(client)
    invitation = create_user(client, login='table-user', roles=[role]).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invitation), 'password': PASSWORD}).status_code == 200
    me = client.get('/api/v3/me').json()
    assert me['prefs']['tables'] == {}
    prefs = {**me['prefs'], 'tables': {'supply.replenishment': {
        'visible': {'name': True, 'stock': False, 'removed': False},
        'order': ['stock', 'name'], 'widths': {'name': 240},
        'pinned': {'first': True, 'actions': True}, 'density': 'compact', 'wrap': 2,
    }}}
    response = client.put('/api/v3/me/prefs', json=prefs)
    assert response.status_code == 200, response.text
    assert client.get('/api/v3/me').json()['prefs']['tables'] == prefs['tables']
    with Session(client.app.state.engine) as db:
        audit = db.scalar(select(Audit).where(Audit.action == 'platform.prefs.updated'))
        assert audit.detail['tables'] == prefs['tables']
    login_owner(client, tenant='other', login='other-table-owner')
    assert client.get('/api/v3/me').json()['prefs']['tables'] == {}
    assert client.put('/api/v3/me/prefs', json={'tables': {}}).status_code == 200


@pytest.mark.parametrize('table', [
    {'widths': {'a': 1}}, {'widths': {'a': 1201}}, {'density': 'giant'}, {'wrap': 3},
    {'visible': {'a' * 161: True}}, {'order': ['a'] * 201}, {'pinned': {'unknown': True}},
])
def test_invalid_table_settings_are_rejected_without_changing_prefs(client, table):
    login_owner(client)
    assert client.put('/api/v3/me/prefs', json={'tables': {'products.registry': table}}).status_code == 422
    assert client.get('/api/v3/me').json()['prefs']['tables'] == {}


def test_defaults_reset_and_tolerant_read():
    assert Prefs().tables == {}
    assert Prefs(tables={'products.registry': {}}).tables['products.registry'].density is None
    assert readable_prefs({'tables': {'products.registry': {'wrap': 9}}}).get('tables', {}) == {}
    assert Prefs(tables={}).model_dump()['tables'] == {}
