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


def service(action, *units):
    subprocess.run(['systemctl', '--user', action, *units], check=True, timeout=60)


def healthy(build):
    for _ in range(15):
        try:
            for address in ['http://10.77.0.11:3001/login', 'https://slimteam.planner-rm.ru/login']:
                with urlopen(address, timeout=5) as response:
                    if response.status != 200 or build not in response.read().decode():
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
    swapped = api_restarted = False
    try:
        service('stop', WEB)
        live.rename(backup)
        try:
            candidate.rename(live)
        except Exception:
            backup.rename(live)
            raise
        swapped = True
        if args.restart_api:
            service('restart', 'slimteam-demo-api.service', 'slimteam-worker.service')
            api_restarted = True
        service('start', WEB)
        if not healthy(build):
            raise RuntimeError('Release failed health checks')
    except Exception:
        if swapped:
            service('stop', WEB)
            live.rename(candidate)
            backup.rename(live)
        service('start', WEB)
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
