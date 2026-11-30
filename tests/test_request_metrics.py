from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import json,math
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from apps.api.domains.platform_v3.admin_knowledge import router
from apps.api.security import actor
from apps.api.services.request_metrics import RequestMetrics,BOUNDS


@pytest.fixture
def metrics_api():
    collector=RequestMetrics();collector.register_routes(['/catalog/{sku_id}','/tasks','/request-metrics'])
    app=FastAPI();app.state.request_metrics=collector;app.include_router(router, prefix='/v3')
    user={'id':'head','tenant_id':'one','roles':['head'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as client:yield client,collector,user


def test_authenticated_tenant_snapshot_does_not_expose_other_series_or_occupancy(metrics_api):
    client,collector,user=metrics_api
    collector.record('one','GET','/tasks',200,.025)
    collector.record('one','POST','/tasks',429,.050)
    collector.record('two','GET','/catalog/{sku_id}',500,1)
    result=client.get('/v3/settings/request-metrics')
    assert result.status_code==200 and result.headers['cache-control']=='no-store'
    data=result.json();assert data['recorded_requests']==2 and data['errors']==1 and data['rate_limited']==1
    assert len(data['series'])==2 and all(row['route_template']=='/tasks' for row in data['series'])
    assert 'two' not in result.text and 'catalog' not in result.text
    assert not {'global_series_count','total_tenants','global_dropped'}&data.keys()
    user['tenant_id']='two';assert client.get('/v3/settings/request-metrics').json()['recorded_requests']==1
    user['roles']=['buyer'];assert client.get('/v3/settings/request-metrics').status_code==403


def test_registered_templates_only_and_safe_json_log_fields():
    collector=RequestMetrics();collector.register_routes(['/catalog/{sku_id}','/secret?token=private','/bad\nheader','https://private.test','/..'])
    assert collector.record('one','CUSTOM secret','/catalog/private-sku?cost=999&token=private',200,.1)
    snapshot=collector.snapshot('one');row=snapshot['series'][0]
    assert row['method']=='OTHER' and row['route_template']=='unclassified'
    logged=collector.safe_http_event('GET','/catalog/{sku_id}',200,.123)
    assert logged=={'method':'GET','route_template':'/catalog/{sku_id}','status_class':'2xx','elapsed_ms':123.0}
    encoded=json.dumps(collector.safe_http_event('secret auth','/secret?token=private',500,.1))
    assert 'private' not in encoded and 'auth' not in encoded
    assert set(logged)=={'method','route_template','status_class','elapsed_ms'}
    assert not {'price','cost','tenant','actor','query','body','headers','ip'}&logged.keys()


@pytest.mark.parametrize('elapsed',[float('nan'),float('inf'),float('-inf'),-1,True,'0.1',None,10**400])
def test_invalid_duration_is_safely_ignored(elapsed):
    collector=RequestMetrics()
    assert collector.record('one','GET','/unknown',200,elapsed) is False
    assert collector.safe_http_event('GET','/unknown',200,elapsed) is None
    assert collector.snapshot('one')['recorded_requests']==0


@pytest.mark.parametrize('status',[True,200.0,'200',0,600])
def test_status_is_strict_bounded_integer(status):
    collector=RequestMetrics()
    assert collector.record('one','GET','/unknown',status,.1) is False


def test_histogram_non_cumulative_edges_clamping_and_detached_snapshot():
    collector=RequestMetrics();collector.register_routes(['/tasks'])
    for milliseconds in (0,5,5.001,10,10000,10001,900000):collector.record('one','GET','/tasks',200,milliseconds/1000)
    data=collector.snapshot('one')
    assert [b['upper_bound_ms'] for b in data['latency_buckets']]==[*BOUNDS,None]
    counts=[b['count'] for b in data['latency_buckets']]
    assert counts[0]==2 and counts[1]==2 and counts[-2]==1 and counts[-1]==2
    assert sum(counts)==7 and data['latency_clamped']==1 and math.isfinite(data['latency_mean_ms'])
    data['series'][0]['count']=999;data['latency_buckets'][0]['count']=999
    assert collector.snapshot('one')['recorded_requests']==7
    assert collector.snapshot('one')['latency_buckets'][0]['count']==2


def test_process_capacity_preserves_active_tenants_and_no_unknown_tenant_counters():
    collector=RequestMetrics(max_series=2);collector.register_routes(['/tasks','/catalog'])
    assert collector.record('one','GET','/tasks',200,.1)
    assert collector.record('two','GET','/tasks',200,.1)
    assert collector.record('one','POST','/catalog',200,.1) is False
    for index in range(1000):assert collector.record(f'untracked-{index}','GET','/tasks',200,.1) is False
    assert collector.record('two','GET','/tasks',200,.2)
    assert collector.snapshot('one')['dropped_requests']==1
    assert collector.snapshot('two')['recorded_requests']==2 and collector.snapshot('two')['dropped_requests']==0
    unknown=collector.snapshot('untracked-999')
    assert unknown['no_data'] is True and unknown['dropped_requests'] is None and unknown['series']==[]
    assert len(collector._series)==2 and len(collector._dropped)==2


def test_threadsafe_counts_buckets_and_independent_tenant_series():
    collector=RequestMetrics();collector.register_routes(['/tasks'])
    def record(index):return collector.record('one' if index%2 else 'two','GET','/tasks',429 if index%3==0 else 200,.01)
    with ThreadPoolExecutor(max_workers=8) as pool:assert all(pool.map(record,range(1200)))
    one=collector.snapshot('one');two=collector.snapshot('two')
    assert one['recorded_requests']==600 and two['recorded_requests']==600
    assert one['rate_limited']==200 and two['rate_limited']==200
    assert sum(b['count'] for b in one['latency_buckets'])==600


def test_since_reset_uses_injected_clock_and_keeps_registered_templates():
    instant=[datetime(2026,10,6,tzinfo=timezone.utc)]
    collector=RequestMetrics(clock=lambda:instant[0]);collector.register_routes(['/tasks'])
    collector.record('one','GET','/tasks',200,.1)
    before=collector.snapshot('one');instant[0]+=timedelta(hours=1)
    assert collector.snapshot('one')['since']==before['since']
    collector.reset();after=collector.snapshot('one')
    assert after['since']==instant[0].isoformat() and after['recorded_requests']==0 and after['dropped_requests'] is None
    collector.record('one','GET','/tasks',200,.1)
    assert collector.snapshot('one')['series'][0]['route_template']=='/tasks'


def test_missing_collector_returns_unavailable_and_invalid_tenants_not_recorded(metrics_api):
    client,collector,_=metrics_api
    for tenant in (None,'',True,'x'*201,'private\nheader'):
        assert collector.record(tenant,'GET','/tasks',200,.1) is False
    del client.app.state.request_metrics
    assert client.get('/v3/settings/request-metrics').status_code==503


def test_registration_memory_limit_and_finite_very_large_elapsed():
    collector=RequestMetrics();collector.register_routes([f'/registered-{i}' for i in range(4500)])
    assert len(collector._routes)==4000
    assert collector.record('one','GET','/registered-4200',200,1e308)
    result=collector.snapshot('one')
    assert result['series'][0]['route_template']=='unclassified' and result['latency_mean_ms']==600000
    json.dumps(result,allow_nan=False)
