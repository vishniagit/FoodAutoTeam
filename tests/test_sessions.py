import hashlib
import json
import pytest
from fastapi import HTTPException
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, DemoSession, OIDCSession, now
from test_api import client, login


def digest(token): return hashlib.sha256(token.encode()).hexdigest()


def add_session(kind, token, subject='user-one', tenant='one', role='buyer', expired=False):
    with Session(app.state.engine) as db:
        values={'token_hash':digest(token),'expires_at':now()+timedelta(hours=-1 if expired else 1)}
        row=DemoSession(role=role,**values) if kind=='demo' else OIDCSession(subject=subject,tenant_id=tenant,roles=[role],**values)
        db.add(row);db.commit();return row.public_id


def use_oidc(client, token='oidc-cookie', subject='user-one', tenant='one', role='buyer'):
    identity=add_session('oidc',token,subject=subject,tenant=tenant,role=role)
    client.cookies.clear();client.cookies.set('slim_session',token)
    return identity


def test_demo_own_session_identifiers_and_current_revoke(client):
    login(client,'buyer')
    token=client.cookies.get('slim_session')
    other=add_session('demo','other-buyer',role='buyer')
    foreign=add_session('demo','other-head',role='head')
    add_session('demo','expired-buyer',role='buyer',expired=True)
    result=client.get('/sessions');assert result.status_code==200,result.text
    data=result.json();rows=data['sessions']
    assert len(rows)==2 and sum(row['is_current'] for row in rows)==1
    assert token not in result.text and digest(token) not in result.text
    assert foreign not in result.text
    assert client.post(f'/sessions/demo/{digest(token)}/revoke').status_code==404
    assert client.get('/sessions?scope=tenant').status_code==403
    assert client.post(f'/sessions/demo/{foreign}/revoke').status_code==404
    assert client.post(f'/sessions/demo/{other}/revoke').status_code==200
    current=next(row for row in rows if row['is_current'])
    result=client.post(f"/sessions/demo/{current['id']}/revoke")
    assert result.status_code==200 and result.json()['current_revoked']
    assert client.get('/me').status_code==401
    with Session(app.state.engine) as db:
        assert db.get(DemoSession,digest(token)) is None
        assert not any(digest(token) in json.dumps(row.detail) for row in db.scalars(select(Audit)))


def test_oidc_own_subject_tenant_and_expiry(client):
    current=use_oidc(client)
    other=add_session('oidc','second-device')
    somebody=add_session('oidc','somebody',subject='user-two')
    another_tenant=add_session('oidc','different-tenant',tenant='two')
    add_session('oidc','expired',expired=True)
    add_session('demo','same-role-demo')
    data=client.get('/sessions').json()
    assert {row['id'] for row in data['sessions']}=={current,other}
    assert all(row['subject']=='user-one' for row in data['sessions'])
    for identity in [somebody,another_tenant]:
        assert client.post(f'/sessions/oidc/{identity}/revoke').status_code==404
    assert client.post(f'/sessions/oidc/{other}/revoke').status_code==200
    assert client.get('/me').status_code==200
    assert client.post(f'/sessions/oidc/{other}/revoke').status_code==404


def test_tenant_manager_can_revoke_team_only(client):
    use_oidc(client,role='head')
    own_tenant=add_session('oidc','coworker',subject='coworker')
    foreign=add_session('oidc','outside',tenant='two')
    data=client.get('/sessions?scope=tenant').json()
    assert own_tenant in {row['id'] for row in data['sessions']} and foreign not in str(data)
    assert client.post(f'/sessions/oidc/{own_tenant}/revoke').status_code==200
    assert client.post(f'/sessions/oidc/{foreign}/revoke').status_code==404
    with Session(app.state.engine) as db:
        assert db.get(OIDCSession,digest('outside')) is not None


def test_revoke_other_then_all_own_preserves_other_subjects(client):
    current=use_oidc(client)
    add_session('oidc','own-other')
    stranger=add_session('oidc','stranger',subject='other-user')
    result=client.post('/sessions/revoke-own',json={'include_current':False})
    assert result.status_code==200 and result.json()['revoked_count']==1 and not result.json()['current_revoked']
    assert client.get('/sessions').json()['sessions'][0]['id']==current
    result=client.post('/sessions/revoke-own',json={'include_current':True})
    assert result.json()['revoked_count']==1 and result.json()['current_revoked']
    assert client.get('/me').status_code==401
    with Session(app.state.engine) as db:
        assert db.get(OIDCSession,digest('stranger')).public_id==stranger


def test_mutating_sessions_requires_origin_and_trusted_csrf(client):
    identity=use_oidc(client)
    assert client.post(f'/sessions/oidc/{identity}/revoke',headers={'Origin':'https://evil.example'}).status_code==403
    client.headers.pop('Origin')
    assert client.post(f'/sessions/oidc/{identity}/revoke').status_code==403
    with Session(app.state.engine) as db:
        assert db.get(OIDCSession,digest('oidc-cookie')) is not None


def test_demo_manager_scope_cannot_access_oidc_other_tenants(client):
    login(client)
    coworker=add_session('demo','buyer-demo',role='buyer')
    outside=add_session('oidc','outside-oidc',tenant='organization')
    rows=client.get('/sessions?scope=tenant').json()['sessions']
    assert coworker in {row['id'] for row in rows} and outside not in str(rows)
    assert client.post(f'/sessions/oidc/{outside}/revoke').status_code==404


def test_oidc_cookie_current_revoke_deletes_enforced_session(client):
    current=use_oidc(client)
    result=client.post(f'/sessions/oidc/{current}/revoke')
    assert result.status_code==200 and result.json()['current_revoked']
    assert 'slim_session=' in result.headers['set-cookie'] and 'Max-Age=0' in result.headers['set-cookie']
    assert client.get('/me').status_code==401
    with Session(app.state.engine) as db:
        assert db.get(OIDCSession,digest('oidc-cookie')) is None
        audit=db.scalar(select(Audit).where(Audit.action=='session.revoked'))
        assert audit.tenant_id=='one' and audit.actor=='user-one'
        assert audit.detail['session_id']==current


def test_bearer_identity_does_not_treat_unrelated_cookie_as_current(client, monkeypatch):
    use_oidc(client,token='unrelated-cookie',subject='cookie-owner')
    own=add_session('oidc','bearer-users-cookie')
    from apps.api import security
    monkeypatch.setattr(security,'verified_claims',lambda *args: {
        'sub':'user-one','tenant_id':'one','realm_access':{'roles':['buyer']}})
    headers={'Authorization':'Bearer independently-verified-in-test'}
    result=client.get('/sessions',headers=headers).json()
    assert {row['id'] for row in result['sessions']}=={own}
    assert not any(row['is_current'] for row in result['sessions'])
    revoked=client.post('/sessions/revoke-own',json={'include_current':True},headers=headers)
    assert revoked.json()['revoked_count']==1 and not revoked.json()['current_revoked']
    assert 'set-cookie' not in revoked.headers
    assert client.get('/me',headers=headers).status_code==200
    with Session(app.state.engine) as db:
        assert db.get(OIDCSession,digest('unrelated-cookie')) is not None


@pytest.mark.parametrize('bulk',[False,True])
def test_audit_failure_rolls_back_session_deletion(client,monkeypatch,bulk):
    identity=use_oidc(client)
    from apps.api.domains import sessions
    def unavailable_audit(*args,**kwargs):raise HTTPException(503,'Audit unavailable')
    monkeypatch.setattr(sessions,'log',unavailable_audit)
    result=client.post('/sessions/revoke-own',json={'include_current':True}) if bulk else client.post(f'/sessions/oidc/{identity}/revoke')
    assert result.status_code==503 and 'set-cookie' not in result.headers
    assert client.get('/me').status_code==200
    with Session(app.state.engine) as db:
        assert db.get(OIDCSession,digest('oidc-cookie')).public_id==identity
