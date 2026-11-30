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

@pytest.mark.parametrize('changes', [{'aud':'wrong'}, {'iss':'https://evil.test'}, {'exp':1}, {'tenant_id':''}, {'realm_access':{'roles':[]}}])
def test_bearer_rejects_invalid_claims(oidc,changes):
    client,token=oidc
    assert client.get('/v3/tasks',headers={'Authorization':'Bearer '+token(**changes)}).status_code in (401,403)

def test_valid_bearer_and_invalid_signature(oidc):
    client,token=oidc
    valid=token()
    assert client.get('/v3/me',headers={'Authorization':'Bearer '+valid}).json()['tenant_id']=='org-1'
    other=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    claims=jwt.decode(valid,options={'verify_signature':False})
    invalid=jwt.encode(claims,other,algorithm='RS256')
    assert client.get('/v3/tasks',headers={'Authorization':'Bearer '+invalid}).status_code==401
