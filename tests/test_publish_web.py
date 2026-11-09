import json
from io import BytesIO
import pytest
from scripts import publish_web as publish


def test_health_requires_the_deployment_marker_even_when_build_ids_match(tmp_path, monkeypatch):
    live, _, _ = setup_release(tmp_path, monkeypatch)
    (live / 'apps/web/.next/required-server-files.json').write_text(json.dumps({'config': {'deploymentId': 'verified-commit'}}))
    monkeypatch.setattr(publish.time, 'sleep', lambda _: None)

    def response(body):
        stream = BytesIO(body.encode())
        stream.status = 200
        return stream

    monkeypatch.setattr(publish, 'urlopen', lambda *a, **k: response('<html data-dpl-id="previous-commit">new</html>'))
    assert not publish.healthy('new')
    monkeypatch.setattr(publish, 'urlopen', lambda *a, **k: response('<html data-dpl-id="verified-commit">page</html>'))
    assert publish.healthy('new')


def setup_release(tmp_path, monkeypatch):
    base = tmp_path / '.tools/public-demo'
    live, candidate = base / 'release', base / 'candidate-test'
    for directory, build in [(live, 'old'), (candidate, 'new')]:
        web = directory / 'apps/web'
        (web / '.next/standalone/apps/web/.next/static').mkdir(parents=True)
        (web / '.next/BUILD_ID').write_text(build)
    bundle = candidate / 'apps/web/.next/standalone/apps/web'
    (bundle / 'server.js').touch()
    vendor = bundle / 'public/vendor/photocraft'
    vendor.mkdir(parents=True)
    (vendor / 'index.html').touch()
    (candidate / 'release-verification.json').write_text(json.dumps({'build': 'new', 'commit': 'abc', 'previous_build': 'old', 'passed': True, 'browser_cases': 4}))
    journal = tmp_path / 'deploy/slimteam-demo/README.md'
    journal.parent.mkdir(parents=True)
    journal.write_text('Existing release history\n')
    monkeypatch.setattr(publish, 'ROOT', tmp_path)
    monkeypatch.setattr(publish, 'BASE', base)
    def command(command,**kwargs):
        from subprocess import CompletedProcess
        value='inactive' if '--property=ActiveState' in command else publish.WEB_ACTIVATED
        return CompletedProcess(command,0,stdout=value+'\n')
    monkeypatch.setattr(publish.subprocess, 'run', command)
    monkeypatch.setattr(publish, 'service', lambda *a: None)
    monkeypatch.setattr('sys.argv', ['publish_web', str(candidate)])
    return live, candidate, journal


def test_publication_keeps_backup_assets_and_appends_journal(tmp_path, monkeypatch):
    live, candidate, journal = setup_release(tmp_path, monkeypatch)
    (live / 'apps/web/.next/standalone/apps/web/.next/static/old.js').write_text('old asset')
    monkeypatch.setattr(publish, 'healthy', lambda _: True)
    publish.main()
    assert (live / 'apps/web/.next/BUILD_ID').read_text() == 'new'
    assert (live.parent / 'release-before-test/apps/web/.next/BUILD_ID').read_text() == 'old'
    assert (live / 'apps/web/.next/standalone/apps/web/.next/static/old.js').is_file()
    assert '| `new` | `abc` | `release-before-test` |' in journal.read_text()
    assert journal.read_text().startswith('Existing release history')


def test_failed_health_restores_previous_web_and_records_rollback(tmp_path, monkeypatch):
    live, candidate, journal = setup_release(tmp_path, monkeypatch)
    monkeypatch.setattr(publish, 'healthy', lambda build: build == 'old')
    with pytest.raises(RuntimeError, match='health checks'):
        publish.main()
    assert (live / 'apps/web/.next/BUILD_ID').read_text() == 'old'
    assert (candidate / 'apps/web/.next/BUILD_ID').read_text() == 'new'
    assert 'прежний web восстановлен' in journal.read_text()


def test_activation_lock_covers_both_switches_but_not_start_or_health(tmp_path,monkeypatch):
    import fcntl
    live,candidate,_=setup_release(tmp_path,monkeypatch)
    calls=[]
    def locked():
        with (live.parent/'web-handoff.lock').open('a') as reader:
            try: fcntl.flock(reader,fcntl.LOCK_SH|fcntl.LOCK_NB)
            except BlockingIOError: return True
            return False
    def service(action,*units):
        calls.append((action,units,locked(),(live/'apps/web/.next/BUILD_ID').read_text()))
    def healthy(build):
        assert not locked()
        return build=='old'
    monkeypatch.setattr(publish,'service',service)
    monkeypatch.setattr(publish,'healthy',healthy)
    with pytest.raises(RuntimeError,match='health checks'): publish.main()
    assert calls==[
        ('stop',(publish.WEB,),True,'old'),
        ('start',(publish.WEB,),False,'new'),
        ('stop',(publish.WEB,),True,'new'),
        ('start',(publish.WEB,),False,'old'),
    ]


def test_inactive_socket_aborts_without_service_actions_or_directory_changes(tmp_path,monkeypatch):
    import subprocess
    live,candidate,journal=setup_release(tmp_path,monkeypatch)
    calls=[]
    monkeypatch.setattr(publish,'service',lambda *args:calls.append(args))
    def run(command,**kwargs):
        if 'is-active' in command: raise subprocess.CalledProcessError(3,command)
    monkeypatch.setattr(publish.subprocess,'run',run)
    with pytest.raises(RuntimeError,match='--bootstrap-socket'): publish.main()
    assert not calls
    assert (live/'apps/web/.next/BUILD_ID').read_text()=='old'
    assert candidate.is_dir() and journal.read_text()=='Existing release history\n'


def test_bootstrap_alias_failure_recovers_old_bundle_with_activated_target(tmp_path,monkeypatch):
    live,candidate,journal=setup_release(tmp_path,monkeypatch)
    unit_dir=tmp_path/'units';unit_dir.mkdir();(unit_dir/publish.WEB_ACTIVATED).touch();(unit_dir/publish.WEB).write_text('original unit')
    monkeypatch.setattr(publish,'UNIT_DIRECTORY',unit_dir)
    monkeypatch.setattr(publish,'bootstrap_socket_stop',lambda:None)
    def alias_failure(): raise RuntimeError('Synthetic alias installation failure')
    monkeypatch.setattr(publish,'activated_alias',alias_failure)
    calls=[];monkeypatch.setattr(publish,'service',lambda *args:calls.append(args))
    monkeypatch.setattr(publish,'healthy',lambda build:build=='old')
    monkeypatch.setattr('sys.argv',['publish_web',str(candidate),'--bootstrap-socket'])
    with pytest.raises(RuntimeError,match='alias installation'): publish.main()
    assert calls==[('stop',publish.WEB_ACTIVATED),('start',publish.WEB_ACTIVATED)]
    assert (live/'apps/web/.next/BUILD_ID').read_text()=='old'
    assert (candidate/'apps/web/.next/BUILD_ID').read_text()=='new'
    assert 'прежний web восстановлен' in journal.read_text()
