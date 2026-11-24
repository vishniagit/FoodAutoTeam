import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.mp_action_models import MPAction
from apps.api.services import mp_actions
from .samples import body


def create(client, data=None):
    r = client.post('/v3/actions', json=data or body())
    assert r.status_code == 201, r.text
    return r.json()['items'][0]


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'admin', 'designer', 'viewer', 'finance'])
def test_every_endpoint_enforces_roles_and_empty_data(client, role):
    client.app.state.user['roles'] = [role]
    allowed = role in ('head', 'marketplace_manager', 'admin', 'designer')
    assert client.get('/v3/actions').status_code == (200 if allowed else 403)
    assert client.get('/v3/actions/missing').status_code == (404 if allowed else 403)
    assert client.post('/v3/actions/missing/confirm', json={'version': 1}).status_code == (404 if allowed else 403)
    assert client.post('/v3/actions/missing/cancel', json={'version': 1}).status_code == (404 if allowed else 403)
    assert client.post('/v3/actions/batches/missing/confirm', json={'versions': {'missing': 1}}).status_code == (404 if role in ('head', 'marketplace_manager', 'admin') else 403)
    assert client.post('/v3/actions', json=body()).status_code == (201 if role in ('head', 'marketplace_manager', 'admin') else 403)
    assert client.post('/v3/actions', json=body('ym', 'card_update')).status_code == (201 if allowed else 403)


def test_single_lifecycle_tenant_isolation_cursor_and_audit(client, engine):
    assert client.get('/v3/actions').json() == {'items': [], 'next_cursor': None}
    first, second = create(client), create(client)
    page = client.get('/v3/actions?provider=wb&kind=price&limit=1').json()
    assert page['items'][0]['id'] == second['id'] and page['next_cursor']
    assert client.get('/v3/actions', params={'provider': 'wb', 'kind': 'price', 'limit': 1, 'cursor': page['next_cursor']}).json()['items'][0]['id'] == first['id']
    assert client.get('/v3/actions', params={'provider': 'ym', 'cursor': page['next_cursor']}).status_code == 422
    assert client.get('/v3/actions?subject=absent').json()['items'] == []
    client.app.state.user['id']='reviewer'
    confirmed = client.post('/v3/actions/' + first['id'] + '/confirm', json={'version': 1})
    assert confirmed.status_code == 200 and confirmed.json()['status'] == 'confirmed'
    assert confirmed.json()['created_by'] == 'manager' and confirmed.json()['confirmed_by'] == 'reviewer'
    assert client.post('/v3/actions/' + first['id'] + '/confirm', json={'version': 1}).status_code == 409
    assert client.post('/v3/actions/' + first['id'] + '/cancel', json={'version': 1}).status_code == 409
    assert client.post('/v3/actions/' + first['id'] + '/cancel', json={'version': 2}).json()['status'] == 'cancelled'
    client.app.state.user['tenant_id'] = 'other'
    assert client.get('/v3/actions').json()['items'] == []
    assert client.get('/v3/actions/' + first['id']).status_code == 404
    assert client.post('/v3/actions/' + second['id'] + '/cancel', json={'version': 1}).status_code == 404
    with Session(engine) as db:
        assert [r.action for r in db.scalars(select(Audit).where(Audit.detail['id'].as_string() == first['id']).order_by(Audit.created_at))] == ['mp_action.draft', 'mp_action.confirmed', 'mp_action.cancelled']


def test_batch_confirmation_is_atomic_and_versions_are_required(client, engine):
    response = client.post('/v3/actions', json={'items': [body(), body('ozon', 'price')]}).json()
    batch, rows = response['batch_id'], response['items']
    assert batch and all(r['batch_id'] == batch for r in rows)
    client.app.state.user['id']='reviewer'
    versions = {r['id']: r['version'] for r in rows}
    bad = dict(versions)
    bad[rows[-1]['id']] = 50
    assert client.post('/v3/actions/batches/' + batch + '/confirm', json={'versions': bad}).status_code == 409
    with Session(engine) as db:
        assert all(db.get(MPAction, r['id']).status == 'draft' for r in rows)
        assert not list(db.scalars(select(Audit).where(Audit.action == 'mp_action.confirmed')))
    assert client.post('/v3/actions/batches/' + batch + '/confirm', json={'versions': versions}).status_code == 200
    assert client.post('/v3/actions/batches/' + batch + '/confirm', json={'versions': versions}).status_code == 409


def test_validation_preview_and_failed_copy_only(client, engine):
    invalid = body()
    invalid['payload']['price'] = '-2'
    row = create(client, invalid)
    assert row['preview']['validation_errors'] and row['request'] == {}
    assert client.post('/v3/actions/' + row['id'] + '/confirm', json={'version': 1}).status_code == 422
    with Session(engine) as db:
        target = db.get(MPAction, row['id'])
        mp_actions.transition(db, target, 'failed', 'system:test', error='Тестовая ошибка')
        db.commit()
    assert client.post('/v3/actions/' + row['id'] + '/confirm', json={'version': 2}).status_code == 422
    copied = create(client)
    assert copied['id'] != row['id']


def test_designer_scopes_and_no_partial_unauthorized_batch(client):
    price = create(client)
    client.app.state.user['roles'] = ['designer']
    assert client.get('/v3/actions/' + price['id']).status_code == 404
    assert client.get('/v3/actions').json()['items'] == []
    assert client.post('/v3/actions', json={'items': [body('ym', 'card_update'), body()]}).status_code == 403
    assert client.get('/v3/actions').json()['items'] == []
    row = create(client, body('ym', 'card_update'))
    assert client.post('/v3/actions/' + row['id'] + '/confirm', json={'version': 1}).status_code == 403
    assert client.post('/v3/actions/' + row['id'] + '/cancel', json={'version': 1}).status_code == 200


def test_cancel_capability_matches_draft_ownership_and_head_permissions(client):
    foreign = create(client, body('ym', 'card_update'))
    client.app.state.user.update(id='designer', roles=['designer'])
    own = create(client, body('ym', 'card_update'))
    paths = {name: '/v3/actions/' + row['id'] for name, row in [('foreign', foreign), ('own', own)]}
    assert client.get(paths['foreign']).json()['can_cancel'] is False
    assert client.get(paths['own']).json()['can_cancel'] is True
    assert {row['id']: row['can_cancel'] for row in client.get('/v3/actions').json()['items']} == {
        foreign['id']: False, own['id']: True,
    }
    assert client.post(paths['foreign'] + '/cancel', json={'version': 1}).status_code == 403
    client.app.state.user.update(id='lead', roles=['head'])
    assert client.get(paths['foreign']).json()['can_cancel'] is True
    assert client.get(paths['own']).json()['can_cancel'] is True
    assert client.post(paths['foreign'] + '/cancel', json={'version': 1}).json()['can_cancel'] is False


def test_unauthenticated_and_secret_input(client):
    value = body()
    value['payload']['card']['token'] = 'must-not-persist'
    assert client.post('/v3/actions', json=value).status_code == 422
    client.app.state.user = None
    for method, path, data in [('get', '/v3/actions', None), ('get', '/v3/actions/x', None), ('post', '/v3/actions', body()),
        ('post', '/v3/actions/x/confirm', {'version': 1}), ('post', '/v3/actions/x/cancel', {'version': 1}),
        ('post', '/v3/actions/batches/x/confirm', {'versions': {'x': 1}})]:
        assert getattr(client, method)(path, **({'json': data} if data else {})).status_code == 401


def test_status_and_audit_rollback_together(client, engine):
    row = create(client)
    with Session(engine) as db:
        target = db.get(MPAction, row['id'])
        mp_actions.transition(db, target, 'failed', 'system:test', error='Тест')
        db.rollback()
    with Session(engine) as db:
        assert db.get(MPAction, row['id']).status == 'draft'
        assert not list(db.scalars(select(Audit).where(Audit.action == 'mp_action.failed')))


def test_openapi_has_typed_response_and_all_endpoints(client):
    schema = client.get('/openapi.json').json()
    assert schema['paths']['/v3/actions']['get']['responses']['200']['content']['application/json']['schema']['$ref'].endswith('/Page')
    assert set(schema['components']['schemas']['Action']['properties']) >= {'preview', 'request', 'version', 'confirmed_by'}
    assert '/v3/actions/batches/{batch_id}/confirm' in schema['paths']
