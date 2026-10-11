from uuid import uuid4
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.access_policy_models import AccessPolicy
from apps.api.services import access_policy_runtime as policy
from apps.api.services.access_policy import subject_hash


def configure(client, subject, version=0, **configuration):
    admin = {'id': 'synthetic-policy-admin', 'roles': ['admin'], 'tenant_id': 'demo'}
    body = policy.Input.model_validate({
        'version': version, 'identity_source': {'kind': 'manual_verified_subject', 'subject': subject},
        'configuration': {'grants': [], 'denies': [], 'blocked': False,
            'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}, **configuration},
        'source_ref': 'Synthetic fixture', 'source_note': 'Declared only for automated tests',
        'idempotency_key': str(uuid4()),
    })
    with Session(client.app.state.engine) as db:
        policy.save(db, admin, subject_hash(subject), body)
        db.commit()


def test_cookie_policy_is_fresh_without_relogin_and_me_has_no_internal_seal(client):
    login(client, 'viewer')
    assert 'catalog.read' in client.get('/me').json()['permissions']
    configure(client, 'demo:viewer', denies=['catalog.read'])
    me = client.get('/me')
    assert me.status_code == 200
    assert '_access_context' not in me.json()
    assert me.json()['access_policy']['version'] == 1
    assert 'catalog.read' not in me.json()['permissions']
    assert client.get('/catalog-page').status_code == 403
    configure(client, 'demo:viewer', version=1)
    assert client.get('/catalog-page').status_code == 200


def test_restricted_policy_rejects_unsupported_route_before_business_sql(client):
    login(client, 'viewer')
    configure(client, 'demo:viewer', brands={'mode': 'allowlist', 'values': ['Brand A']})
    statements = []
    engine = client.app.state.engine
    def observed(conn, cursor, statement, parameters, context, many):
        statements.append(statement.lower())
    event.listen(engine, 'before_cursor_execute', observed)
    try:
        assert client.get('/tasks-page').status_code == 403
    finally:
        event.remove(engine, 'before_cursor_execute', observed)
    assert not any(' from skus' in sql or ' from tasks' in sql for sql in statements)
    assert client.get('/me').status_code == 200


def test_bearer_policy_and_corruption_do_not_fall_back_to_seed(client, monkeypatch):
    from apps.api import security
    claims = {'sub': 'synthetic-bearer', 'tenant_id': 'demo', 'realm_access': {'roles': ['viewer']}}
    monkeypatch.setattr(security, 'verified_claims', lambda token, audience: claims)
    headers = {'Authorization': 'Bearer synthetic-not-a-real-token'}
    assert client.get('/catalog-page', headers=headers).status_code == 200
    configure(client, 'synthetic-bearer', denies=['catalog.read'])
    assert client.get('/catalog-page', headers=headers).status_code == 403
    with Session(client.app.state.engine) as db:
        row = db.scalar(select(AccessPolicy).where(AccessPolicy.subject_hash == subject_hash('synthetic-bearer')))
        row.configuration_hash = '0' * 64
        db.commit()
    assert client.get('/me', headers=headers).status_code == 409
