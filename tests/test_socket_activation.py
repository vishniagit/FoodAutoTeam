"""Real TCP/HTTP handoff, without a router, request retries, or production units."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from scripts import publish_web as publish

ROOT=Path(__file__).resolve().parents[1]
NODE=ROOT/'.tools/node/bin/node'
PRELOAD=ROOT/'scripts/socket-listener.cjs'
SYSTEMCTL_RUN=subprocess.run
WORKER=r"""
const http=require('node:http'),fs=require('node:fs');
const build=process.env.BUILD||fs.readFileSync('release/apps/web/.next/BUILD_ID','utf8').trim();
const server=http.createServer((req,res)=>{let text='';req.on('data',b=>text+=b);req.on('end',()=>{
 if(req.method==='POST')fs.appendFileSync(process.env.AUDIT_FILE,JSON.stringify({build,text})+'\n');
 res.setHeader('Connection','close');res.end(build+':'+text);
})});
server.on('error',e=>{console.error(e.code);process.exit(1)});
// A different listener must not consume the activation descriptor.
const other=http.createServer();other.listen(0,'127.0.0.1',()=>other.close());
const ready=()=>{
 // A later listener for PORT must bind normally and fail, never claim fd3 again.
 const second=http.createServer();second.on('error',e=>{if(e.code==='EADDRINUSE')console.log('READY');else process.exit(2)});
 second.listen(Number(process.env.PORT),'127.0.0.1');
};
if(process.env.LISTEN_STYLE==='options')server.listen({port:Number(process.env.PORT),host:'127.0.0.1'},ready);
else server.listen(Number(process.env.PORT),'127.0.0.1',ready);
process.on('SIGTERM',()=>server.close(()=>setTimeout(()=>process.exit(0),Number(process.env.DRAIN_MS||0))));
"""
TRAMPOLINE="""
import os,sys
os.dup2(int(sys.argv[1]),3,inheritable=True)
os.set_inheritable(3,True)
os.environ['LISTEN_PID']=str(os.getpid())
os.environ['LISTEN_FDS']=os.environ.get('TEST_LISTEN_FDS','1')
os.execv(sys.argv[2],[sys.argv[2],'--require',sys.argv[3],sys.argv[4]])
"""


@pytest.fixture
def worker(tmp_path):
    if not NODE.is_file(): pytest.skip('Repository Node runtime is unavailable')
    path=tmp_path/'worker.cjs';path.write_text(WORKER)
    return path


def wait_ready(process):
    assert select.select([process.stdout],[],[],8)[0], 'Node did not become ready'
    line=process.stdout.readline()
    assert line.strip()=='READY', (line,process.stderr.read() if process.poll() is not None else '')


def stop_child(process):
    if process.poll() is None:
        process.terminate()
        try: process.wait(timeout=8)
        except subprocess.TimeoutExpired: process.kill();process.wait(timeout=3)


def post_once(port,text,sent):
    connection=http.client.HTTPConnection('127.0.0.1',port,timeout=12)
    try:
        connection.request('POST','/queued',text,{'Connection':'close'})
        sent.set()
        response=connection.getresponse()
        assert response.status==200
        return response.read().decode()
    finally: connection.close()


def test_http_post_waits_before_and_between_two_inherited_listeners(worker,tmp_path):
    audit=tmp_path/'requests.jsonl'
    with socket.socket() as listener,ThreadPoolExecutor(max_workers=1) as executor:
        listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        listener.bind(('127.0.0.1',0));listener.listen(128)
        port=listener.getsockname()[1]
        def child(build):
            process=subprocess.Popen([sys.executable,'-c',TRAMPOLINE,str(listener.fileno()),str(NODE),str(PRELOAD),str(worker)],
                pass_fds=(listener.fileno(),),env={**os.environ,'PORT':str(port),'BUILD':build,'AUDIT_FILE':str(audit),'LISTEN_STYLE':'options' if build=='second' else 'positional'},
                text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            return process
        for build,text in [('first','before child'),('second','between children')]:
            sent=threading.Event();response=executor.submit(post_once,port,text,sent)
            assert sent.wait(3) and not response.done()
            process=child(build)
            try:
                wait_ready(process)
                assert response.result(timeout=8)==build+':'+text
            finally: stop_child(process)
        assert [json.loads(line) for line in audit.read_text().splitlines()]==[
            {'build':'first','text':'before child'},{'build':'second','text':'between children'}]


def test_preload_ignores_another_pid_and_refuses_multiple_descriptors(worker,tmp_path):
    check=subprocess.run([str(NODE),'-e',"const net=require('net'),original=net.Server.prototype.listen;process.env.LISTEN_PID=String(process.pid+1);process.env.LISTEN_FDS='1';require(process.argv[1]);if(original!==net.Server.prototype.listen)process.exit(1)",str(PRELOAD)],capture_output=True,text=True)
    assert check.returncode==0,check.stderr
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen()
        check=subprocess.run([sys.executable,'-c',TRAMPOLINE,str(listener.fileno()),str(NODE),str(PRELOAD),str(worker)],
            pass_fds=(listener.fileno(),),env={**os.environ,'PORT':str(listener.getsockname()[1]),'TEST_LISTEN_FDS':'2'},capture_output=True,text=True,timeout=8)
    assert check.returncode!=0 and 'exactly one descriptor' in check.stderr


def systemctl(*args,check=True):
    return SYSTEMCTL_RUN(['systemctl','--user',*args],check=check,capture_output=True,text=True,timeout=15)


@pytest.fixture
def units(worker,tmp_path):
    """Only unique temporary units in the user's runtime directory, on loopback."""
    if not shutil.which('systemctl'): pytest.skip('systemd user manager is unavailable')
    probe=systemctl('is-system-running',check=False)
    if probe.stdout.strip() not in {'running','degraded','starting'}: pytest.skip('No running systemd user manager')
    runtime=Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))/'systemd/user'
    if not runtime.parent.is_dir(): pytest.skip('No user runtime directory')
    runtime.mkdir(exist_ok=True)
    name='foodautoteam-handoff-test-'+uuid4().hex
    service,activated,sock=name+'.service',name+'-activated.service',name+'.socket'
    base=tmp_path/'public-demo';base.mkdir()
    audit=tmp_path/'requests.jsonl'
    with socket.socket() as free:
        free.bind(('127.0.0.1',0));port=free.getsockname()[1]
    socket_file=runtime/sock;service_file=runtime/service;activated_file=runtime/activated
    socket_file.write_text(f'[Unit]\nStartLimitIntervalSec=0\n[Socket]\nListenStream=127.0.0.1:{port}\nService={activated}\nAccept=no\nBacklog=128\n')
    def install(activated=True):
        def content(active):
            preload=f' --require {PRELOAD}' if active else ''
            requires=f'Requires={sock}\nAfter={sock}\n' if active else ''
            return f'[Unit]\n{requires}[Service]\nWorkingDirectory={base}\nEnvironment=PORT={port} AUDIT_FILE={audit} DRAIN_MS=300\nExecStartPre=/usr/bin/flock --shared {base}/web-handoff.lock /usr/bin/true\nExecStart={NODE}{preload} {worker}\nRestart=no\nTimeoutStartSec=15\nTimeoutStopSec=5\n'
        activated_file.write_text(content(True))
        if not activated:
            service_file.unlink(missing_ok=True);service_file.write_text(content(False))
        elif not service_file.exists(): service_file.symlink_to(activated_file.name)
        systemctl('daemon-reload')
    install()
    try: yield SimpleNamespace(base=base,port=port,web=service,activated=activated,sock=sock,audit=audit,install=install,unit_dir=runtime)
    finally:
        systemctl('stop',sock,service,activated,check=False)
        service_file.unlink(missing_ok=True);socket_file.unlink(missing_ok=True);activated_file.unlink(missing_ok=True)
        systemctl('daemon-reload',check=False)
        systemctl('reset-failed',service,activated,sock,check=False)


def prepare_publication(units,tmp_path,monkeypatch):
    base=units.base
    live,candidate=base/'release',base/'candidate-test'
    for directory,build in [(live,'old'),(candidate,'new')]:
        web=directory/'apps/web';(web/'.next/standalone/apps/web/.next/static').mkdir(parents=True)
        (web/'.next/BUILD_ID').write_text(build)
        bundle=web/'.next/standalone/apps/web';(bundle/'server.js').touch()
        (bundle/'public/vendor/photocraft').mkdir(parents=True);(bundle/'public/vendor/photocraft/index.html').touch()
    (candidate/'release-verification.json').write_text(json.dumps({'build':'new','commit':'test','previous_build':'old','passed':True,'browser_cases':1}))
    journal=tmp_path/'deploy/slimteam-demo/README.md';journal.parent.mkdir(parents=True);journal.write_text('Temporary integration release\n')
    monkeypatch.setattr(publish,'ROOT',tmp_path);monkeypatch.setattr(publish,'BASE',base)
    monkeypatch.setattr(publish,'WEB',units.web);monkeypatch.setattr(publish,'WEB_SOCKET',units.sock)
    monkeypatch.setattr(publish,'WEB_ACTIVATED',units.activated);monkeypatch.setattr(publish,'UNIT_DIRECTORY',units.unit_dir)
    real_run=subprocess.run
    def run(command,*args,**kwargs):
        if command[0]=='git': return subprocess.CompletedProcess(command,0)
        return real_run(command,*args,**kwargs)
    monkeypatch.setattr(publish.subprocess,'run',run)
    def healthy(build):
        connection=http.client.HTTPConnection('127.0.0.1',units.port,timeout=5)
        try:
            connection.request('GET','/health',headers={'Connection':'close'})
            response=connection.getresponse()
            return response.status==200 and response.read().decode()==build+':'
        finally: connection.close()
    monkeypatch.setattr(publish,'healthy',healthy)
    return live,candidate,journal,healthy


@pytest.mark.parametrize('rollback',[False,True])
def test_systemd_publication_queues_post_during_switch_and_rollback(units,tmp_path,monkeypatch,rollback):
    live,candidate,journal,healthy=prepare_publication(units,tmp_path,monkeypatch)
    systemctl('start',units.sock);assert healthy('old')
    real_service=publish.service
    queued=[]
    with ThreadPoolExecutor(max_workers=2) as executor:
        def service(action,*names):
            real_service(action,*names)
            if action=='stop' and names==(units.web,):
                sent=threading.Event();future=executor.submit(post_once,units.port,'switch-'+str(len(queued)+1),sent)
                assert sent.wait(3) and not future.done()
                queued.append(future)
        monkeypatch.setattr(publish,'service',service)
        def verify(build):
            if build=='new':
                assert queued[0].result(timeout=8)=='new:switch-1'
                if rollback: return False
            return healthy(build)
        monkeypatch.setattr(publish,'healthy',verify)
        args=SimpleNamespace(candidate=candidate,restart_api=False,bootstrap_socket=False)
        if rollback:
            with pytest.raises(RuntimeError,match='health checks'):
                with publish.publication_lock(): publish.publish(args)
            assert queued[1].result(timeout=8)=='old:switch-2'
        else:
            with publish.publication_lock(): publish.publish(args)
    assert healthy('old' if rollback else 'new')
    assert len(units.audit.read_text().splitlines())==(2 if rollback else 1)


@pytest.mark.parametrize('rollback',[False,True])
def test_systemd_bootstrap_queues_before_old_exit_and_preserves_the_operational_alias(units,tmp_path,monkeypatch,rollback):
    live,candidate,_,healthy=prepare_publication(units,tmp_path,monkeypatch)
    units.install(activated=False);systemctl('start',units.web)
    for _ in range(100):
        try:
            if healthy('old'): break
        except OSError: pass
        time.sleep(.02)
    else: pytest.fail('Legacy test listener did not start')
    units.install(activated=True)
    # The distinct inactive target lets the socket bind while the legacy process
    # still finishes accepted work; incoming requests wait behind the EX lock.
    run=publish.subprocess.run;states=[]
    def observe_bind(command,*args,**kwargs):
        result=run(command,*args,**kwargs)
        if command==['systemctl','--user','start',units.sock] and result.returncode==0:
            states.append(systemctl('show','--property=SubState','--value',units.web).stdout.strip())
            sent=threading.Event();queued.append(executor.submit(post_once,units.port,'bootstrap',sent))
            assert sent.wait(3) and not queued[0].done()
        return result
    monkeypatch.setattr(publish.subprocess,'run',observe_bind)
    original=publish.bootstrap_socket_stop
    real_service=publish.service
    with ThreadPoolExecutor(max_workers=1) as executor:
        queued=[]
        def bootstrap():
            original()
            assert len(queued)==1 and not queued[0].done()
        monkeypatch.setattr(publish,'bootstrap_socket_stop',bootstrap)
        def service(action,*names):
            real_service(action,*names)
            if action=='stop' and names==(units.activated,):
                sent=threading.Event();queued.append(executor.submit(post_once,units.port,'bootstrap-rollback',sent))
                assert sent.wait(3) and not queued[-1].done()
        monkeypatch.setattr(publish,'service',service)
        def verify(build):
            if build=='new':
                assert queued[0].result(timeout=8)=='new:bootstrap'
                if rollback: return False
            return healthy(build)
        monkeypatch.setattr(publish,'healthy',verify)
        def run_publication():
            with publish.publication_lock():
                publish.publish(SimpleNamespace(candidate=candidate,restart_api=False,bootstrap_socket=True))
        if rollback:
            with pytest.raises(RuntimeError,match='health checks'): run_publication()
            assert queued[1].result(timeout=8)=='old:bootstrap-rollback'
        else: run_publication()
        assert queued[0].result(timeout=8)=='new:bootstrap'
    expected=[{'build':'new','text':'bootstrap'}]
    if rollback: expected.append({'build':'old','text':'bootstrap-rollback'})
    assert [json.loads(line) for line in units.audit.read_text().splitlines()]==expected
    assert healthy('old' if rollback else 'new')
    assert states==['running']
    assert systemctl('show','--property=Id','--value',units.web).stdout.strip()==units.activated
    assert systemctl('is-enabled',units.web).stdout.strip()=='alias'
    assert (units.base/(units.web+'.before-socket')).is_file()
