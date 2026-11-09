"""Publish a verified commit snapshot and record every switch in the release journal."""
import argparse
from contextlib import contextmanager
import fcntl
import os
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.tools/public-demo'
WEB = 'slimteam-demo-web.service'
WEB_ACTIVATED = 'slimteam-demo-web-activated.service'
WEB_SOCKET = 'slimteam-demo-web.socket'
UNIT_DIRECTORY = Path(os.environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config')))/'systemd/user'


@contextmanager
def publication_lock(directory=None):
    """One switch at a time, including validation of the predecessor build."""
    path=(directory or BASE)/'publication.lock'
    descriptor=os.open(path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        try: fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError('Другая публикация уже выполняется; дождитесь её завершения.') from None
        try: yield
        finally: fcntl.flock(descriptor,fcntl.LOCK_UN)
    finally: os.close(descriptor)


@contextmanager
def handoff_lock(directory=None):
    """Keep socket activation behind the directory switch, separately from publication."""
    path=(directory or BASE)/'web-handoff.lock'
    descriptor=os.open(path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        fcntl.flock(descriptor,fcntl.LOCK_EX)
        try: yield
        finally: fcntl.flock(descriptor,fcntl.LOCK_UN)
    finally: os.close(descriptor)


def service(action, *units):
    subprocess.run(['systemctl', '--user', action, *units], check=True, timeout=60)


def require_socket_active():
    # Read-only preflight: starting an unbootstrapped dependency could affect the
    # legacy service. Its first transition must use the explicit bootstrap path.
    try:
        subprocess.run(['systemctl','--user','is-active','--quiet',WEB_SOCKET],check=True,capture_output=True,timeout=5)
    except subprocess.CalledProcessError:
        raise RuntimeError('Web socket is not active; install the units and use --bootstrap-socket once') from None
    if unit_value(WEB,'Id')!=WEB_ACTIVATED:
        raise RuntimeError('Web service alias is not activated; complete the unit migration before publication')


def unit_value(unit,property):
    result=subprocess.run(['systemctl','--user','show','--property='+property,'--value',unit],check=True,capture_output=True,text=True,timeout=5)
    return result.stdout.strip()


def bootstrap_socket_stop():
    """Keep accepted work alive while a different, inactive target takes PORT."""
    def main_pid():
        return int(unit_value(WEB,'MainPID') or '0')
    previous_pid=main_pid()
    if previous_pid:
        subprocess.run(['systemctl','--user','kill','--signal=SIGTERM','--kill-whom=main',WEB],check=True,timeout=5)
    deadline=time.monotonic()+60
    while True:
        attempt=subprocess.run(['systemctl','--user','start',WEB_SOCKET],capture_output=True,text=True,timeout=5)
        if attempt.returncode==0: break
        if time.monotonic()>=deadline:
            raise RuntimeError('Socket bootstrap could not bind PORT: '+attempt.stderr.strip())
        time.sleep(.1)
    while previous_pid and main_pid()==previous_pid:
        if time.monotonic()>=deadline: raise RuntimeError('Legacy web did not finish its graceful shutdown')
        time.sleep(.05)


def activated_alias():
    """Preserve the former operational name and its existing enablement links."""
    old,target=UNIT_DIRECTORY/WEB,UNIT_DIRECTORY/WEB_ACTIVATED
    if old.is_symlink() and old.resolve()==target.resolve(): return
    backup=BASE/(WEB+'.before-socket')
    contents=old.read_bytes()
    if not backup.exists():
        with backup.open('xb') as output: output.write(contents)
        backup.chmod(0o600)
    elif backup.read_bytes()!=contents:
        raise RuntimeError('The original unit backup already exists with different contents')
    temporary=UNIT_DIRECTORY/('.'+WEB+'.handoff-'+str(os.getpid()))
    try:
        temporary.symlink_to(WEB_ACTIVATED)
        os.replace(temporary,old)
    finally: temporary.unlink(missing_ok=True)
    service('daemon-reload')


def healthy(build):
    for _ in range(15):
        try:
            metadata = BASE / 'release/apps/web/.next/required-server-files.json'
            deployment = json.loads(metadata.read_text())['config'].get('deploymentId') if metadata.is_file() else None
            for address in ['http://10.77.0.11:3001/login', 'https://slimteam.planner-rm.ru/login']:
                with urlopen(address, timeout=5) as response:
                    body = response.read().decode()
                    marker = f'data-dpl-id="{deployment}"' if deployment else build
                    if response.status != 200 or marker not in body:
                        raise RuntimeError('Unexpected web build')
            with urlopen('http://127.0.0.1:8766/health', timeout=5) as response:
                if response.status != 200:
                    raise RuntimeError('API health check failed')
            return True
        except Exception:
            time.sleep(1)
    return False


def journal(path, build, commit, backup, api_restarted, result):
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    body = path.read_text()
    heading = '## Журнал публикаций\n'
    if heading not in body:
        body += '\n' + heading + '\n| Время | BUILD_ID | Коммит | Резерв | API / worker | Результат |\n| --- | --- | --- | --- | --- | --- |\n'
    body += f'| {stamp} | `{build}` | `{commit}` | `{backup}` | {"перезапущены" if api_restarted else "без перезапуска"} | {result} |\n'
    path.write_text(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--restart-api', action='store_true')
    parser.add_argument('--bootstrap-socket', action='store_true',help='One-time transition after installing the socket-activation units')
    args = parser.parse_args()
    with publication_lock():
        publish(args)


def publish(args):
    candidate = args.candidate.resolve()
    if candidate.parent != BASE.resolve() or not candidate.name.startswith('candidate-'):
        raise ValueError('Candidate must be a dedicated directory inside .tools/public-demo')
    manifest = json.loads((candidate / 'release-verification.json').read_text())
    build, commit = manifest['build'], manifest['commit']
    if not manifest['passed'] or manifest.get('browser_cases', 0) < 1:
        raise ValueError('Successful preview checks are required')
    subprocess.run(['git', 'diff', '--exit-code', commit, '--', 'apps/api', 'apps/worker'], cwd=ROOT, check=True)
    live = BASE / 'release'
    old_build = (live / 'apps/web/.next/BUILD_ID').read_text().strip()
    assert old_build == manifest['previous_build'], 'Public release changed since verification'
    assert (candidate / 'apps/web/.next/BUILD_ID').read_text().strip() == build
    bundle = candidate / 'apps/web/.next/standalone/apps/web'
    assert (bundle / 'server.js').is_file() and (bundle / 'public/vendor/photocraft/index.html').is_file()
    backup = BASE / candidate.name.replace('candidate-', 'release-before-', 1)
    if backup.exists():
        raise ValueError('Rollback directory already exists')
    for source in (live / 'apps/web/.next/standalone/apps/web/.next/static').rglob('*'):
        if source.is_file():
            relative = source.relative_to(live / 'apps/web/.next/standalone/apps/web/.next/static')
            target = bundle / '.next/static' / relative
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    # Source files may have changed while old static assets were copied.
    subprocess.run(['git','diff','--exit-code',commit,'--','apps/api','apps/worker'],cwd=ROOT,check=True)
    assert (live/'apps/web/.next/BUILD_ID').read_text().strip()==old_build, 'Public release changed before switch'
    # Normal publication never stops the systemd-owned listener. On an old install,
    # this fails before touching the running service; use the explicit bootstrap.
    bootstrap=getattr(args,'bootstrap_socket',False)
    if bootstrap:
        if not (UNIT_DIRECTORY/WEB_ACTIVATED).is_file() or not (UNIT_DIRECTORY/WEB).is_file():
            raise RuntimeError('Install the activated service and preserve the original unit before --bootstrap-socket')
        if unit_value(WEB_ACTIVATED,'ActiveState') not in {'inactive','failed'}:
            raise RuntimeError('The first bootstrap requires an inactive activated target; check the unit migration')
    else: require_socket_active()
    start_unit=WEB_ACTIVATED if bootstrap else WEB
    swapped = api_restarted = False
    try:
        with handoff_lock():
            if bootstrap: bootstrap_socket_stop()
            else: service('stop', WEB)
            live.rename(backup)
            try:
                candidate.rename(live)
            except Exception:
                backup.rename(live)
                raise
            swapped = True
            if bootstrap: activated_alias()
            if args.restart_api:
                service('restart', 'slimteam-demo-api.service', 'slimteam-worker.service')
                api_restarted = True
        service('start', start_unit)
        if not healthy(build):
            raise RuntimeError('Release failed health checks')
    except Exception:
        with handoff_lock():
            if swapped:
                service('stop', start_unit)
                live.rename(candidate)
                backup.rename(live)
        service('start', start_unit)
        restored = healthy(old_build)
        if swapped:
            journal(ROOT / 'deploy/slimteam-demo/README.md', build, commit, backup.name, api_restarted,
                    'откат; прежний web восстановлен' if restored else 'откат; требуется проверка служб')
        raise
    journal(ROOT / 'deploy/slimteam-demo/README.md', build, commit, backup.name, api_restarted, 'опубликован')
    report = {'published_at': datetime.now(timezone.utc).isoformat(), 'build': build, 'previous_build': old_build,
              'commit': commit, 'backup': str(backup), 'api_restarted': api_restarted, 'health_checks': True}
    (BASE / ('publication-' + build + '.json')).write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == '__main__':
    main()
