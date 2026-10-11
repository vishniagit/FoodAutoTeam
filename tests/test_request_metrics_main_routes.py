"""Current app topology: included routers without additional include prefixes.

FastAPI 0.142.2 routes are lazy included wrappers. This verifies actual main
lifespan registration, not synthetic collector registration or request paths.
"""
import json
import pytest
from apps.api.main import app
from test_api import client,login
from test_http_observability import capture


def events(caplog):
    return [json.loads(record.message) for record in caplog.records if record.name=='slimteam.http']


def test_included_dashboard_history_is_classified_in_main_lifespan(client,monkeypatch,caplog):
    login(client);capture(monkeypatch,caplog);caplog.clear()
    response=client.get('/dashboard-history',params={'internal_test_query':'MUST_NOT_LOG_QUERY'})
    assert response.status_code==200,response.text
    summaries=events(caplog)
    assert summaries[-1]['route_template']=='/dashboard-history'
    assert set(summaries[-1])=={'method','route_template','status_class','elapsed_ms'}
    assert 'MUST_NOT_LOG_QUERY' not in caplog.text and 'internal_test_query' not in caplog.text
    assert any(row['route_template']=='/dashboard-history' for row in app.state.request_metrics.snapshot('demo')['series'])


def test_included_dynamic_process_map_logs_template_without_identity(client,monkeypatch,caplog):
    login(client);capture(monkeypatch,caplog);caplog.clear()
    identity='UNREGISTERED_PRIVATE_MAP_ID'
    response=client.get('/process-maps/'+identity,params={'secret':'PRIVATE_QUERY_VALUE'})
    assert response.status_code==404,response.text
    summary=events(caplog)[-1]
    assert summary['route_template']=='/process-maps/{identity}'
    assert summary['status_class']=='4xx'
    assert identity not in caplog.text and 'PRIVATE_QUERY_VALUE' not in caplog.text
    assert any(row['route_template']=='/process-maps/{identity}' for row in app.state.request_metrics.snapshot('demo')['series'])


@pytest.mark.parametrize('path',['/design/assets','/ledger/pnl'])
def test_existing_included_domain_templates_are_classified(client,monkeypatch,caplog,path):
    login(client);capture(monkeypatch,caplog);caplog.clear()
    response=client.get(path);assert response.status_code==200,response.text
    assert events(caplog)[-1]['route_template']==path


def test_unregistered_request_remains_unclassified_and_raw_path_never_logged(client,monkeypatch,caplog):
    login(client);capture(monkeypatch,caplog);caplog.clear()
    response=client.get('/PRIVATE_UNREGISTERED_RESOURCE/SECRET_OBJECT',params={'token':'SECRET_QUERY'})
    assert response.status_code==404
    assert events(caplog)[-1]['route_template']=='unclassified'
    assert 'PRIVATE_UNREGISTERED_RESOURCE' not in caplog.text and 'SECRET_OBJECT' not in caplog.text and 'SECRET_QUERY' not in caplog.text
