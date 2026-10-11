from concurrent.futures import ThreadPoolExecutor
import pytest
from apps.api.services.request_limits import RequestLimiter,LimitPolicy,LimitConfig,SCOPES,config_from_env,authenticated_key,peer_key

class Clock:
    value=0
    def __call__(self):return self.value

def limiter(requests=2,window=10,max_keys=10,enabled=True):
    clock=Clock();config=LimitConfig(enabled,max_keys,{scope:LimitPolicy(requests,window) for scope in SCOPES})
    return RequestLimiter(config,clock),clock

def actor(tenant='one',subject='worker'):
    return {'tenant_id':tenant,'id':subject,'roles':['head']}

def test_fixed_window_exact_boundary_and_retry_after():
    limits,clock=limiter()
    assert limits.authenticated(actor()).remaining==1
    assert limits.authenticated(actor()).remaining==0
    clock.value=1.2
    denied=limits.authenticated(actor())
    assert not denied.allowed and denied.retry_after==9 and denied.reason=='limit'
    clock.value=9.999
    assert limits.authenticated(actor()).retry_after==1
    clock.value=10
    assert limits.authenticated(actor()).allowed

def test_keys_separate_tenants_actors_and_classification():
    limits,_=limiter(requests=1)
    assert limits.authenticated(actor()).allowed
    assert not limits.authenticated(actor()).allowed
    assert limits.authenticated(actor('two')).allowed
    assert limits.authenticated(actor(subject='other')).allowed
    for scope in ('login','public','health'):
        assert limits.peer(scope,'127.0.0.1').allowed
        assert not limits.peer(scope,'127.0.0.1').allowed
        assert limits.peer(scope,'127.0.0.2').allowed
    assert authenticated_key(actor('ab','c'))!=authenticated_key(actor('a','bc'))
    assert peer_key('login','127.0.0.1')!=peer_key('public','127.0.0.1')

def test_capacity_never_evicts_active_counters_or_fails_open():
    limits,clock=limiter(requests=2,max_keys=2)
    assert limits.authenticated(actor(subject='first')).allowed
    assert limits.authenticated(actor(subject='second')).allowed
    for index in range(200):
        decision=limits.authenticated(actor(subject=f'attacker-{index}'))
        assert not decision.allowed and decision.reason=='capacity' and decision.retry_after==10
    assert limits.authenticated(actor(subject='first')).allowed
    assert not limits.authenticated(actor(subject='first')).allowed
    snapshot=limits.snapshot()
    assert snapshot['tracked_keys']==snapshot['expiry_entries']==2
    clock.value=10
    assert limits.authenticated(actor(subject='new')).allowed
    assert limits.snapshot()['tracked_keys']==limits.snapshot()['expiry_entries']==1

def test_expired_keys_reclaimed_without_dropping_unexpired_health_window():
    clock=Clock();policies={scope:LimitPolicy(1,5 if scope=='authenticated' else 20) for scope in SCOPES}
    limits=RequestLimiter(LimitConfig(True,2,policies),clock)
    assert limits.authenticated(actor()).allowed
    assert limits.peer('health','127.0.0.1').allowed
    clock.value=5
    assert limits.authenticated(actor(subject='new')).allowed
    assert not limits.peer('health','127.0.0.1').allowed
    assert limits.authenticated(actor(subject='third')).reason=='capacity'

def test_simultaneous_requests_cannot_exceed_window():
    limits,_=limiter(requests=20)
    with ThreadPoolExecutor(max_workers=12) as pool:
        result=list(pool.map(lambda _:limits.authenticated(actor()),range(100)))
    assert sum(item.allowed for item in result)==20
    assert all(item.retry_after==10 for item in result if not item.allowed)

def test_clock_regression_and_nonfinite_clock_fail_closed():
    limits,clock=limiter(requests=1)
    clock.value=5;assert limits.authenticated(actor()).allowed
    clock.value=0;assert not limits.authenticated(actor()).allowed
    clock.value=14;assert not limits.authenticated(actor()).allowed
    clock.value=15;assert limits.authenticated(actor()).allowed
    clock.value=float('nan')
    with pytest.raises(RuntimeError):limits.authenticated(actor())
    clock.value=1e308
    with pytest.raises(RuntimeError):limits.authenticated(actor(subject='huge-clock'))

@pytest.mark.parametrize('config',[{'REQUEST_LIMITS_ENABLED':'yes'},{'REQUEST_LIMITS_MAX_KEYS':'0'},{'REQUEST_LIMITS_MAX_KEYS':'100001'},
    {'REQUEST_LIMIT_LOGIN_REQUESTS':'0'},{'REQUEST_LIMIT_LOGIN_REQUESTS':'10001'},{'REQUEST_LIMIT_PUBLIC_WINDOW_SECONDS':'3601'},
    {'REQUEST_LIMIT_HEALTH_WINDOW_SECONDS':'0'},{'REQUEST_LIMIT_AUTHENTICATED_REQUESTS':'2.5'},{'REQUEST_LIMIT_AUTHENTICATED_REQUESTS':'-1'},
    {'REQUEST_LIMIT_AUTHENTICATED_REQUESTS':'true'}])
def test_env_bounds_do_not_silently_disable(config):
    with pytest.raises(ValueError):config_from_env(config)

def test_enabled_defaults_explicit_disable_and_immutable_policies():
    config=config_from_env({})
    assert config.enabled and config.max_keys==10000 and config.policies['authenticated'].requests==600
    assert config.policies['login'].requests==30
    assert config.policies['public'].requests==1200
    with pytest.raises(TypeError):config.policies['login']=LimitPolicy(999,60)
    disabled=RequestLimiter(config_from_env({'REQUEST_LIMITS_ENABLED':'false','DEMO_MODE':'false'}))
    assert disabled.authenticated(actor()).reason=='disabled' and disabled.snapshot()['tracked_keys']==0
    assert config_from_env({'DEMO_MODE':'true'}).enabled

@pytest.mark.parametrize('user',[{}, {'tenant_id':'one'}, {'tenant_id':'one','id':''},{'tenant_id':True,'id':'x'}, {'tenant_id':'one','id':'x'*513}])
def test_requires_verified_actor_structure(user):
    with pytest.raises(ValueError):authenticated_key(user)

def test_no_bearer_oidc_or_privileged_role_bypass_and_safe_diagnostics():
    limits,_=limiter(requests=1)
    user={**actor(),'roles':['admin'],'authorization':'Bearer UNVERIFIED','origin':'trusted','demo':False}
    assert limits.authenticated(user).allowed
    assert not limits.authenticated({**user,'authorization':'Bearer DIFFERENT','demo':True}).allowed
    snapshot=limits.snapshot()
    assert 'worker' not in str(snapshot) and 'UNVERIFIED' not in str(snapshot) and '127.0.0.1' not in str(snapshot)
    assert not snapshot['distributed']

def test_missing_peer_shared_key_and_headers_not_accepted():
    limits,_=limiter(requests=1)
    assert limits.peer('login',None).allowed
    assert not limits.peer('login',None).allowed
    with pytest.raises(TypeError):limits.peer('login','127.0.0.1',headers={'X-Forwarded-For':'9.9.9.9'})
    with pytest.raises(ValueError):limits.peer('authenticated','127.0.0.1')
    with pytest.raises(ValueError):limits.check('arbitrary',peer_key('login','127.0.0.1'))
    with pytest.raises(ValueError):limits.check('login','raw-private-peer')

@pytest.mark.parametrize('requests,window',[(True,10),(0,10),(10001,10),(2,False),(2,0),(2,3601),(2.0,10)])
def test_policy_bounds(requests,window):
    with pytest.raises(ValueError):LimitPolicy(requests,window)

def test_memory_stays_bounded_across_many_expirations():
    limits,clock=limiter(requests=1,max_keys=3)
    for index in range(1000):
        clock.value=index*10
        assert limits.authenticated(actor(subject=str(index))).allowed
        assert limits.snapshot()['tracked_keys']==limits.snapshot()['expiry_entries']==1
