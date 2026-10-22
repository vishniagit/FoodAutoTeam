import json,logging
from types import SimpleNamespace
import pytest
from starlette.requests import Request
from apps.api.services import http_observability as observed
from apps.api.services.request_metrics import RequestMetrics
from test_api import client


def request(collector,tenant='one',route='/catalog/{id}',path='/catalog/private-client',query=b'access_token=SECRET',method='GET'):
    app=SimpleNamespace(state=SimpleNamespace(request_metrics=collector))
    return Request({'type':'http','method':method,'path':path,'query_string':query,
        'headers':[(b'authorization',b'Bearer TOPSECRET'),(b'x-tenant-id',b'forged')],
        'server':('localhost',80),'scheme':'http','client':('127.0.0.1',1000),'app':app,
        'route':SimpleNamespace(path=route),'state':{'verified_tenant':tenant}})


def capture(monkeypatch,caplog):
    monkeypatch.setattr(observed.logger,'handlers',[caplog.handler])
    monkeypatch.setattr(observed.logger,'propagate',False)
    monkeypatch.setattr(observed.logger,'level',logging.INFO)


def test_safe_log_and_metrics_exclude_sensitive_request_data(monkeypatch,caplog):
    capture(monkeypatch,caplog);collector=RequestMetrics();collector.register_routes(['/catalog/{id}'])
    observed.observe_http(request(collector),200,0.125)
    event=json.loads(caplog.records[-1].message)
    assert event=={'method':'GET','route_template':'/catalog/{id}','status_class':'2xx','elapsed_ms':125.0}
    assert collector.snapshot('one')['recorded_requests']==1
    assert collector.snapshot('forged')['recorded_requests']==0
    assert not any(word in caplog.text for word in ('SECRET','private-client','127.0.0.1','one'))


def test_unauthenticated_request_not_assigned_to_header_tenant(monkeypatch,caplog):
    capture(monkeypatch,caplog);collector=RequestMetrics()
    observed.observe_http(request(collector,tenant=None),401,0.01)
    assert collector.snapshot('forged')['no_data'] and collector.snapshot('one')['no_data']
    assert json.loads(caplog.records[-1].message)['status_class']=='4xx'


def test_unregistered_template_has_no_raw_path_in_log(monkeypatch,caplog):
    capture(monkeypatch,caplog);collector=RequestMetrics()
    observed.observe_http(request(collector,route='/unknown/private-customer'),404,0.01)
    assert json.loads(caplog.records[-1].message)['route_template']=='unclassified'
    assert 'private' not in caplog.text


def test_broken_metrics_does_not_raise_or_log_error_payload(monkeypatch,caplog):
    capture(monkeypatch,caplog);collector=RequestMetrics()
    def fail(*args):raise RuntimeError('SECRET-FAILURE')
    monkeypatch.setattr(collector,'record',fail)
    observed.observe_http(request(collector),200,1)
    assert json.loads(caplog.records[-1].message)=={'code':'HTTP_METRICS_UNAVAILABLE'}
    assert 'SECRET' not in caplog.text


@pytest.mark.parametrize('duration',[float('nan'),float('inf'),-1])
def test_invalid_duration_does_not_create_metrics_or_log(monkeypatch,caplog,duration):
    capture(monkeypatch,caplog);collector=RequestMetrics()
    observed.observe_http(request(collector),200,duration)
    assert not caplog.records and collector.snapshot('one')['no_data']



def test_nested_v2_router_logs_registered_effective_template(client,monkeypatch,caplog):
    from test_api import login
    capture(monkeypatch,caplog)
    login(client)
    assert client.get('/v2/settings/roles').status_code==200
    events=[json.loads(record.message) for record in caplog.records if record.message.startswith('{')]
    assert events[-1]['route_template']=='/v2/settings/roles'
    assert events[-1]['route_template']!='unclassified'
