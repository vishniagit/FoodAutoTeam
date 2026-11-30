"""Run the nightly suite with an isolated worktree and local PostgreSQL."""
from collections import Counter, deque
from contextlib import ExitStack, contextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from urllib.parse import quote

from scripts.platform_operations import OperationsError, git, lock, run, utc

HELP_COVERAGE = ('pnpm', '--dir', 'apps/platform', '-s', 'help:coverage', '--strict')
PYTEST_TIMEOUT = 4 * 60 * 60
STAMP = '%Y%m%dT%H%M%S.%fZ'
PYTEST_LOG = re.compile(r'\d{8}T\d{6}\.\d{6}Z-pytest\.log')


def latest_report(directory):
    try:
        data = json.loads((directory / 'latest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_report(directory, report):
    directory.mkdir(parents=True, exist_ok=True)
    latest = directory / 'latest.json'
    previous = latest_report(directory)
    if 'pytest_file_seconds' not in report and 'pytest_file_seconds' in previous:
        report['pytest_file_seconds'] = previous['pytest_file_seconds']
    if report['status'] == 'skipped':
        report['last_run'] = previous.get('last_run')
    else:
        report['last_run'] = {key: report[key] for key in ('at', 'status', 'sha')}
    payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    name = utc().strftime(STAMP) + '.json'
    (directory / name).write_text(payload, encoding='utf-8')
    temporary = directory / f'.latest-{os.getpid()}.json'
    temporary.write_text(payload, encoding='utf-8')
    temporary.replace(latest)
    cutoff = (utc() - timedelta(days=30)).strftime(STAMP)
    for path in directory.glob('20*.json'):
        if (re.fullmatch(r'\d{8}T\d{6}\.\d{6}Z\.json', path.name)
                and path.name.removesuffix('.json') < cutoff):
            path.unlink()
    cutoff = (utc() - timedelta(days=14)).strftime(STAMP)
    for path in directory.glob('*-pytest.log'):
        if PYTEST_LOG.fullmatch(path.name) and path.name.removesuffix('-pytest.log') < cutoff:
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
def postgres(layout, tmp, env, *, for_migrations=False):
    runtime = layout.dev / '.tools/postgresql/runtime/usr/lib'
    binary = runtime / 'postgresql/18/bin'
    pg_env = dict(env, LD_LIBRARY_PATH=str(runtime / 'x86_64-linux-gnu'))
    data = tmp / 'pgdata'
    sock = tmp / 'sock'
    tmp.mkdir(mode=0o700, exist_ok=True)
    sock.mkdir(mode=0o700)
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
        if for_migrations:
            run([binary/'createdb', '-h', sock, '-p', '5491', '-U', 'nightly', 'nightly_alembic'],
                env=pg_env, timeout=30, capture=True)
        yield 'postgresql+psycopg://nightly@/postgres?port=5491&host=' + quote(socket, safe='/')
    finally:
        if (data / 'postmaster.pid').exists():
            run([binary/'pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop'],
                env=pg_env, timeout=90, capture=True)


def redact(line):
    line = re.sub(r'[a-zA-Z][\w+.-]*://[^\s\'"]+', '[URL]', line)
    return re.sub(r'(?i)(\b[\w-]*(?:password|secret|token|api_key|authorization)[\w-]*\s*[:=]).*',
                  r'\1 [скрыто]', line)


def error_lines(path):
    preferred, first = [], []
    with path.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            line = redact(line)
            if len(first) < 8:
                first.append(line[:320])
            if len(preferred) < 8 and re.search(r'\berror\b|\bfailed\b|^E\s|Traceback|ошибк',
                                                line, re.I):
                preferred.append(line[:320])
    return preferred or first


def split_test_files(files, previous_seconds):
    files = sorted(files)
    selected = set(files)
    times = {path: seconds for path, seconds in previous_seconds.items()
             if path in selected and type(seconds) in (int, float) and 0 <= seconds <= PYTEST_TIMEOUT}
    if not times:
        return files[::2], files[1::2]
    unknown = max(0.01, sum(times.values()) / len(times))
    shards = [[], []]
    totals = [0.0, 0.0]
    for path in sorted(files, key=lambda path: -times.get(path, unknown)):
        index = min(range(2), key=lambda i: (totals[i], len(shards[i])))
        shards[index].append(path)
        totals[index] += max(0.01, times.get(path, unknown))
    return tuple(sorted(shard) for shard in shards)


@contextmanager
def pytest_process(tree, command, env, output):
    with output.open('w', encoding='utf-8') as stream:
        proc = subprocess.Popen(['nice', '-n', '10', *map(str, command)], cwd=tree, env=env,
                                stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()


def pytest_shards(tree, python, tmp, directory, envs, report):
    """Collect once, then run at most two whole-file shards on separate clusters."""
    started = time.monotonic()
    deadline = started + PYTEST_TIMEOUT
    previous = latest_report(directory).get('pytest_file_seconds', {})
    logs = []
    results = []
    errors = []
    statuses = {}
    processes = {}

    def launch(stack, key, env, args):
        output = tmp / f'{key}.log'
        result = tmp / f'{key}.jsonl'
        logs.append((key, output))
        results.append(result)
        command = (python, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--color=no', '--ignore=artifacts',
                   '--basetemp', tmp / f'{key}-basetemp', '--nightly-result', result, *args)
        proc = stack.enter_context(pytest_process(tree, command, env, output))
        processes[key] = proc
        return proc

    try:
        with ExitStack() as stack:
            collect = launch(stack, 'collect', envs[0], ('--collect-only',))
            statuses['collect'] = collect.wait(timeout=max(0, deadline-time.monotonic()))
        if statuses['collect'] == 0:
            collected = next((entry['files'] for entry in pytest_results(results[0]) if 'files' in entry), [])
            if not collected:
                errors.append('Pytest не передал список файлов.')
            shards = split_test_files(collected, previous if isinstance(previous, dict) else {})
            with ExitStack() as stack:
                workers = []
                for i, (env, shard) in enumerate(zip(envs, shards, strict=True), 1):
                    if shard:
                        workers.append(launch(stack, f'pytest-{i}', env, shard))
                for proc in workers:
                    proc.wait(timeout=max(0, deadline-time.monotonic()))
    except subprocess.TimeoutExpired:
        errors.append('Превышен общий лимит pytest в 4 часа.')
    except KeyboardInterrupt:
        errors.append('Прогон pytest прерван.')
    except OSError as error:
        errors.append(f'Не удалось запустить pytest ({type(error).__name__}).')
    finally:
        log_name = utc().strftime(STAMP) + '-pytest.log'
        log_path = directory / log_name
        with open(log_path, 'xb', opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            for key, path in logs:
                stream.write(f'\n===== {key} =====\n'.encode())
                if path.is_file():
                    with path.open('rb') as source:
                        shutil.copyfileobj(source, stream)

        with log_path.open(encoding='utf-8', errors='replace') as stream:
            tail = [redact(line.rstrip()) for line in deque(stream, maxlen=40)]

        failures = {}
        file_seconds = {}
        outcomes = Counter()
        for result in results:
            for entry in pytest_results(result):
                if 'failure' in entry:
                    failure = entry['failure']
                    failure['error'] = redact(failure['error'])[:2000]
                    failures.setdefault(failure['id'], failure)
                file_seconds.update(entry.get('file_seconds', {}))
                outcomes.update(entry.get('outcomes', {}))
        if file_seconds:
            report['pytest_file_seconds'] = {**(previous if isinstance(previous, dict) else {}),
                                             **{path: round(seconds, 3) for path, seconds in file_seconds.items()}}
        statuses.update({key: proc.returncode for key, proc in processes.items()})
        for key, code in statuses.items():
            if code:
                errors.append(f'{key}: код выхода {code}.')
        status = 'failed' if errors or failures else 'ok'
        report['steps']['pytest'] = {
            'status': status, 'duration_seconds': round(time.monotonic()-started, 2),
            'errors': errors, 'failures': list(failures.values()), 'tail': tail, 'log': log_name,
            'outcomes': dict(outcomes), 'exit_codes': statuses,
        }
        print('pytest: ' + status, flush=True)


def pytest_results(path):
    if not path.is_file():
        return
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            try:
                yield json.loads(line)
            except ValueError:
                # A process killed mid-write may leave a partial last record.
                continue


@contextmanager
def pytest_databases(layout, tmp, env):
    with ExitStack() as stack:
        envs = []
        for i in (1, 2):
            cluster = (tmp / f'pg{i}').resolve()
            url = stack.enter_context(postgres(layout, cluster, env, for_migrations=i == 1))
            envs.append(dict(env, TEST_DATABASE_URL=url, NIGHTLY_TEST_CLUSTER_DIR=str(cluster),
                             TMPDIR=str(cluster)))
        yield envs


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
            with pytest_databases(layout, tmp, env) as envs:
                for test_env in envs:
                    test_env['PYTHONPATH'] = str(layout.nightly / 'marketplace-sales/src')
                pytest_shards(layout.nightly, python, tmp, layout.nightlies, envs, report)
                check_database(envs[0]['TEST_DATABASE_URL'].replace('/postgres?', '/nightly_alembic?', 1))
        except (OperationsError, OSError) as error:
            report['steps']['postgres'] = {'status': 'failed', 'duration_seconds': 0, 'errors': [str(error)]}

        step('dependencies', ('pnpm', '--filter', 'platform...', 'install', '--offline',
                              '--frozen-lockfile', '--ignore-scripts'), 900)
        for key, command in (('vitest', ('test', '--maxWorkers=2')), ('typecheck', ('typecheck',)), ('lint', ('lint',))):
            step(key, ('pnpm', '--dir', 'apps/platform', '-s', *command), 1800)
        step('help_coverage', HELP_COVERAGE, 600)
        step('smoke', (layout.nightly / 'scripts/smoke.sh', '--read-only'), 240,
             dict(env, SLIMTEAM_DEV_DIR=str(layout.dev)))
    report['status'] = 'ok' if all(entry['status'] == 'ok' for entry in report['steps'].values()) else 'failed'
