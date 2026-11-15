"""Bounded, volatile HTTP aggregates; never stores request URLs or identities."""
from bisect import bisect_left
from datetime import datetime,timezone
import math,re
from threading import RLock
from collections.abc import Callable,Iterable
from typing import TypedDict


class HTTPEvent(TypedDict):
    method:str
    route_template:str
    status_class:str
    elapsed_ms:float


class HistogramBucket(TypedDict):
    upper_bound_ms:int|None
    count:int


class SeriesCounters(TypedDict):
    count:int
    errors:int
    rate_limited:int
    latency_ms_sum:float
    latency_clamped:int
    buckets:list[int]


class SeriesSnapshot(TypedDict):
    method:str
    route_template:str
    status_class:str
    count:int
    errors:int
    rate_limited:int
    latency_mean_ms:float
    latency_clamped:int
    latency_buckets:list[HistogramBucket]


class MetricsSnapshot(TypedDict):
    since:str
    as_of:str
    backend:str
    volatile:bool
    process_series_limit:int
    no_data:bool
    recorded_requests:int
    errors:int
    rate_limited:int
    latency_mean_ms:float|None
    latency_clamped:int
    latency_buckets:list[HistogramBucket]
    series:list[SeriesSnapshot]
    dropped_requests:int|None
    limitations:str

METHODS=frozenset({'GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'})
BOUNDS=(5,10,25,50,100,250,500,1000,2500,10000)
MAX_LATENCY_MS=600000
SEGMENT=r'(?:[A-Za-z0-9_.-]+|\{[A-Za-z_][A-Za-z0-9_]*(?::[A-Za-z]+)?\})'
TEMPLATE=re.compile(r'/(?:'+SEGMENT+r'(?:/'+SEGMENT+r')*/?)?\Z')


def now()->datetime:return datetime.now(timezone.utc)


class RequestMetrics:
    def __init__(self,max_series:int=1000,clock:Callable[[],datetime]=now)->None:
        if type(max_series) is not int or not 1<=max_series<=1000:raise ValueError('Series capacity must be 1..1000')
        self._lock=RLock();self._clock=clock;self._max_series=max_series
        self._routes:set[str]=set()
        self._series:dict[tuple[str,str,str,str],SeriesCounters]={}
        self._dropped:dict[str,int]={}
        self._since=self._timestamp()

    def _timestamp(self)->str:
        value=self._clock()
        if value.tzinfo is None:value=value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()

    def register_routes(self,templates:Iterable[object])->None:
        """Only application-owned registered path templates, not request paths."""
        with self._lock:
            for template in templates:
                if len(self._routes)>=4000:break  # all application templates; the platform added more than 1000
                if isinstance(template,str) and len(template)<=200 and TEMPLATE.fullmatch(template) and not any(part in {'.','..'} for part in template.split('/')):
                    self._routes.add(template)

    def reset(self)->None:
        """Internal lifecycle/test operation; no public HTTP reset endpoint."""
        with self._lock:
            self._series.clear();self._dropped.clear();self._since=self._timestamp()

    def _safe(self,method:object,route_template:object,status_code:object,elapsed_seconds:object)->HTTPEvent|None:
        if not isinstance(status_code,int) or isinstance(status_code,bool) or not 100<=status_code<=599:return None
        if not isinstance(elapsed_seconds,(int,float)) or isinstance(elapsed_seconds,bool):return None
        try:elapsed=float(elapsed_seconds)
        except (ValueError,OverflowError):return None
        if not math.isfinite(elapsed) or elapsed<0:return None
        canonical=route_template if isinstance(route_template,str) and route_template in self._routes else 'unclassified'
        canonical_method=method if isinstance(method,str) and method in METHODS else 'OTHER'
        return {'method':canonical_method,'route_template':canonical,'status_class':f'{status_code//100}xx',
            'elapsed_ms':round(min(elapsed*1000,MAX_LATENCY_MS),3)}

    def safe_http_event(self,method:object,route_template:object,status_code:object,elapsed_seconds:object)->HTTPEvent|None:
        """Optional structured logging payload with exactly four safe fields."""
        with self._lock:return self._safe(method,route_template,status_code,elapsed_seconds)

    def record(self,tenant:object,method:object,route_template:object,status_code:object,elapsed_seconds:object)->bool:
        # Tenant is supplied by verified authentication state, never a header/query.
        if not isinstance(tenant,str) or not tenant or len(tenant)>200 or any(ord(c)<32 for c in tenant):return False
        if not isinstance(status_code,int) or not isinstance(elapsed_seconds,(int,float)):return False
        with self._lock:
            safe=self._safe(method,route_template,status_code,elapsed_seconds)
            if safe is None:return False
            identity=(tenant,safe['method'],safe['route_template'],safe['status_class'])
            row=self._series.get(identity)
            if row is None:
                if len(self._series)>=self._max_series:
                    if tenant in self._dropped:self._dropped[tenant]+=1
                    return False
                row={'count':0,'errors':0,'rate_limited':0,'latency_ms_sum':0.0,'latency_clamped':0,'buckets':[0]*(len(BOUNDS)+1)}
                self._series[identity]=row;self._dropped.setdefault(tenant,0)
            row['count']+=1;row['errors']+=int(status_code>=400);row['rate_limited']+=int(status_code==429)
            row['latency_ms_sum']+=safe['elapsed_ms'];row['latency_clamped']+=int(elapsed_seconds>MAX_LATENCY_MS/1000)
            row['buckets'][bisect_left(BOUNDS,safe['elapsed_ms'])]+=1
            return True

    def snapshot(self,tenant:str)->MetricsSnapshot:
        with self._lock:
            series:list[SeriesSnapshot]=[]
            total=errors=limited=clamped=0;duration=0.0;buckets=[0]*(len(BOUNDS)+1)
            for (owner,method,template,status),row in sorted(self._series.items()):
                if owner!=tenant:continue
                series.append({'method':method,'route_template':template,'status_class':status,'count':row['count'],
                    'errors':row['errors'],'rate_limited':row['rate_limited'],'latency_mean_ms':round(row['latency_ms_sum']/row['count'],3),
                    'latency_clamped':row['latency_clamped'],'latency_buckets':self._histogram(row['buckets'])})
                total+=row['count'];errors+=row['errors'];limited+=row['rate_limited'];clamped+=row['latency_clamped'];duration+=row['latency_ms_sum']
                for index,count in enumerate(row['buckets']):buckets[index]+=count
            dropped=self._dropped.get(tenant)
            return {'since':self._since,'as_of':self._timestamp(),'backend':'process_local_memory','volatile':True,
                'process_series_limit':self._max_series,'no_data':not series,'recorded_requests':total,'errors':errors,'rate_limited':limited,
                'latency_mean_ms':round(duration/total,3) if total else None,'latency_clamped':clamped,
                'latency_buckets':self._histogram(buckets),'series':series,'dropped_requests':dropped,
                'limitations':'Only this process and authenticated tenant requests. Memory resets on restart. Capacity is shared without eviction or guaranteed tenant fairness; untracked tenants have no drop counter. No Prometheus/Grafana, persistence, cross-instance aggregation or external monitoring.'}

    @staticmethod
    def _histogram(counts:list[int])->list[HistogramBucket]:
        return [{'upper_bound_ms':upper,'count':count} for upper,count in zip((*BOUNDS,None),counts)]


metrics=RequestMetrics()
