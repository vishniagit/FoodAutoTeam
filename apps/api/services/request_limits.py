"""Bounded, process-local fixed-window limiter foundation.

Not mounted as middleware here. Only a verified actor may supply tenant/subject;
peer host must come from the transport, never Forwarded/X-Forwarded-For headers.
Active counters are never evicted: capacity exhaustion rejects new identities.
"""
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import heapq
import json
import math
import re
import threading
import time
from typing import Callable,Mapping
from types import MappingProxyType

SCOPES=('authenticated','login','public','health')

@dataclass(frozen=True)
class LimitPolicy:
    requests:int
    window_seconds:int
    def __post_init__(self)->None:
        if type(self.requests) is not int or not 1<=self.requests<=10000:raise ValueError('requests must be an integer from 1 to 10000')
        if type(self.window_seconds) is not int or not 1<=self.window_seconds<=3600:raise ValueError('window_seconds must be an integer from 1 to 3600')

@dataclass(frozen=True)
class Decision:
    allowed:bool
    retry_after:int
    remaining:int
    reason:str

@dataclass(frozen=True)
class LimitConfig:
    enabled:bool
    max_keys:int
    policies:Mapping[str,LimitPolicy]
    def __post_init__(self)->None:
        if type(self.enabled) is not bool:raise ValueError('enabled must be a boolean')
        if type(self.max_keys) is not int or not 1<=self.max_keys<=100000:raise ValueError('max_keys must be an integer from 1 to 100000')
        if set(self.policies)!=set(SCOPES) or any(not isinstance(value,LimitPolicy) for value in self.policies.values()):raise ValueError('Exactly four declared policies are required')
        object.__setattr__(self,'policies',MappingProxyType(dict(self.policies)))

def config_from_env(environ:Mapping[str,str])->LimitConfig:
    def integer(name:str,default:int,minimum:int,maximum:int)->int:
        value=environ.get(name,str(default))
        if not isinstance(value,str) or not re.fullmatch(r'[0-9]+',value):raise ValueError(f'{name} must be a bounded integer')
        result=int(value)
        if not minimum<=result<=maximum:raise ValueError(f'{name} is outside supported bounds')
        return result
    enabled=environ.get('REQUEST_LIMITS_ENABLED','true')
    if enabled not in {'true','false'}:raise ValueError('REQUEST_LIMITS_ENABLED must be true or false')
    policies={}
    for scope,default in [('authenticated',600),('login',30),('public',1200),('health',120)]:
        prefix='REQUEST_LIMIT_'+scope.upper()
        policies[scope]=LimitPolicy(integer(prefix+'_REQUESTS',default,1,10000),integer(prefix+'_WINDOW_SECONDS',60,1,3600))
    return LimitConfig(enabled=='true',integer('REQUEST_LIMITS_MAX_KEYS',10000,1,100000),policies)

def _identity_digest(values:list[str])->str:
    return hashlib.sha256(json.dumps(values,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def authenticated_key(verified_actor:Mapping[str,object])->str:
    tenant,subject=verified_actor.get('tenant_id'),verified_actor.get('id')
    if not isinstance(tenant,str) or not tenant or len(tenant)>512:raise ValueError('Verified tenant and actor identities are required')
    if not isinstance(subject,str) or not subject or len(subject)>512:raise ValueError('Verified tenant and actor identities are required')
    return _identity_digest(['authenticated',tenant,subject])
def peer_key(scope:str,transport_peer_host:str|None)->str:
    if scope not in {'login','public','health'}:raise ValueError('Peer scope must be login/public/health')
    if transport_peer_host is None:transport_peer_host='unknown-peer'
    if not isinstance(transport_peer_host,str) or not transport_peer_host or len(transport_peer_host)>255:raise ValueError('Invalid transport peer host')
    return _identity_digest([scope,transport_peer_host])

@dataclass
class _Window:
    expires:float
    used:int

class RequestLimiter:
    def __init__(self,config:LimitConfig,clock:Callable[[],float]=time.monotonic)->None:
        self.enabled=config.enabled;self.max_keys=config.max_keys
        self.policies=config.policies;self.clock=clock
        self._entries:OrderedDict[tuple[str,str],_Window]=OrderedDict()
        self._expiry:list[tuple[float,tuple[str,str]]]=[]
        self._lock=threading.Lock();self._last_time=float('-inf')
    def _time(self)->float:
        try:value=self.clock()
        except Exception:raise RuntimeError('Limiter clock is unavailable') from None
        if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value):raise RuntimeError('Limiter clock must be finite monotonic seconds')
        # A faulty regressing injected clock cannot reset a window early.
        self._last_time=max(self._last_time,float(value));return self._last_time
    def check(self,scope:str,identity_hash:str)->Decision:
        if scope not in self.policies:raise ValueError('Unknown limiter policy')
        if not isinstance(identity_hash,str) or not re.fullmatch('[a-f0-9]{64}',identity_hash):raise ValueError('Identity must be a server-computed SHA256 digest')
        policy=self.policies[scope]
        if not self.enabled:return Decision(True,0,policy.requests,'disabled')
        with self._lock:
            instant=self._time()
            while self._expiry and self._expiry[0][0]<=instant:
                expires,key=heapq.heappop(self._expiry)
                row=self._entries.get(key)
                if row and row.expires==expires:del self._entries[key]
            key=(scope,identity_hash);row=self._entries.get(key)
            if row is None:
                if len(self._entries)>=self.max_keys:
                    retry=max(1,math.ceil(self._expiry[0][0]-instant))
                    return Decision(False,retry,0,'capacity')
                expires=instant+policy.window_seconds
                if not math.isfinite(expires) or expires<=instant:raise RuntimeError('Limiter clock exceeds supported precision')
                row=_Window(expires,0);self._entries[key]=row
                heapq.heappush(self._expiry,(row.expires,key))
            self._entries.move_to_end(key)
            if row.used>=policy.requests:return Decision(False,max(1,math.ceil(row.expires-instant)),0,'limit')
            row.used+=1;return Decision(True,0,policy.requests-row.used,'allowed')
    def authenticated(self,verified_actor:Mapping[str,object])->Decision:
        return self.check('authenticated',authenticated_key(verified_actor))
    def peer(self,scope:str,transport_peer_host:str|None)->Decision:
        return self.check(scope,peer_key(scope,transport_peer_host))
    def snapshot(self)->dict[str,bool|int|str]:
        """Safe aggregate diagnostic: never raw identities, IPs, tokens or digests."""
        with self._lock:
            return {'enabled':self.enabled,'tracked_keys':len(self._entries),'expiry_entries':len(self._expiry),
                    'max_keys':self.max_keys,'distributed':False,'algorithm':'fixed_window'}
