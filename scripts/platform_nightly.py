"""Run the nightly suite with an isolated worktree and local PostgreSQL."""
from contextlib import contextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time
from urllib.parse import quote

from scripts.platform_operations import OperationsError, git, lock, run, utc

HELP_COVERAGE = ('pnpm', '--dir', 'apps/platform', '-s', 'help:coverage', '--strict')


def save_report(directory, report):
    directory.mkdir(parents=True, exist_ok=True)
    latest = directory / 'latest.json'
    try:
        previous = json.loads(latest.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        previous = {}
    if report['status'] == 'skipped':
        report['last_run'] = previous.get('last_run') if isinstance(previous, dict) else None
    else:
        report['last_run'] = {key: report[key] for key in ('at', 'status', 'sha')}
    payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    name = utc().strftime('%Y%m%dT%H%M%S.%fZ.json')
    (directory / name).write_text(payload, encoding='utf-8')
    temporary = directory / f'.latest-{os.getpid()}.json'
    temporary.write_text(payload, encoding='utf-8')
    temporary.replace(latest)
    cutoff = utc() - timedelta(days=30)
    for path in directory.glob('20*.json'):
        if (re.fullmatch(r'\d{8}T\d{6}\.\d{6}Z\.json', path.name)
                and path.name < cutoff.strftime('%Y%m%dT%H%M%S.%fZ.json')):
            path.unlink()


def prepare(layout, sha):
    if layout.nightly.exists():
        if not (layout.nightly / '.git').is_file() or git(layout.nightly, 'rev-parse', '--show-toplevel') != str(layout.nightly):
            raise OperationsError('Каталог NIGHTLY уже существует и не является отдельным worktree.')
        if git(layout.nightly, 'status', '--porcelain', '--untracked-files=no'):
            raise OperationsError('В NIGHTLY есть рабочие изменения.')
        git(layout.nightly, 'checkout', '--detach', sha)
    else:
        git(layout.dev, 'worktree', 'add', '--detach', str(layout.nightly), sha)
    (layout.nightly / '.tools').mkdir(exist_ok=True)
    venv = layout.nightly / '.venv'
    if not venv.exists():
        venv.symlink_to(layout.dev / '.venv', target_is_directory=True)
    if not (venv / 'bin/python').is_file():
        raise OperationsError('В NIGHTLY недоступен интерпретатор Python проекта.')


@contextmanager
def postgres(layout, tmp, env):
    runtime = layout.dev / '.tools/postgresql/runtime/usr/lib'
    binary = runtime / 'postgresql/18/bin'
    pg_env = dict(env, LD_LIBRARY_PATH=str(runtime / 'x86_64-linux-gnu'))
    data = tmp / 'pgdata'
    sock = tmp / 'sock'
    sock.mkdir()
    socket = str(sock)
    if len(socket) > 90:
        raise OperationsError('Путь к сокету временной базы слишком длинный.')
    run([binary/'initdb', '-D', data, '--auth=trust', '--no-locale', '--encoding=UTF8',
         '--username=nightly'], env=pg_env, timeout=90, capture=True)
    # Socket directory belongs to this run. No TCP listener or inherited PG credentials.
    options = f"-h '' -k {shlex.quote(socket)} -p 5491 -c fsync=off -c jit=off -c max_locks_per_transaction=1024"
    try:
        run([binary/'pg_ctl', '-D', data, '-l', tmp/'postgres.log', '-o', options, '-w', 'start'],
            env=pg_env, timeout=90, capture=True)
        run([binary/'createdb', '-h', sock, '-p', '5491', '-U', 'nightly', 'nightly_alembic'],
            env=pg_env, timeout=30, capture=True)
        yield 'postgresql+psycopg://nightly@/postgres?port=5491&host=' + quote(socket, safe='/')
    finally:
        if (data / 'postmaster.pid').exists():
            run([binary/'pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop'],
                env=pg_env, timeout=90, capture=True)


def error_lines(path):
    preferred, first = [], []
    with path.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            line = re.sub(r'[a-zA-Z][\w+.-]*://[^\s\'"]+', '[URL]', line)
            line = re.sub(r'(?i)(\b[\w-]*(?:password|secret|token|api_key|authorization)[\w-]*\s*[:=]).*',
                          r'\1 [скрыто]', line)
            if len(first) < 8:
                first.append(line[:320])
            if len(preferred) < 8 and re.search(r'\berror\b|\bfailed\b|^E\s|Traceback|ошибк',
                                                line, re.I):
                preferred.append(line[:320])
    return preferred or first


def nightly(layout):
    report = {'at': utc().isoformat(), 'sha': None, 'status': 'failed', 'steps': {}}
    layout.nightlies.mkdir(parents=True, exist_ok=True)
    try:
        with lock(layout.nightlies):
            try:
                with lock(layout.dev, shared=True):
                    do_checks(layout, report)
            except (OperationsError, OSError) as error:
                if str(error).startswith('Занят lock операций'):
                    report.update(status='skipped', reason='Выпуск, откат или обновление стенда удерживает lock.')
                else:
                    report['steps']['runner'] = {'status': 'failed', 'duration_seconds': 0, 'errors': [str(error)]}
            save_report(layout.nightlies, report)
    except OperationsError:
        print('Ночная проверка уже выполняется.')
        return 0
    print('Ночная проверка: ' + report['status'])
    return int(report['status'] == 'failed')


def do_checks(layout, report):
    report['sha'] = git(layout.dev, 'rev-parse', 'HEAD')
    started = time.monotonic()
    prepare(layout, report['sha'])
    report['steps']['worktree'] = {'status': 'ok', 'duration_seconds': round(time.monotonic()-started, 2), 'errors': []}
    work = layout.nightly / 'artifacts/nightly-work'
    work.mkdir(parents=True, exist_ok=True)
    # Only these environment variables pass through; market credentials, AI
    # providers and any existing database URLs are never inherited.
    env = {k: v for k, v in layout.env.items() if k in ('HOME', 'PATH', 'LANG', 'LC_ALL', 'USER', 'XDG_RUNTIME_DIR')}
    env.update(PYTHONDONTWRITEBYTECODE='1', CI='true', UV_THREADPOOL_SIZE='2', DATABASE_URL='sqlite://')
    python = layout.nightly / '.venv/bin/python'
    with tempfile.TemporaryDirectory(prefix='run-', dir=work) as name:
        tmp = Path(name)
        # Keep the Unix socket path below the platform limit.
        env.update(TMPDIR=str(tmp), P4_CACHE_DIR=str(tmp / 'vite'))

        def step(key, command, timeout, step_env=env):
            started = time.monotonic()
            output = tmp / (key + '.log')
            errors = []
            try:
                with output.open('w', encoding='utf-8') as stream:
                    proc = subprocess.Popen(['nice', '-n', '10', *map(str, command)], cwd=layout.nightly,
                                            env=step_env, stdout=stream, stderr=subprocess.STDOUT,
                                            start_new_session=True)
                    try:
                        status = proc.wait(timeout=timeout)
                    except (subprocess.TimeoutExpired, KeyboardInterrupt):
                        import signal
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
                        status = 1
                        errors.append('Проверка остановлена до завершения.')
            except OSError as error:
                status = 1
                errors.append(type(error).__name__)
            if status and output.is_file():
                errors.extend(error_lines(output))
            report['steps'][key] = {'status': 'ok' if status == 0 else 'failed',
                'duration_seconds': round(time.monotonic()-started, 2), 'errors': errors[:8]}
            print(key + ': ' + report['steps'][key]['status'], flush=True)

        def check_database(url):
            step('alembic_upgrade', (python, '-m', 'apps.api.migrate'), 900, dict(env, DATABASE_URL=url))
            step('alembic_check', (python, '-m', 'alembic', 'check'), 900, dict(env, DATABASE_URL=url))

        try:
            with postgres(layout, tmp, env) as url:
                step('pytest', (python, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                                '--basetemp', tmp/'pytest'), 10800, dict(env, TEST_DATABASE_URL=url))
                check_database(url.replace('/postgres?', '/nightly_alembic?', 1))
        except (OperationsError, OSError) as error:
            report['steps']['postgres'] = {'status': 'failed', 'duration_seconds': 0, 'errors': [str(error)]}
            if 'pytest' not in report['steps']:
                step('pytest', (python, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--basetemp', tmp/'pytest'), 10800)

        step('dependencies', ('pnpm', '--filter', 'platform...', 'install', '--offline',
                              '--frozen-lockfile', '--ignore-scripts'), 900)
        for key, command in (('vitest', ('test', '--maxWorkers=2')), ('typecheck', ('typecheck',)), ('lint', ('lint',))):
            step(key, ('pnpm', '--dir', 'apps/platform', '-s', *command), 1800)
        step('help_coverage', HELP_COVERAGE, 600)
        step('smoke', (layout.nightly / 'scripts/smoke.sh', '--read-only'), 240,
             dict(env, SLIMTEAM_DEV_DIR=str(layout.dev)))
    report['status'] = 'ok' if all(entry['status'] == 'ok' for entry in report['steps'].values()) else 'failed'
