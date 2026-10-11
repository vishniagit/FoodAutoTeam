from pathlib import Path
import json
import subprocess
import time
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from apps.api.models import SKU,Task
from scripts import benchmark_api as bench


@pytest.mark.parametrize('url',['https://127.0.0.1:5555','http://localhost:5555','http://example.org:5555','http://127.0.0.1:80','http://127.0.0.1:5555/path','http://127.0.0.1:5555?x=1','http://127.0.0.1:5555#fragment','http://name:credential@127.0.0.1:5555','http://127.0.0.1','http://127.0.0.1:invalid'])
def test_only_new_literal_loopback_endpoint_allowed(url):
    with pytest.raises(ValueError):bench.loopback_endpoint(url)


@pytest.mark.parametrize('url,expected',[('http://127.0.0.1:5555',('127.0.0.1',5555)),('http://[::1]:5555/',('::1',5555))])
def test_loopback_addresses(url,expected):assert bench.loopback_endpoint(url)==expected


def test_percentile_formula_empty_singleton_and_errors_counted():
    assert bench.percentile([],95) is None and bench.percentile([7],95)==7
    assert bench.percentile([40,10,30,20],50)==25 and bench.percentile([40,10,30,20],95)==38.5
    result=bench.summary([(200,10),(429,20),('transport_error',30),(500,40)])
    assert result['count']==4 and result['failed'] and result['p95_ms']==38.5
    assert result['status_counts']=={'200':1,'429':1,'transport_error':1,'500':1}
    with pytest.raises(ValueError):bench.percentile([float('nan')],95)


def test_seed_is_deterministic_and_never_reads_environment_live_database(tmp_path,monkeypatch):
    live=tmp_path/'live.db';live.write_bytes(b'DO NOT TOUCH LIVE DATABASE')
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(live));fixture=tmp_path/'fixture.sqlite'
    metadata=bench.seed_fixture(fixture,1000);assert metadata['tasks']==metadata['catalog']==1000
    engine=create_engine('sqlite:///'+str(fixture))
    try:
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(SKU))==1000
            assert db.scalar(select(func.count()).select_from(Task))==1000
            task=db.get(Task,'benchmark-task-00000');assert task.title=='Синтетическая задача 00000' and task.role=='head'
            assert task.created_at.isoformat()=='2026-01-01T00:00:00'
            assert db.get(SKU,'benchmark-sku-00000').price==100
        assert live.read_bytes()==b'DO NOT TOUCH LIVE DATABASE'
        with pytest.raises(ValueError):bench.seed_fixture(fixture,1000)
    finally:engine.dispose()


def test_child_environment_excludes_inherited_credentials_and_overrides_live_database(tmp_path,monkeypatch):
    monkeypatch.setenv('OIDC_CLIENT_SECRET','DO_NOT_INHERIT');monkeypatch.setenv('DATABASE_URL','sqlite:///live.db');monkeypatch.setenv('REQUEST_LIMITS_ENABLED','false');monkeypatch.setenv('REQUEST_LIMIT_AUTHENTICATED_REQUESTS','1')
    env=bench.server_environment(tmp_path/'benchmark.sqlite','f'*32)
    assert 'OIDC_CLIENT_SECRET' not in env and env['DATABASE_URL']!='sqlite:///live.db'
    assert env['REQUEST_LIMITS_ENABLED']=='true' and 'REQUEST_LIMIT_AUTHENTICATED_REQUESTS' not in env
    assert env['DEMO_EXTENDED_DATA']=='false'


class Process:
    def __init__(self,timeout=False):self.calls=[];self.timeout=timeout;self.pid=54321
    def poll(self):return None
    def terminate(self):self.calls.append('terminate')
    def kill(self):self.calls.append('kill')
    def wait(self,timeout):
        self.calls.append(('wait',timeout))
        if self.timeout:self.timeout=False;raise subprocess.TimeoutExpired('owned',timeout)
        return 0


def test_owned_process_is_reaped_even_when_server_scope_fails(tmp_path,monkeypatch):
    process=Process(timeout=True);monkeypatch.setattr(bench.subprocess,'Popen',lambda *a,**kw:process)
    tree_calls=[]
    monkeypatch.setattr(bench.subprocess,'run',lambda command,**kwargs:tree_calls.append(command) or SimpleNamespace(returncode=0))
    with pytest.raises(RuntimeError):
        with bench.owned_server(tmp_path/'benchmark.sqlite','http://127.0.0.1:5555','a'*32):raise RuntimeError('scope failed')
    assert not tree_calls
    assert process.calls==['terminate',('wait',5),'kill',('wait',5)]


def test_already_exited_process_does_not_terminate_another_pid():
    process=Process();process.poll=lambda:0;bench.stop_owned_process(process);assert process.calls==[]


def test_measure_reports_actual_status_and_transport_errors_without_payload():
    class Client:
        def get(self,path,timeout):
            assert path in bench.ROUTES.values() and 0<timeout<=5
            return SimpleNamespace(status_code=429,headers={'X-Benchmark-Run':'run'})
    result=bench.measure(Client(),bench.ROUTES['tasks_page'],3,2,time.monotonic()+5,'run')
    assert result['status_counts']=={'429':3} and result['failed'] and not result['incomplete']
    class BrokenClient:
        def get(self,*args,**kwargs):raise ConnectionError('PRIVATE_COOKIE_VALUE')
    result=bench.measure(BrokenClient(),bench.ROUTES['catalog_page'],2,1,time.monotonic()+5,'run')
    assert result['status_counts']=={'transport_error':2} and 'PRIVATE_COOKIE_VALUE' not in json.dumps(result)


def test_factory_rejects_non_owned_fixture_before_main_lifespan(monkeypatch,tmp_path):
    path=tmp_path/'live.db';path.write_bytes(b'live')
    monkeypatch.setenv('BENCHMARK_RUN_ID','f'*32);monkeypatch.setenv('BENCHMARK_FIXTURE',str(path));monkeypatch.setenv('DATABASE_URL','sqlite:///'+path.as_posix())
    with pytest.raises(RuntimeError):bench.create_benchmark_app()
    assert path.read_bytes()==b'live'


def test_safe_failure_output_does_not_dump_exception_cookie_or_path(monkeypatch,capsys):
    def fail(*args):raise RuntimeError('PRIVATE_SESSION_COOKIE DATABASE_PATH')
    monkeypatch.setattr(bench,'run',fail)
    assert bench.main([])==1
    output=capsys.readouterr().out;result=json.loads(output)
    assert result['status']=='failed' and result['error_type']=='RuntimeError'
    assert 'PRIVATE_SESSION_COOKIE' not in output and 'DATABASE_PATH' not in output


@pytest.mark.parametrize('options',[{'iterations':101},{'concurrency':5},{'warmup':6},{'scale':100000},{'duration_limit':20},{'role':'invalid'}])
def test_workload_bounds_reject_before_server_spawn(options):
    with pytest.raises(ValueError):bench.run(**options)


def test_native_child_command_preserves_owned_venv_dependencies(tmp_path,monkeypatch):
    process=Process();commands=[]
    monkeypatch.setattr(bench.subprocess,'Popen',lambda command,**kwargs:commands.append((command,kwargs)) or process)
    monkeypatch.setattr(bench,'stop_owned_process',lambda owned:None)
    with bench.owned_server(tmp_path/'benchmark.sqlite','http://127.0.0.1:5555','a'*32):pass
    command,kwargs=commands[0]
    assert command[0]==bench.server_python()
    if bench.os.name=='nt':assert command[0]==bench.sys._base_executable
    assert bench.sysconfig.get_path('purelib') in kwargs['env']['PYTHONPATH'].split(bench.os.pathsep)
    assert str(bench.ROOT) in kwargs['env']['PYTHONPATH'].split(bench.os.pathsep)


def test_cleanup_refuses_unowned_directory(tmp_path):
    live=tmp_path/'live';live.mkdir();evidence=live/'evidence';evidence.write_text('retain')
    with pytest.raises(RuntimeError):bench.cleanup_fixture(live)
    assert evidence.read_text()=='retain'


@pytest.mark.skipif(bench.os.name!='nt',reason='Actual Windows interpreter and SQLite handle regression')
def test_real_windows_owned_server_reaped_and_fixture_removed(monkeypatch):
    directories=[];original=bench.cleanup_fixture
    def tracked_cleanup(directory):
        directories.append(Path(directory))
        return original(directory)
    monkeypatch.setattr(bench,'cleanup_fixture',tracked_cleanup)
    result=bench.run(scale=1000,iterations=1,concurrency=1,warmup=0)
    assert result['status']=='complete', {'failure':result['failure'],'cleanup':result['cleanup']}
    assert result['cleanup']=={'status':'complete'}
    assert directories and all(not path.exists() for path in directories)
    assert all(row['status_counts']=={'200':1} for row in result['http_results'].values())


@pytest.mark.skipif(bench.os.name!='nt',reason='Actual Windows ephemeral benchmark reporting regression')
def test_completed_measurements_survive_cleanup_failure_without_secret_details(monkeypatch):
    original=bench.cleanup_fixture
    def cleanup_failure(directory):
        original(directory)
        raise PermissionError('PRIVATE_DATABASE_PATH SESSION_COOKIE')
    monkeypatch.setattr(bench,'cleanup_fixture',cleanup_failure)
    result=bench.run(scale=1000,iterations=1,concurrency=1,warmup=0)
    assert result['status']=='failed' and result['failure'] is None
    assert result['cleanup']['status']=='failed' and result['cleanup']['error_type']=='PermissionError'
    assert len(result['http_results'])==3
    assert all(row['status_counts']=={'200':1} for row in result['http_results'].values())
    assert 'PRIVATE_DATABASE_PATH' not in json.dumps(result) and 'SESSION_COOKIE' not in json.dumps(result)
