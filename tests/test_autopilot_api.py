from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.security import actor
from apps.api.autopilot_models import AutopilotPolicy, AutopilotControl, AutopilotAction
from apps.api.autopilot_schemas import Settings


def test_reads_do_not_configure_or_enable_autopilot(client):
    assert client.get('/v2/autopilot/status').status_code == 401
    login(client)
    response = client.get('/v2/autopilot/status')
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    assert response.json()['policies'] == []
    assert client.get('/v2/autopilot/readiness').status_code == 200
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(AutopilotPolicy)) == 0
        assert db.scalar(select(func.count()).select_from(AutopilotControl)) == 0
        assert db.scalar(select(func.count()).select_from(AutopilotAction)) == 0


def test_policy_versions_observation_and_pause(client):
    login(client)
    body = {'version': 0, 'mode': 'observe', 'settings': Settings().model_dump(mode='json')}
    response = client.put('/v2/autopilot/policies/price/wb', json=body)
    assert response.status_code == 200, response.text
    assert response.json()['mode'] == 'observe'
    assert client.put('/v2/autopilot/policies/price/wb', json=body).status_code == 409
    body.update(version=1, mode='auto')
    assert client.put('/v2/autopilot/policies/price/wb', json=body).status_code == 409
    assert client.post('/v2/autopilot/pause', json={'version': 1, 'paused': True}).status_code == 200
    assert client.post('/v2/autopilot/pause', json={'version': 1, 'paused': False}).status_code == 409
    assert client.get('/v2/autopilot/status').json()['control']['paused']


def test_other_tenant_and_read_only_roles_cannot_change_rules(client):
    login(client)
    body = {'version': 0, 'mode': 'observe', 'settings': Settings().model_dump(mode='json')}
    assert client.put('/v2/autopilot/policies/price/wb', json=body).status_code == 200
    app.dependency_overrides[actor] = lambda: {'id': 'foreign', 'tenant_id': 'foreign', 'roles': ['head']}
    assert client.get('/v2/autopilot/status').json()['policies'] == []
    app.dependency_overrides.clear()
    login(client, 'marketplace_manager')
    assert client.get('/v2/autopilot/status').status_code == 200
    assert client.put('/v2/autopilot/policies/price/wb', json=body).status_code == 403
    assert 'daily_budget' not in client.get('/v2/autopilot/status').json()['control']
    login(client, 'viewer')
    assert client.get('/v2/autopilot/status').status_code == 403


def test_request_validation_rejects_floats_bad_pages_and_unknown_targets(client):
    login(client)
    body = {'version': 0, 'mode': 'observe', 'settings': Settings().model_dump(mode='json')}
    body['settings']['daily_budget'] = 1.25
    assert client.put('/v2/autopilot/policies/price/wb', json=body).status_code == 422
    assert client.get('/v2/autopilot/actions?status=unknown').status_code == 422
    assert client.get('/v2/autopilot/readiness?limit=0').status_code == 422
    assert client.get('/v2/autopilot/actions/missing').status_code == 404
    assert client.get('/v2/autopilot/ledger?since=2026-11-01&until=2026-10-01').status_code == 422
