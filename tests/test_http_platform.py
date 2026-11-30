"""Real application authentication, middleware and tenant observability checks."""
import json
import logging
import pytest
from apps.api.main import app
from apps.api import security
from apps.api.services.request_limits import LimitConfig,LimitPolicy,RequestLimiter
from test_api import client,login


def install_limits(*,authenticated=600,public=1200,login_requests=30,health=120):
    clock=[100.0]
    app.state.request_limiter=RequestLimiter(LimitConfig(True,100,{
        'authenticated':LimitPolicy(authenticated,60),'public':LimitPolicy(public,60),
        'login':LimitPolicy(login_requests,60),'health':LimitPolicy(health,60)}),clock=lambda:clock[0])
    return clock


def claims(monkeypatch):
    monkeypatch.setattr(security,'verified_claims',lambda token,audience:{
        'sub':'verified-'+token,'tenant_id':'org-'+token,'realm_access':{'roles':['head']}})


def test_authenticated_rate_limit_counts_429_and_window_recovers(client):
    login(client);clock=install_limits(authenticated=1)
    assert client.get('/v3/me').status_code==200
    response=client.get('/v3/me')
    assert response.status_code==429 and response.headers['retry-after']=='60'
    assert response.headers['cache-control']=='no-store'
    snap=app.state.request_metrics.snapshot('demo')
    assert snap['rate_limited']==1 and snap['recorded_requests']==2
    clock[0]+=60
    assert client.get('/v3/me').status_code==200


def test_invalid_credentials_cannot_consume_actor_bucket(client,monkeypatch):
    install_limits(authenticated=1)
    def invalid(*args):raise security.HTTPException(401,'invalid')
    monkeypatch.setattr(security,'verified_claims',invalid)
    assert client.get('/v3/me',headers={'Authorization':'Bearer invalid'}).status_code==401
    assert app.state.request_metrics.snapshot('demo')['recorded_requests']==0
    login(client)
    assert client.get('/v3/me').status_code==200


def test_forwarded_headers_cannot_reset_peer_limit(client):
    install_limits(public=1)
    assert client.get('/v3/me',headers={'X-Forwarded-For':'192.0.2.1'}).status_code==401
    blocked=client.get('/v3/me',headers={'X-Forwarded-For':'192.0.2.2','Forwarded':'for=192.0.2.3'})
    assert blocked.status_code==429
    assert app.state.request_metrics.snapshot('demo')['recorded_requests']==0


def test_health_and_login_have_separate_peer_buckets(client):
    install_limits(public=1,health=1,login_requests=1)
    assert client.get('/v3/me').status_code==401
    assert client.get('/health').status_code==200
    assert client.get('/health').status_code==429
    assert client.post('/auth/local/login',json={'login':'missing','password':'synthetic-password'}).status_code==401
    assert client.post('/auth/local/login',json={'login':'missing','password':'synthetic-password'}).status_code==429


def test_verified_tenants_have_distinct_actor_buckets_and_metrics(client,monkeypatch):
    claims(monkeypatch);install_limits(authenticated=2)
    a={'Authorization':'Bearer a'};b={'Authorization':'Bearer b'}
    assert client.get('/v3/me',headers=a).status_code==200
    assert client.get('/v3/me',headers=a).status_code==200
    assert client.get('/v3/me',headers=a).status_code==429
    assert client.get('/v3/me',headers=b).status_code==200
    assert client.get('/v3/settings/request-metrics',headers=b).json()['recorded_requests']==1
    assert app.state.request_metrics.snapshot('org-a')['rate_limited']==1
    assert app.state.request_metrics.snapshot('org-b')['rate_limited']==0


def test_metrics_role_and_no_store(client):
    assert client.get('/v3/settings/request-metrics').status_code==401
    login(client,'viewer')
    assert client.get('/v3/settings/request-metrics').status_code==403
    login(client,'head')
    result=client.get('/v3/settings/request-metrics')
    assert result.status_code==200 and result.headers['cache-control']=='no-store'
    assert result.json()['backend']=='process_local_memory'


def test_real_logs_and_metrics_never_record_raw_path_or_query(client):
    login(client)
    events=[]
    class Capture(logging.Handler):
        def emit(self,record):events.append(record.getMessage())
    handler=Capture();logger=logging.getLogger('slimteam.http');logger.addHandler(handler)
    try:
        assert client.get('/tasks/private-secret-id?code=callback-private-code').status_code in {404,405}
        assert client.patch('/v3/tasks/private-secret-id?code=callback-private-code',json={'status':'done','version':1}).status_code==404
    finally:logger.removeHandler(handler)
    encoded=json.dumps(events)+json.dumps(app.state.request_metrics.snapshot('demo'))
    assert 'private-secret-id' not in encoded and 'callback-private-code' not in encoded
    assert '/v3/tasks/{identity}' in encoded


def test_missing_limiter_fails_closed(client):
    del app.state.request_limiter
    result=client.get('/health')
    assert result.status_code==503 and result.headers['retry-after']=='1'


def test_logging_failure_does_not_undo_business_write(client,monkeypatch):
    login(client)
    monkeypatch.setattr(app.state.request_metrics,'record',lambda *args:(_ for _ in ()).throw(RuntimeError('private-data')))
    response=client.post('/v3/tasks',json={'title':'Monitoring isolated','role':'head'})
    assert response.status_code==201
    assert any(row['id']==response.json()['id'] for row in client.get('/v3/tasks').json()['items'])


def test_limits_fail_startup_on_invalid_configuration(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(tmp_path/'invalid.db'))
    monkeypatch.setenv('REQUEST_LIMIT_LOGIN_REQUESTS','0')
    with pytest.raises(ValueError,match='outside supported bounds'):
        with TestClient(app):pass


def test_health_says_whether_corporate_login_is_configured(client,monkeypatch):
    for key in ('OIDC_ISSUER','OIDC_CLIENT_ID','OIDC_REDIRECT_URI','OIDC_AUDIENCE'):monkeypatch.delenv(key,raising=False)
    assert client.get('/health').json()['oidc'] is False
    for key in ('OIDC_ISSUER','OIDC_CLIENT_ID','OIDC_REDIRECT_URI','OIDC_AUDIENCE'):monkeypatch.setenv(key,'https://idp.example')
    assert client.get('/health').json()['oidc'] is True


@pytest.mark.parametrize('mounted,path', [
    (False, '/health'), (True, '/api/health'), (True, '/public/v1/products'),
])
def test_disconnected_upload_does_not_raise_or_report_5xx(mounted, path, tmp_path, monkeypatch):
    import asyncio
    from apps.api import main
    from apps.api.platform_main import create_app

    seen = []
    monkeypatch.setattr(main, 'observe_http', lambda _request, status, _elapsed: seen.append(status))
    application = create_app(dist=tmp_path) if mounted else app
    sent = []

    async def receive():
        return {'type': 'http.disconnect'}

    async def send(message):
        sent.append(message)

    asyncio.run(application({
        'type': 'http', 'method': 'GET', 'path': path, 'root_path': '', 'query_string': b'',
        'headers': [], 'scheme': 'http', 'http_version': '1.1', 'client': ('127.0.0.1', 12345),
        'server': ('localhost', 80),
    }, receive, send))

    assert sent[0]['status'] == 499
    assert seen == ([] if path.startswith('/public/') else [499])


def test_chat_availability_matches_team_route_for_unlinked_and_inactive_employee(client):
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from apps.api.workspace_models import Employee

    login(client)
    identity = client.get('/v3/me').json()
    assert client.get('/v3/team/chats').status_code == 403
    assert identity['can_read_chats'] is False

    with Session(app.state.engine) as db:
        person = Employee(tenant_id='demo', name='Test employee', subject=identity['id'], roles=['head'])
        db.add(person)
        db.commit()
    assert client.get('/v3/me').json()['can_read_chats'] is True
    assert client.get('/v3/team/chats').status_code == 200

    with Session(app.state.engine) as db:
        db.scalar(select(Employee).where(Employee.subject == identity['id'])).active = False
        db.commit()
    assert client.get('/v3/me').status_code == 403
    assert client.get('/v3/team/chats').status_code == 403
