from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from datetime import timedelta
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from apps.api.main import app
from apps.api.models import now
from apps.api import security

@pytest.fixture
def oidc(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(tmp_path/'oidc.db'))
    monkeypatch.setenv('DEMO_MODE','false')
    monkeypatch.setenv('OIDC_ISSUER','https://sso.example.test/realms/team')
    monkeypatch.setenv('OIDC_CLIENT_ID','web')
    monkeypatch.setenv('OIDC_AUDIENCE','api')
    monkeypatch.setenv('OIDC_REDIRECT_URI','http://127.0.0.1:3000/api/auth/callback')
    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    monkeypatch.setattr(security,'jwks_client',lambda _:SimpleNamespace(get_signing_key_from_jwt=lambda _:SimpleNamespace(key=key.public_key())))
    def token(**kwargs):
        claims={'iss':'https://sso.example.test/realms/team','sub':'user-1','iat':int(now().timestamp()),'exp':int((now()+timedelta(minutes=5)).timestamp()),'aud':'api','tenant_id':'org-1','realm_access':{'roles':['head']}}
        claims.update(kwargs)
        return jwt.encode(claims,key,algorithm='RS256')
    with TestClient(app,headers={'Origin':'http://127.0.0.1:3000'}) as client:
        yield client,token

def test_oidc_pkce_and_state(oidc):
    client,_=oidc
    r=client.get('/auth/login',follow_redirects=False)
    assert r.status_code==307
    q=parse_qs(urlparse(r.headers['location']).query)
    assert q['code_challenge_method']==['S256']
    assert len(q['code_challenge'][0])==43
    assert q['state'][0]==client.cookies.get('slim_login_state')
    assert client.get('/auth/callback',params={'code':'fake','state':'wrong'}).status_code==400

@pytest.mark.parametrize('changes', [{'aud':'wrong'}, {'iss':'https://evil.test'}, {'exp':1}, {'tenant_id':''}, {'realm_access':{'roles':[]}}])
def test_bearer_rejects_invalid_claims(oidc,changes):
    client,token=oidc
    assert client.get('/tasks',headers={'Authorization':'Bearer '+token(**changes)}).status_code in (401,403)

def test_valid_bearer_and_invalid_signature(oidc):
    client,token=oidc
    valid=token()
    assert client.get('/me',headers={'Authorization':'Bearer '+valid}).json()['tenant_id']=='org-1'
    other=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    claims=jwt.decode(valid,options={'verify_signature':False})
    invalid=jwt.encode(claims,other,algorithm='RS256')
    assert client.get('/tasks',headers={'Authorization':'Bearer '+invalid}).status_code==401

def test_oidc_callback_and_replay(oidc,monkeypatch):
    client,token=oidc
    r=client.get('/auth/login',follow_redirects=False)
    q=parse_qs(urlparse(r.headers['location']).query)
    class FakeHTTP:
        def __init__(self,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def post(self,url,data):
            assert data['grant_type']=='authorization_code'
            assert 'code_verifier' in data
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'id_token':token(aud='web',nonce=q['nonce'][0]),'access_token':token()})
    monkeypatch.setattr('apps.api.main.httpx.AsyncClient',FakeHTTP)
    state=q['state'][0]
    callback=client.get('/auth/callback',params={'code':'test-code','state':state},follow_redirects=False)
    assert callback.status_code==303
    assert 'HttpOnly' in callback.headers['set-cookie']
    assert client.get('/me').json()['demo'] is False
    assert client.get('/tasks').json()==[]
    client.cookies.set('slim_login_state',state)
    assert client.get('/auth/callback',params={'code':'test-code','state':state},follow_redirects=False).status_code==400
    assert client.post('/auth/logout').status_code==200
    assert client.get('/me').status_code==401
