"""Run the nightly suite with an isolated worktree and local PostgreSQL."""
import argparse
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
DOC_PROFILES = ('docs', 'shop')
DOC_WORK_PREFIX = 'codex-NIGHT1-browser'
DOC_WALK_TIMEOUT = 55 * 60  # Port and memory waits, stand startup and the Playwright timeout.
PYTEST_TIMEOUT = 4 * 60 * 60
PYTEST_BATCH_FILES = 32
PYTEST_BATCH_SECONDS = 15 * 60
STAMP = '%Y%m%dT%H%M%S.%fZ'
PYTEST_LOG = re.compile(r'\d{8}T\d{6}\.\d{6}Z-pytest\.log')
ANSI_COLOR = re.compile(r'\x1b\[[\d;]*m')


class NightlyInterrupted(Exception):
    pass


@contextmanager
def stop_on_signal():
    received = None

    def request_stop(signum, _frame):
        nonlocal received
        if received is None:
            received = signal.Signals(signum).name

    def check_stop():
        if received:
            raise NightlyInterrupted(f'Ночная проверка прервана сигналом {received}.')

    handlers = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    try:
        yield check_stop
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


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
    line = ANSI_COLOR.sub('', line)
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


def valid_file_times(files, previous_seconds):
    selected = set(files)
    return {path: seconds for path, seconds in previous_seconds.items()
            if path in selected and type(seconds) in (int, float) and 0 <= seconds <= PYTEST_TIMEOUT}


def split_test_files(files, previous_seconds):
    files = sorted(files)
    times = valid_file_times(files, previous_seconds)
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


def pytest_batches(files, previous_seconds):
    times = valid_file_times(files, previous_seconds)
    unknown = sum(times.values()) / len(times) if times else 0
    batch = []
    duration = 0
    for path in files:
        seconds = times.get(path, unknown)
        if batch and (len(batch) >= PYTEST_BATCH_FILES or duration + seconds > PYTEST_BATCH_SECONDS):
            yield batch
            batch, duration = [], 0
        batch.append(path)
        duration += seconds
    if batch:
        yield batch


@contextmanager
def logged_process(tree, command, env, output, *, stop_grace=0):
    with output.open('w', encoding='utf-8') as stream:
        proc = subprocess.Popen(['nice', '-n', '10', *map(str, command)], cwd=tree, env=env,
                                stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            yield proc
        finally:
            if stop_grace and proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=stop_grace)
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    pass
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()


def wait_for_process(proc, deadline, check_stop):
    while True:
        check_stop()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(proc.args, 0)
        try:
            return proc.wait(timeout=min(0.25, remaining))
        except subprocess.TimeoutExpired:
            pass


def pytest_shards(tree, python, tmp, directory, envs, report, *, check_stop):
    """Collect once, then run one batch at a time on each shard's cluster."""
    started = time.monotonic()
    deadline = started + PYTEST_TIMEOUT
    previous = latest_report(directory).get('pytest_file_seconds', {})
    if not isinstance(previous, dict):
        previous = {}
    logs = []
    results = []
    errors = []
    statuses = {}
    processes = {}
    collected_tests = 0

    def launch(stack, key, env, args):
        check_stop()
        scratch = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=f'{key}-', dir=tmp)))
        output = tmp / f'{key}.log'
        result = tmp / f'{key}.jsonl'
        logs.append((key, output))
        results.append(result)
        command = (python, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--color=no', '--ignore=artifacts',
                   '--basetemp', scratch / 'basetemp', '--nightly-result', result, *args)
        proc = stack.enter_context(logged_process(tree, command, dict(env, TMPDIR=str(scratch)), output))
        processes[key] = proc
        return proc

    try:
        with ExitStack() as stack:
            collect = launch(stack, 'collect', envs[0], ('--collect-only',))
            statuses['collect'] = wait_for_process(collect, deadline, check_stop)
        if statuses['collect'] == 0:
            collection = next((entry for entry in json_lines(results[0]) if 'files' in entry), {})
            collected = collection.get('files', [])
            collected_tests = collection.get('test_count', 0)
            if not collected:
                errors.append('Pytest не передал список файлов.')
            shards = split_test_files(collected, previous)
            with ExitStack() as stack:
                queues = [iter(enumerate(pytest_batches(shard, previous), 1)) for shard in shards]
                workers = {}
                while True:
                    check_stop()
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired('pytest', PYTEST_TIMEOUT)
                    for i, batches in enumerate(queues, 1):
                        if i in workers:
                            key, proc, batch_stack = workers[i]
                            if proc.poll() is None:
                                continue
                            batch_stack.close()
                            del workers[i]
                            print(f'{key}: код выхода {proc.returncode}', flush=True)
                        pending = next(batches, None)
                        if pending is not None:
                            number, batch = pending
                            key = f'pytest-{i}-{number:02}'
                            batch_stack = stack.enter_context(ExitStack())
                            proc = launch(batch_stack, key, envs[i-1], batch)
                            workers[i] = (key, proc, batch_stack)
                            print(f'{key}: запущено ({len(batch)} файлов)', flush=True)
                    if not workers:
                        break
                    time.sleep(0.25)
    except subprocess.TimeoutExpired:
        errors.append('Превышен общий лимит pytest в 4 часа.')
    except NightlyInterrupted as error:
        errors.append(str(error))
        raise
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
            for entry in json_lines(result):
                if 'failure' in entry:
                    failure = entry['failure']
                    failure['error'] = redact(failure['error'])[:2000]
                    failures.setdefault(failure['id'], failure)
                file_seconds.update(entry.get('file_seconds', {}))
                outcomes.update(entry.get('outcomes', {}))
        if file_seconds:
            report['pytest_file_seconds'] = {**previous,
                                             **{path: round(seconds, 3) for path, seconds in file_seconds.items()}}
        statuses.update({key: proc.returncode for key, proc in processes.items()})
        for key, code in statuses.items():
            if code:
                errors.append(f'{key}: код выхода {code}.')
        status = 'failed' if errors or failures else 'ok'
        report['steps']['pytest'] = {
            'status': status, 'duration_seconds': round(time.monotonic()-started, 2),
            'errors': errors, 'failures': list(failures.values()), 'tail': tail, 'log': log_name,
            'collected_tests': collected_tests, 'outcomes': dict(outcomes), 'exit_codes': statuses,
        }
        print('pytest: ' + status, flush=True)


def json_lines(path):
    if not path.is_file():
        return
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            try:
                yield json.loads(line)
            except ValueError:
                # A process killed mid-write may leave a partial last record.
                continue


def doc_command(step, tree, command, env, output, timeout, check_stop, *, stop_grace=0):
    started = time.monotonic()
    step.update(status='failed', errors=[])
    try:
        check_stop()
        with logged_process(tree, command, env, output, stop_grace=stop_grace) as proc:
            code = wait_for_process(proc, started + timeout, check_stop)
        if code == 0:
            step['status'] = 'ok'
        elif code == 75:
            with output.open(encoding='utf-8', errors='replace') as stream:
                reason = next((line.removeprefix('DOC_SKIP: ').strip() for line in stream
                               if line.startswith('DOC_SKIP: ')), '')
            if reason:
                step.update(status='skipped', reason=reason)
        if step['status'] == 'failed':
            step['errors'] = error_lines(output) or [f'Код выхода {code}.']
    except subprocess.TimeoutExpired:
        step['errors'] = ['Превышен лимит времени учебной проверки.', *error_lines(output)]
    except OSError as error:
        step['errors'] = [f'Не удалось выполнить учебную проверку ({type(error).__name__}).']
    except NightlyInterrupted as error:
        step['errors'] = [str(error)]
        raise
    finally:
        step['duration_seconds'] = round(time.monotonic() - started, 2)


def doc_shot_results(step, journal):
    frames = {}
    total = None
    for event in json_lines(journal):
        if 'total' in event:
            total = event['total']
        if 'id' in event:
            frames[event['id']] = event.get('error')
    failures = [{'id': key, 'error': redact(error)[:320]} for key, error in frames.items() if error]
    passed = len(frames) - len(failures)
    step.update(shots_passed=passed, shots_total=total, failures=failures)
    if step['status'] == 'ok' and (not total or passed != total or failures):
        step['status'] = 'failed'
        step['errors'].append('Съёмка не подтвердила прохождение всех выбранных кадров.')


def doc_walks(tree, tools, tmp, env, steps, check_stop):
    dist = tmp / 'doc-dist'
    doc_env = dict(env, DOC_TOOLS_DIR=str(tools), DOC_BUILD_DIR=str(dist),
                   TMPDIR=str(tmp), P4_CACHE_DIR=str(tmp / 'doc-vite'),
                   XDG_CACHE_HOME=str(tmp / 'doc-cache'), DOC_NIGHTLY='1')
    build = steps['doc_walk_build'] = {}
    doc_command(build, tree / 'apps/platform',
                (tools / 'node/bin/node', 'node_modules/vite/bin/vite.js', 'build', '--configLoader', 'runner'),
                dict(doc_env, P2_DIST_DIR=str(dist)), tmp / 'doc_walk_build.log', 900, check_stop)
    for profile in DOC_PROFILES:
        key = f'doc_walk_{profile}'
        step = steps[key] = {}
        journal = tmp / (key + '.jsonl')
        if build['status'] != 'ok':
            step.update(status='skipped', duration_seconds=0, reason='Сборка для учебного стенда не готова.', errors=[])
            doc_shot_results(step, journal)
            continue
        with tempfile.TemporaryDirectory(prefix=DOC_WORK_PREFIX + '-', dir='/tmp') as work:
            step_env = dict(doc_env, DOC_PROFILE=profile, DOC_WORK_PREFIX=DOC_WORK_PREFIX,
                            DOC_WORK_DIR=work, DOC_SHOTS=str(tmp / key), DOC_SHOTS_RESULT=str(journal),
                            DOC_BROWSER_GREP='учебные иллюстрации и обход справки')
            try:
                doc_command(step, tree, (tree / 'apps/platform/e2e/doc-run.sh', 'shots'), step_env,
                            tmp / (key + '.log'), DOC_WALK_TIMEOUT, check_stop, stop_grace=25)
            finally:
                doc_shot_results(step, journal)


def check_environment(source):
    # Market credentials, AI providers and all existing database URLs stay outside the checks.
    env = {k: v for k, v in source.items() if k in ('HOME', 'PATH', 'LANG', 'LC_ALL', 'USER', 'XDG_RUNTIME_DIR')}
    return dict(env, PYTHONDONTWRITEBYTECODE='1', CI='true', UV_THREADPOOL_SIZE='2',
                DATABASE_URL='sqlite://', PERF_BUDGET_FACTOR='2')


def result_status(steps):
    return 'ok' if all(entry['status'] in ('ok', 'skipped') for entry in steps.values()) else 'failed'


def manual_doc_walk():
    tree = Path(__file__).resolve().parents[1]
    steps = {}
    with stop_on_signal() as check_stop:
        try:
            with tempfile.TemporaryDirectory(prefix='codex-NIGHT1-walk-', dir='/tmp') as tmp:
                doc_walks(tree, tree / '.tools', Path(tmp), check_environment(os.environ), steps, check_stop)
                check_stop()
        except NightlyInterrupted as error:
            steps['runner'] = {'status': 'failed', 'duration_seconds': 0, 'errors': [str(error)]}
    status = result_status(steps)
    print(json.dumps({'status': status, 'steps': steps}, ensure_ascii=False, indent=2))
    return int(status == 'failed')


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


def cluster_running(pid_file):
    try:
        with pid_file.open(encoding='utf-8') as stream:
            pid = int(stream.readline())
    except (FileNotFoundError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        # A postmaster changes into its data directory before writing this PID.
        # A stale PID may now belong to an unrelated process.
        return Path(f'/proc/{pid}/cwd').readlink() == pid_file.parent.resolve()
    except FileNotFoundError:
        return False
    except PermissionError:
        return True


def cleanup_nightly(layout):
    """Recover scratch left by an uncatchable stop after systemd kills the cgroup."""
    work = layout.nightly / 'artifacts/nightly-work'
    if work.is_symlink() or not work.is_dir():
        return 0
    active = []
    try:
        with lock(layout.nightlies):
            for path in work.glob('run-*'):
                if path.is_symlink() or not path.is_dir():
                    continue
                if any(cluster_running(path / name / 'pgdata/postmaster.pid') for name in ('pg1', 'pg2')):
                    active.append(str(path))
                else:
                    shutil.rmtree(path)
    except OperationsError:
        # A concurrent invocation now owns the work directory.
        pass
    if active:
        raise OSError(f'Временный кластер PostgreSQL ещё работает в {", ".join(active)}.')
    return 0


def nightly(layout):
    report = {'at': utc().isoformat(), 'sha': None, 'status': 'failed', 'steps': {}}
    layout.nightlies.mkdir(parents=True, exist_ok=True)
    try:
        with lock(layout.nightlies), stop_on_signal() as check_stop:
            try:
                with lock(layout.dev, shared=True):
                    do_checks(layout, report, check_stop)
            except NightlyInterrupted as error:
                report['status'] = 'failed'
                report['steps']['runner'] = {'status': 'failed', 'duration_seconds': 0, 'errors': [str(error)]}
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


def do_checks(layout, report, check_stop):
    check_stop()
    report['sha'] = git(layout.dev, 'rev-parse', 'HEAD')
    started = time.monotonic()
    prepare(layout, report['sha'])
    report['steps']['worktree'] = {'status': 'ok', 'duration_seconds': round(time.monotonic()-started, 2), 'errors': []}
    work = layout.nightly / 'artifacts/nightly-work'
    work.mkdir(parents=True, exist_ok=True)
    env = check_environment(layout.env)
    python = layout.nightly / '.venv/bin/python'
    with tempfile.TemporaryDirectory(prefix='run-', dir=work) as name:
        tmp = Path(name)
        # Keep the Unix socket path below the platform limit.
        env.update(TMPDIR=str(tmp), P4_CACHE_DIR=str(tmp / 'vite'))

        def step(key, command, timeout, step_env=env):
            check_stop()
            started = time.monotonic()
            output = tmp / (key + '.log')
            errors = []
            try:
                with logged_process(layout.nightly, command, step_env, output) as proc:
                    status = wait_for_process(proc, started + timeout, check_stop)
            except subprocess.TimeoutExpired:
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
                pytest_shards(layout.nightly, python, tmp, layout.nightlies, envs, report, check_stop=check_stop)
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
        doc_walks(layout.nightly, layout.dev / '.tools', tmp, env, report['steps'], check_stop)
        for key in ('doc_walk_build', 'doc_walk_docs', 'doc_walk_shop'):
            print(key + ': ' + report['steps'][key]['status'], flush=True)
    check_stop()
    report['status'] = result_status(report['steps'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Ручная проверка сценариев справки в текущем дереве SlimTeam.')
    parser.add_argument('--doc-walk', action='store_true', required=True, help='Снять кадры профилей docs и shop.')
    parser.parse_args()
    raise SystemExit(manual_doc_walk())
