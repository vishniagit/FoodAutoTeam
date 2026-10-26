import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit
from apps.api.module_visibility_models import ModuleVisibility
from apps.api.security import actor, ROLES
from test_api import client, login

URL = '/v2/settings/modules'


def test_anonymous_cannot_read_or_change(client):
    assert client.get(URL).status_code == 401
    assert client.put(URL, json={'version': 0, 'hidden_modules': []}).status_code == 401


@pytest.mark.parametrize('role', ROLES)
def test_roles_read_but_only_managers_write(client, role):
    login(client, role)
    result = client.get(URL)
    assert result.status_code == 200
    assert result.headers['cache-control'] == 'no-store'
    assert result.json() == {'version': 0, 'hidden_modules': []}
    saved = client.put(URL, json={'version': 0, 'hidden_modules': ['workspace:finance']})
    assert saved.status_code == (200 if role in ('head', 'admin') else 403)


def test_cas_persistence_tenant_audit_and_business_api_independence(client):
    login(client)
    hidden = ['workspace:finance', 'page:/products/costs', 'tool:lot-costs']
    initial = {'version': 0, 'hidden_modules': hidden}
    assert client.put(URL, json={**initial, 'version': 1}).status_code == 409
    saved = client.put(URL, json=initial)
    assert saved.status_code == 200
    assert saved.json() == {'version': 1, 'hidden_modules': sorted(hidden)}
    assert client.put(URL, json=initial).status_code == 409
    assert client.get('/finance').status_code == 200
    login(client, 'buyer')
    assert client.get(URL).json() == saved.json()
    login(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other'}
    assert client.get(URL).json() == {'version': 0, 'hidden_modules': []}
    assert client.put(URL, json=initial).status_code == 200
    app.dependency_overrides.pop(actor)
    reset = client.put(URL, json={'version': 1, 'hidden_modules': []})
    assert reset.json() == {'version': 2, 'hidden_modules': []}
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(ModuleVisibility)).all()) == 2
        events = db.scalars(select(Audit).where(Audit.action == 'modules.visibility_updated')).all()
        assert len(events) == 3
        assert events[0].detail['hidden_modules'] == sorted(hidden)


@pytest.mark.parametrize('invalid', [
    {'hidden_modules': ['workspace:home']}, {'hidden_modules': ['workspace:settings']},
    {'hidden_modules': ['page:/']}, {'hidden_modules': ['page:/settings']},
    {'hidden_modules': ['page:/settings/modules']}, {'hidden_modules': ['garbage']},
    {'hidden_modules': ['page:https://example.com']}, {'hidden_modules': ['page:/some thing']},
    {'hidden_modules': ['tool:'+'a'*241]}, {'hidden_modules': [False]},
    {'version': True}, {'version': -1}, {'extra': 'field'},
])
def test_invalid_settings_never_persist(client, invalid):
    login(client)
    assert client.put(URL, json={'version': 0, 'hidden_modules': [], **invalid}).status_code == 422
    assert client.get(URL).json() == {'version': 0, 'hidden_modules': []}
    with Session(app.state.engine) as db:
        assert not db.scalars(select(ModuleVisibility)).all()


def test_normalizes_duplicate_keys(client):
    login(client)
    result = client.put(URL, json={'version': 0, 'hidden_modules': ['workspace:finance']*2})
    assert result.json() == {'version': 1, 'hidden_modules': ['workspace:finance']}
