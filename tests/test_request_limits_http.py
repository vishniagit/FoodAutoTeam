import pytest
from fastapi import FastAPI,HTTPException
from starlette.requests import Request
from apps.api.services.request_limits import RequestLimiter,LimitConfig,LimitPolicy,SCOPES
from apps.api.services.request_limits_http import enforce_peer_limit,enforce_actor_limit,peer_scope

class Clock:
    value=0
    def __call__(self):return self.value

def request(path='/tasks',client=('127.0.0.1',1234),headers=None,app=None):
    return Request({'type':'http','method':'GET','path':path,'root_path':'','scheme':'http','server':('local',80),'client':client,
        'query_string':b'','headers':headers or [],'app':app or FastAPI()})
def setup(requests=1,max_keys=20,clock=None):
    application=FastAPI();clock=clock or Clock()
    application.state.request_limiter=RequestLimiter(LimitConfig(True,max_keys,{scope:LimitPolicy(requests,10) for scope in SCOPES}),clock)
    return application,clock

def test_missing_limiter_state_rejects_peer_and_actor():
    for operation in [lambda:enforce_peer_limit(request()),lambda:enforce_actor_limit(request(),{'id':'worker','tenant_id':'one'})]:
        with pytest.raises(HTTPException) as error:operation()
        assert error.value.status_code==503 and error.value.headers=={'Retry-After':'1'}

@pytest.mark.parametrize('path,scope',[('/health','health'),('/auth','login'),('/auth/login','login'),('/auth/callback','login'),('/auth/demo','login'),('/auth/logout','login'),('/tasks','public'),('/author','public')])
def test_server_path_scope(path,scope):
    assert peer_scope(path)==scope

def test_forwarded_and_bearer_headers_never_change_peer_bucket():
    app,_=setup()
    assert enforce_peer_limit(request(headers=[(b'x-forwarded-for',b'8.8.8.8'),(b'authorization',b'Bearer PRIVATE')],app=app)).allowed
    with pytest.raises(HTTPException) as error:
        enforce_peer_limit(request(headers=[(b'x-forwarded-for',b'9.9.9.9'),(b'forwarded',b'for=3.3.3.3')],app=app))
    assert error.value.status_code==429 and error.value.headers=={'Retry-After':'10'}
    assert 'PRIVATE' not in str(error.value.detail)
    assert enforce_peer_limit(request(client=('127.0.0.2',1234),app=app)).allowed

def test_scope_buckets_are_separate_but_capacity_fails_closed():
    app,_=setup(max_keys=2)
    assert enforce_peer_limit(request('/auth/login',app=app)).allowed
    assert enforce_peer_limit(request('/health',app=app)).allowed
    with pytest.raises(HTTPException) as error:enforce_peer_limit(request('/tasks',app=app))
    assert error.value.status_code==429 and error.value.headers=={'Retry-After':'10'}

def test_missing_client_uses_shared_bounded_key():
    app,_=setup()
    assert enforce_peer_limit(request(client=None,app=app)).allowed
    with pytest.raises(HTTPException) as error:enforce_peer_limit(request(client=None,app=app))
    assert error.value.status_code==429

def test_actor_identity_is_trusted_input_no_token_decoding_or_role_bypass():
    app,_=setup()
    trusted={'id':'worker','tenant_id':'one','roles':['admin']}
    first=request(headers=[(b'authorization',b'Bearer UNVERIFIED')],app=app)
    assert enforce_actor_limit(first,trusted) is trusted and first.state.actor_rate_remaining==0
    with pytest.raises(HTTPException) as error:enforce_actor_limit(request(app=app),{**trusted,'roles':['head']})
    assert error.value.status_code==429 and error.value.headers=={'Retry-After':'10'}
    assert enforce_actor_limit(request(app=app),{**trusted,'tenant_id':'two'})['tenant_id']=='two'
    assert enforce_actor_limit(request(app=app),{**trusted,'id':'other'})['id']=='other'
    with pytest.raises(HTTPException) as error:enforce_actor_limit(request(app=app),{'authorization':'Bearer FAKE'})
    assert error.value.status_code==403

@pytest.mark.parametrize('value',[float('nan'),float('inf'),True,'bad'])
def test_invalid_clock_fails_closed_for_peer_and_actor(value):
    app,clock=setup();clock.value=value
    for operation in [lambda:enforce_peer_limit(request(app=app)),lambda:enforce_actor_limit(request(app=app),{'id':'worker','tenant_id':'one'})]:
        with pytest.raises(HTTPException) as error:operation()
        assert error.value.status_code==503 and error.value.headers=={'Retry-After':'1'}

def test_clock_exception_is_unavailable_not_invalid_actor():
    def broken():raise ValueError('PRIVATE-CLOCK-ERROR')
    app,_=setup(clock=broken)
    with pytest.raises(HTTPException) as error:enforce_actor_limit(request(app=app),{'id':'worker','tenant_id':'one'})
    assert error.value.status_code==503 and 'PRIVATE' not in str(error.value.detail)

def test_both_peer_and_verified_actor_limits_are_charged():
    app,_=setup(requests=2)
    user={'id':'worker','tenant_id':'one'}
    for _ in range(2):
        req=request(app=app)
        assert enforce_peer_limit(req).allowed
        assert enforce_actor_limit(req,user) is user
    with pytest.raises(HTTPException) as error:enforce_peer_limit(request(app=app))
    assert error.value.status_code==429
