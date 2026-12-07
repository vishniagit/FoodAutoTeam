"""Exercise the operator CLI against disposable directories and fake commands."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

SHA0 = 'a' * 40
SHA1 = 'b' * 40
ROOT = Path(__file__).resolve().parents[1]
DUMP = '20261129T100000Z-11223344.dump'

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

cmd = Path(sys.argv[0]).name
args = sys.argv[1:]
base = Path(os.environ['MOCK_ROOT'])
with (base/'calls').open('a') as f:
    f.write(json.dumps([cmd, Path.cwd().name, *args])+'\n')
failure = os.getenv('MOCK_FAILURE')
current = base/'prod-sha'
tree_sha = base/(Path.cwd().name+'-sha')
if cmd == 'git':
    if args[0] == '--no-optional-locks':
        args.pop(0)
    op = args[0]
    if op == 'rev-parse':
        if '--verify' in args:
            if failure == 'sha':
                sys.exit(1)
            print(args[-1].split('^')[0])
        else:
            print(tree_sha.read_text() if tree_sha.exists() else 'a'*40)
    elif op == 'merge-base' and failure == 'ancestor':
        sys.exit(1)
    elif op == 'diff':
        if failure == 'dirty' and args[1:] == ['--name-only', 'HEAD', '--']:
            print('dirty.py')
        if '--name-status' in args and os.getenv('MOCK_MIGRATION'):
            print('A\tapps/api/migrations/versions/b_new.py')
        if 'apps/api/' in args and len(args) > 1 and args[2:4] == ['a'*40, 'b'*40]:
            if os.getenv('MOCK_MIGRATION') or os.getenv('MOCK_API_CHANGE'):
                print('apps/api/domains/platform_v3/products.py')
    elif op in ('checkout', 'merge'):
        if op == 'merge':
            print('merge output')
        tree_sha.write_text(args[-1])
    elif op == 'worktree':
        Path(args[-2]).mkdir(parents=True)
elif cmd == 'systemctl' and failure == 'restart' and 'restart' in args:
    sys.exit(1)
elif cmd == 'journalctl':
    from datetime import datetime, timezone
    local = 'slimteam-postgres-backup.service' in args
    body = {'archive_readable': failure != 'local', 'backup': os.environ['MOCK_DUMP']} if local else {
        'verified': failure != 'offsite', 'backup': os.environ['MOCK_DUMP'], 'bytes': 2}
    print(json.dumps({'__REALTIME_TIMESTAMP': int(datetime.now(timezone.utc).timestamp()*1e6),
                      'MESSAGE': json.dumps(body)}))
elif cmd == 'systemd-run':
    for i in range(1, 26):
        print(f'build output {i:02}', file=sys.stderr)
    if failure == 'build':
        sys.exit(8)
    (Path(os.environ['P2_DIST_DIR'])/'index.html').write_text('build')
elif cmd == 'pnpm':
    print('install output')
elif cmd == 'node' and args[:1] == ['tools/blocks/frontend.mjs']:
    sys.exit(int(failure == 'blocks'))
elif cmd == 'node':
    link = (base/'stand/dist-current').resolve()
    assert os.environ['CENSUS_LOGIN'] == 'stand-head'
    assert os.environ['CENSUS_PASSWORD'] == 'stand-fixture'
    assert (base/'dist/current').resolve() == base/'dist/old'
    candidate = '--baseline' in args
    assert link.name == ('b'*8 if candidate else 'old')
    if failure == 'census-runner' and candidate:
        sys.exit(8)
    metrics = dict(rows=0 if candidate and failure == 'census' else 146,
                   cards=1, charts=0, svg=2, inputs=3, text=100, h1='Товары', errors=[])
    Path(args[args.index('--output') + 1]).write_text(json.dumps({'routes': {'/products?tab=registry': metrics}}))
elif cmd == 'curl':
    print('200')
elif cmd == 'python':
    if args[0].endswith('smoke.py'):
        sys.exit(int(failure == 'smoke'))
    elif args[:2] == ['-m', 'apps.api.migrate']:
        name = 'stand-db-head' if Path.cwd().name == 'INT' else 'db-head'
        (base/name).write_text('b')
    elif args[:3] == ['-m', 'alembic', 'downgrade']:
        (base/'db-head').write_text(args[3])
    elif 'get_current_head' in args[1]:
        print('b' if os.getenv('MOCK_MIGRATION') and (Path.cwd().name == 'dev'
              or current.read_text().startswith('b')) else 'a')
    else:
        print((base/'db-head').read_text())
'''


@pytest.fixture
def server(tmp_path):
    dev = tmp_path/'dev'
    prod = tmp_path/'prod'
    dist = tmp_path/'dist'
    off = tmp_path/'trees'
    stand = tmp_path/'stand'
    for path in (dev, prod, dist/'old', off/'MSI', off/'INT', stand/'dist-releases/old',
                 dev/'.tools/node/bin', dev/'artifacts/backups/postgresql', dev/'.venv/bin', prod/'.venv/bin',
                 off/'INT/.venv/bin', dev/'scripts'):
        path.mkdir(parents=True)
    for path in (dist/'old', stand/'dist-releases/old'):
        (path/'index.html').touch()
    (dist/'current').symlink_to(dist/'old')
    (stand/'dist-current').symlink_to(stand/'dist-releases/old')
    (tmp_path/'prod-sha').write_text(SHA0)
    (tmp_path/'db-head').write_text('a')
    (stand/'accounts.env').write_text('STAND_HEAD_PASSWORD=stand-fixture\n')
    (stand/'stand.env').touch()
    dump = dev/'artifacts/backups/postgresql'/DUMP
    dump.write_text('ok')
    dump.with_suffix('.dump.json').touch()
    (dev/'.env.ui-check').write_text('UI_CHECK_LOGIN=fixture\nUI_CHECK_PASSWORD=fixture\n')
    shutil.copy(ROOT/'scripts/smoke.sh', dev/'scripts/smoke.sh')
    # The CLI sandbox may be on tmpfs, below the production disk threshold.
    (tmp_path/'sitecustomize.py').write_text(
        'import shutil\nfrom types import SimpleNamespace\n'
        'from pathlib import Path\n'
        'shutil.disk_usage = lambda path: SimpleNamespace(free=11 * 1024**3)\n'
        '_read = Path.read_text\n'
        'Path.read_text = lambda self, *a, **kw: "MemAvailable: 7340032 kB\\n" '
        'if str(self) == "/proc/meminfo" else _read(self, *a, **kw)\n')
    bin_path = dev/'.tools/node/bin'
    for path in (*(bin_path/command for command in ('git', 'systemctl', 'journalctl', 'curl', 'systemd-run', 'pnpm', 'node')),
                 dev/'.venv/bin/python', prod/'.venv/bin/python', off/'INT/.venv/bin/python'):
        path.write_text(MOCK)
        path.chmod(0o700)
    return {**os.environ, 'PATH': str(bin_path)+':'+os.environ['PATH'],
            'SLIMTEAM_DEV_DIR': str(dev), 'SLIMTEAM_PROD_DIR': str(prod),
            'SLIMTEAM_DIST_DIR': str(dist), 'SLIMTEAM_WORKTREES_DIR': str(off), 'SLIMTEAM_STAND_DIR': str(stand),
            'MOCK_ROOT': str(tmp_path), 'MOCK_DUMP': DUMP, 'PYTHONPATH': str(tmp_path)}


def invoke(server, script, sha, *flags, **env):
    return subprocess.run([ROOT/'scripts'/script, sha, *flags], env=server | env,
                          capture_output=True, text=True, timeout=20, check=False)


def is_census(row):
    return row[0] == 'node' and 'tools/blocks/frontend.mjs' not in row


def calls(tmp_path):
    path = tmp_path/'calls'
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_dry_run(server, tmp_path):
    response = invoke(server, 'release.sh', SHA1, '--dry-run', MOCK_MIGRATION='1')
    assert response.returncode == 0, response.stderr
    assert 'b_new.py' in response.stdout
    assert 'slimteam-finance-sources' in response.stdout
    assert {row[0] for row in calls(tmp_path)} == {'git'}
    assert not (tmp_path/'dev/artifacts/releases').exists()
    stand = invoke(server, 'stand-update.sh', SHA1, '--dry-run')
    assert stand.returncode == 0, stand.stderr
    assert (tmp_path/'stand/dist-current').resolve() == tmp_path/'stand/dist-releases/old'
    assert not (tmp_path/'stand/api-sha.txt').exists()


@pytest.mark.parametrize(('failure', 'detail'), (
    ('sha', 'не найден'), ('ancestor', 'fast-forward'), ('dirty', 'dirty.py'),
    ('local', 'подтверждения читаемости'), ('offsite', 'подтверждения offsite'),
))
def test_preflight_and_backup_stop_before_merge(server, tmp_path, failure, detail):
    response = invoke(server, 'release.sh', SHA1, MOCK_FAILURE=failure)
    assert response.returncode == 1
    assert detail in response.stdout + response.stderr
    assert not any('merge' in row or row[0] == 'systemd-run' for row in calls(tmp_path))


def test_resource_stops(monkeypatch, tmp_path):
    from scripts import platform_operations as ops
    monkeypatch.setattr(ops.shutil, 'disk_usage', lambda _: type('Usage', (), {'free': 0})())
    with pytest.raises(ops.OperationsError, match='10 ГиБ'):
        ops.resources(tmp_path)
    monkeypatch.setattr(ops.shutil, 'disk_usage', lambda _: type('Usage', (), {'free': 11 * 1024**3})())
    monkeypatch.setattr(ops.Path, 'read_text', lambda *a, **kw: 'MemAvailable: 1024 kB\n')
    with pytest.raises(ops.OperationsError, match='6 ГиБ'):
        ops.resources(tmp_path)


def test_lock_and_nightly_skip(server, tmp_path):
    fd = os.open(tmp_path/'dev', os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        response = invoke(server, 'release.sh', SHA1, '--dry-run')
        assert response.returncode == 1
        assert 'занят lock' in response.stderr.lower()
        nightly = subprocess.run([ROOT/'scripts/nightly-check.sh'], env=server, capture_output=True,
                                 text=True, timeout=20)
        assert nightly.returncode == 0
        assert json.loads((tmp_path/'dev/artifacts/nightly/latest.json').read_text())['status'] == 'skipped'
    finally:
        os.close(fd)
    assert calls(tmp_path) == []


@pytest.mark.parametrize('migration', [False, True])
def test_smoke_failure_and_rollback(server, tmp_path, migration):
    env = {'MOCK_MIGRATION': 'yes'} if migration else {}
    if migration:
        (tmp_path/'stand/api-sha.txt').write_text(SHA1 + '\n')
    result = invoke(server, 'release.sh', SHA1, MOCK_FAILURE='smoke', **env)
    assert result.returncode == 1
    link = tmp_path/'dist/current'
    journal = tmp_path/'dev/artifacts/releases/releases.jsonl'
    last = json.loads(journal.read_text().splitlines()[-1])
    assert last['backup'] == DUMP
    assert last['old_sha'] == SHA0 and last['new_sha'] == SHA1
    assert any('slimteam-finance-sources' in row for row in calls(tmp_path))
    if migration:
        assert last['result'] == 'failed'
        assert link.resolve().name == SHA1[:8]
        assert (tmp_path/'db-head').read_text() == 'b'
        plan = invoke(server, 'rollback.sh', SHA0, '--dry-run', **env)
        assert plan.returncode == 0, plan.stderr
        assert 'Downgrade до a' in plan.stdout
        assert link.resolve().name == SHA1[:8]
        assert (tmp_path/'db-head').read_text() == 'b'
        rolled = invoke(server, 'rollback.sh', SHA0, **env)
        assert rolled.returncode == 0, rolled.stderr
        assert (tmp_path/'db-head').read_text() == 'a'
        actions = calls(tmp_path)
        assert next(i for i, row in enumerate(actions) if 'downgrade' in row) < max(
            i for i, row in enumerate(actions) if 'checkout' in row)
    else:
        assert last['result'] == 'auto_rolled_back'
    assert link.resolve().name == 'old'
    assert (tmp_path/'prod-sha').read_text() == SHA0


def test_successful_release_warms_after_smoke(server, tmp_path):
    first = invoke(server, 'release.sh', SHA1, '--dry-run')
    assert first.returncode == 0, first.stderr
    assert not (tmp_path/'trees/BUILD').exists()
    result = invoke(server, 'release.sh', SHA1)
    assert result.returncode == 0, result.stderr
    actions = calls(tmp_path)
    scans = [i for i, row in enumerate(actions) if is_census(row)]
    assert len(scans) == 2
    assert next(i for i, row in enumerate(actions) if row[0] == 'systemd-run') < scans[0]
    assert scans[1] < next(i for i, row in enumerate(actions) if row[:3] == ['git', 'prod', 'checkout'])
    assert (tmp_path/'stand/dist-current').resolve() == tmp_path/'stand/dist-releases/old'
    smokes = [row for row in actions if any(arg.endswith('smoke.py') for arg in row)]
    assert len(smokes) == 2 and smokes[1][-1] == '--warmup'
    journal = tmp_path/'dev/artifacts/releases/releases.jsonl'
    row = json.loads(journal.read_text().splitlines()[-1])
    assert row['result'] == 'ok'
    detail = (journal.parent / row['commands_log']).read_text()
    for message in ('merge output', 'install output', 'build output 25'):
        assert message in detail
        assert message not in result.stdout + result.stderr


@pytest.mark.parametrize('failure', ['census', 'census-runner'])
def test_census_stops_release_and_restores_stand(server, tmp_path, failure):
    result = invoke(server, 'release.sh', SHA1, MOCK_FAILURE=failure)
    assert result.returncode == 1
    actions = calls(tmp_path)
    assert sum(is_census(row) for row in actions) == 2
    assert not any(row[:2] == ['git', 'prod'] and 'checkout' in row for row in actions)
    assert not any(row[0] == 'systemctl' and 'restart' in row for row in actions)
    assert (tmp_path/'stand/dist-current').resolve() == tmp_path/'stand/dist-releases/old'
    assert (tmp_path/'dist/current').resolve() == tmp_path/'dist/old'
    directory = tmp_path/'dev/artifacts/releases'
    row = json.loads((directory/'releases.jsonl').read_text().splitlines()[-1])
    assert row['result'] == 'failed'
    assert row['step'] == 'Перепись интерфейса на стенде'
    assert not list(directory.glob('ui-census-*'))
    if failure == 'census':
        assert '/products?tab=registry: rows: 146 → 0' in (directory/row['commands_log']).read_text()


def test_api_change_requires_successful_stand_update(server, tmp_path):
    result = invoke(server, 'release.sh', SHA1, MOCK_API_CHANGE='yes')
    assert result.returncode == 1
    assert f'scripts/stand-update.sh {SHA1} --api-only' in result.stdout
    assert not any(is_census(row) for row in calls(tmp_path))
    failed_update = invoke(server, 'stand-update.sh', SHA1, '--api-only', MOCK_FAILURE='restart')
    assert failed_update.returncode == 1
    assert (tmp_path/'stand/api-sha.txt').read_text().strip() == 'pending'
    update = invoke(server, 'stand-update.sh', SHA1, '--api-only')
    assert update.returncode == 0, update.stderr
    assert (tmp_path/'stand/api-sha.txt').read_text().strip() == SHA1
    assert (tmp_path/'stand/dist-current').resolve() == tmp_path/'stand/dist-releases/old'
    assert not (tmp_path/'stand/dist-releases'/SHA1[:8]).exists()
    result = invoke(server, 'release.sh', SHA1, MOCK_API_CHANGE='yes')
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('reason', [None, '', '   ', 'строка\nстрока'])
def test_census_skip_requires_a_single_line_reason(server, tmp_path, reason):
    flags = ('--skip-ui-census',) if reason is None else ('--skip-ui-census', reason)
    assert invoke(server, 'release.sh', SHA1, *flags).returncode == 2
    assert calls(tmp_path) == []


def test_census_skip_is_logged_before_production_switch(server, tmp_path):
    reason = 'Стенд на обслуживании'
    result = invoke(server, 'release.sh', SHA1, '--skip-ui-census', reason, MOCK_API_CHANGE='yes')
    assert result.returncode == 0, result.stderr
    assert not any(is_census(row) for row in calls(tmp_path))
    directory = tmp_path/'dev/artifacts/releases'
    skipped, switching, *_ = [json.loads(line) for line in (directory/'releases.jsonl').read_text().splitlines()]
    assert skipped['result'] == 'ui_census_skipped'
    assert switching['result'] == 'switching'
    assert skipped['ui_census_skip_reason'] == switching['ui_census_skip_reason'] == reason
    assert reason in (directory/skipped['log']).read_text()


def test_census_comparison_rules(tmp_path):
    sample = dict(rows=12, cards=3, charts=2, svg=4, inputs=6, text=100, h1='Экран', errors=['old'])
    routes = ('/empty', '/half', '/failed', '/missing', '/settings?tab=system')
    previous = {route: sample for route in routes}
    changed = {
        '/empty': sample | dict(rows=0, cards=0, charts=0, text=49, h1='Другой', errors=['old', 'new']),
        '/half': sample | dict(text=50, svg=0, inputs=0),
        '/failed': {'failed': 'таймаут ожидания ответов после HTTP 202'},
        '/settings?tab=system': sample | dict(rows=0, cards=0, charts=0, text=15, errors=['old', 'new']),
        '/added': sample | dict(errors=[]),
    }
    before, after = tmp_path/'before.json', tmp_path/'after.json'
    before.write_text(json.dumps({'routes': previous}))
    after.write_text(json.dumps({'routes': changed}))
    command = ['python3', ROOT/'scripts/ui-census-compare.py', before, after]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert '/half:' not in result.stdout
    assert '/added:' not in result.stdout
    assert '/missing: маршрут отсутствует' in result.stdout
    assert '/failed: новая сборка: таймаут' in result.stdout
    assert [line for line in result.stdout.splitlines() if line.startswith('/settings')] == [
        '/settings?tab=system: новые pageerror: 1']
    for message in ('rows: 12 → 0', 'charts: 2 → 0', 'cards: 3 → 0', 'длина текста: 100 → 49',
                    'новые pageerror: 1', 'изменился h1'):
        assert f'/empty: {message}' in result.stdout
    after.write_text(before.read_text())
    assert subprocess.run(command, capture_output=True, check=False).returncode == 0
    after.write_text('{"routes": {"/half": {"rows": 0}}}')
    assert subprocess.run(command, capture_output=True, check=False).returncode == 2


def test_block_boundary_check_stops_release_before_build(server, tmp_path):
    result = invoke(server, 'release.sh', SHA1, MOCK_FAILURE='blocks')
    assert result.returncode == 1
    actions = calls(tmp_path)
    assert any(row[:2] == ['node', 'BUILD'] and 'tools/blocks/frontend.mjs' in row for row in actions)
    assert not any(row[0] == 'systemd-run' or is_census(row) for row in actions)
    assert (tmp_path/'dist/current').resolve() == tmp_path/'dist/old'
    row = json.loads((tmp_path/'dev/artifacts/releases/releases.jsonl').read_text().splitlines()[-1])
    assert row['result'] == 'failed' and row['step'] == 'Сборка'


def test_failed_release_prints_last_twenty_lines_of_failed_command(server, tmp_path):
    result = invoke(server, 'release.sh', SHA1, MOCK_FAILURE='build')
    assert result.returncode == 1
    assert [line for line in result.stderr.splitlines() if line.startswith('build output')] == [
        f'build output {i:02}' for i in range(6, 26)]
    journal = tmp_path/'dev/artifacts/releases/releases.jsonl'
    row = json.loads(journal.read_text().splitlines()[-1])
    assert row['result'] == 'failed'
    assert 'build output 01' in (journal.parent / row['commands_log']).read_text()


def test_nightly_skip_keeps_actual_result_and_prunes_only_history(tmp_path):
    from datetime import timedelta
    from scripts.platform_nightly import save_report, utc
    stamp = utc()
    old = tmp_path/(stamp-timedelta(days=31)).strftime('%Y%m%dT%H%M%S.%fZ.json')
    old.touch()
    unrelated = tmp_path/'2000-other.json'
    unrelated.touch()
    old_log = tmp_path/((stamp-timedelta(days=15)).strftime('%Y%m%dT%H%M%S.%fZ') + '-pytest.log')
    recent_log = tmp_path/((stamp-timedelta(days=13)).strftime('%Y%m%dT%H%M%S.%fZ') + '-pytest.log')
    manual_log = tmp_path/'manual-pytest.log'
    for log in (old_log, recent_log, manual_log):
        log.touch()
    at = stamp.isoformat()
    timings = {'tests/test_example.py': 10}
    save_report(tmp_path, {'status': 'failed', 'at': at, 'sha': SHA0, 'steps': {},
                           'pytest_file_seconds': timings})
    save_report(tmp_path, {'status': 'skipped', 'at': at, 'sha': None, 'steps': {}})
    report = json.loads((tmp_path/'latest.json').read_text())
    assert report['last_run'] == {'status': 'failed', 'at': at, 'sha': SHA0}
    assert report['pytest_file_seconds'] == timings
    assert not old.exists() and unrelated.exists()
    assert not old_log.exists() and recent_log.exists() and manual_log.exists()


def test_nightly_splits_by_file_time_or_alternates_without_history():
    from scripts.platform_nightly import split_test_files
    files = ['d.py', 'c.py', 'b.py', 'a.py']
    assert split_test_files(files, {'removed.py': 20}) == (['a.py', 'c.py'], ['b.py', 'd.py'])
    assert split_test_files(files, {'a.py': 12, 'b.py': 10, 'c.py': 9, 'd.py': 7}) == (
        ['a.py', 'd.py'], ['b.py', 'c.py'])


def test_nightly_batches_bound_file_count_and_estimated_runtime(monkeypatch):
    from scripts import platform_nightly as nightly

    monkeypatch.setattr(nightly, 'PYTEST_BATCH_FILES', 3)
    monkeypatch.setattr(nightly, 'PYTEST_BATCH_SECONDS', 10)
    files = ['a.py', 'b.py', 'c.py', 'd.py', 'e.py']
    assert list(nightly.pytest_batches(files, {})) == [files[:3], files[3:]]
    timing = dict(zip(files, (3, 3, 8, 12, 2), strict=True))
    assert list(nightly.pytest_batches(files, timing)) == [files[:2], ['c.py'], ['d.py'], ['e.py']]
    assert not list(nightly.pytest_batches([], timing))


@pytest.mark.parametrize(('profile_error', 'expected'), [
    (None, 'ok'),
    ('порты учебного стенда заняты', 'skipped'),
    ('доступно меньше 6 ГиБ памяти для браузера', 'skipped'),
    ('broken frame', 'failed'),
])
def test_nightly_doc_walks_follow_smoke_and_save_results(tmp_path, monkeypatch, profile_error, expected):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from scripts import platform_nightly as nightly

    layout = SimpleNamespace(dev=tmp_path, nightly=tmp_path / 'tree', nightlies=tmp_path / 'report',
                             env={'PATH': os.defpath, 'WB_API_TOKEN': 'fake'})
    calls = []
    scratch = []

    @contextmanager
    def fake_databases(*_):
        calls.append('pytest start')
        yield [{'TEST_DATABASE_URL': 'postgresql:///postgres?host=/fake'}]
        calls.append('pytest closed')

    @contextmanager
    def fake_process(tree, command, env, output, *, stop_grace=0):
        code = 0
        calls.append(output.stem)
        output.touch()
        if output.stem == 'doc_walk_build':
            assert tree == layout.nightly / 'apps/platform'
            assert env['DOC_BUILD_DIR'] == env['P2_DIST_DIR']
            dist = Path(env['DOC_BUILD_DIR'])
            dist.mkdir()
            (dist / 'index.html').touch()
            scratch.append(dist)
        if output.stem in ('doc_walk_docs', 'doc_walk_shop'):
            assert command == (layout.nightly / 'apps/platform/e2e/doc-run.sh', 'shots')
            assert env['DOC_NIGHTLY'] == '1'
            assert env['DOC_TOOLS_DIR'] == str(layout.dev / '.tools')
            assert 'WB_API_TOKEN' not in env
            assert stop_grace > 0
            assert (Path(env['DOC_BUILD_DIR']) / 'index.html').exists()
            browser = Path(env['DOC_WORK_DIR'])
            shots = Path(env['DOC_SHOTS'])
            assert browser not in scratch and shots not in scratch
            scratch.extend((browser, shots))
            shots.mkdir()
            if env['DOC_PROFILE'] == 'shop' and expected == 'skipped':
                output.write_text(f'DOC_SKIP: {profile_error}\n')
                code = 75
            else:
                events = [{'total': 2}, {'id': 'example'}]
                if env['DOC_PROFILE'] == 'shop' and expected == 'failed':
                    events.append({'id': 'example-m', 'error': f'{profile_error} at http://fixture.local'})
                    output.write_text('Some frames failed\n')
                    code = 1
                else:
                    events.append({'id': 'example-m'})
                Path(env['DOC_SHOTS_RESULT']).write_text(''.join(json.dumps(event) + '\n' for event in events))
        yield SimpleNamespace(returncode=code)

    monkeypatch.setattr(nightly, 'git', lambda *_: SHA0)
    monkeypatch.setattr(nightly, 'prepare', lambda *_: layout.nightly.mkdir())
    monkeypatch.setattr(nightly, 'pytest_databases', fake_databases)
    monkeypatch.setattr(nightly, 'pytest_shards', lambda *_, **__: calls.append('pytest'))
    monkeypatch.setattr(nightly, 'logged_process', fake_process)
    monkeypatch.setattr(nightly, 'wait_for_process', lambda proc, *_: proc.returncode)

    assert nightly.nightly(layout) == int(expected == 'failed')
    report = json.loads((layout.nightlies / 'latest.json').read_text())
    assert report['status'] == report['last_run']['status'] == ('failed' if expected == 'failed' else 'ok')
    assert calls[:3] == ['pytest start', 'pytest', 'alembic_upgrade']
    assert calls.index('pytest closed') < calls.index('doc_walk_build')
    assert calls[-5:] == ['help_coverage', 'smoke', 'doc_walk_build', 'doc_walk_docs', 'doc_walk_shop']
    docs, shop = (report['steps'][f'doc_walk_{profile}'] for profile in ('docs', 'shop'))
    assert (docs['status'], docs['shots_passed'], docs['shots_total'], docs['failures']) == ('ok', 2, 2, [])
    assert shop['status'] == expected
    assert shop['duration_seconds'] >= 0
    if expected == 'skipped':
        assert shop['reason'] == profile_error
        assert (shop['shots_passed'], shop['shots_total'], shop['failures']) == (0, None, [])
    elif expected == 'failed':
        assert (shop['shots_passed'], shop['shots_total']) == (1, 2)
        assert shop['failures'] == [{'id': 'example-m', 'error': 'broken frame at [URL]'}]
    else:
        assert (shop['shots_passed'], shop['shots_total'], shop['failures']) == (2, 2, [])
    assert all(not path.exists() for path in scratch)


def test_nightly_doc_walk_sigterm_allows_stand_cleanup_and_keeps_partial_counts(tmp_path):
    import signal
    from tempfile import TemporaryDirectory
    import time
    from scripts import platform_nightly as nightly

    tree = tmp_path / 'tree'
    stand = tree / 'apps/platform/e2e/doc-run.sh'
    stand.parent.mkdir(parents=True)
    stand.write_text('''#!/bin/sh
trap 'echo stopped >> "$MARKER"; exit 143' TERM
mkdir "$DOC_SHOTS"
printf '%s\n' '{"total":2}' '{"id":"first"}' > "$DOC_SHOTS_RESULT"
printf '%s\n' "$DOC_WORK_DIR" "$DOC_SHOTS" > "$MARKER"
while :; do sleep 1; done
''')
    stand.chmod(0o700)
    node = tmp_path / 'tools/node/bin/node'
    node.parent.mkdir(parents=True)
    node.symlink_to('/bin/true')
    marker = tmp_path / 'signal-marker'
    env = dict(nightly.check_environment(os.environ), MARKER=str(marker))
    steps = {}
    deadline = time.monotonic() + 10
    with nightly.stop_on_signal() as check_stop:
        def stop_when_stand_is_ready():
            if marker.exists() and len(marker.read_text().splitlines()) == 2:
                os.kill(os.getpid(), signal.SIGTERM)
            assert time.monotonic() < deadline, 'Макет учебного стенда не запустился.'
            check_stop()

        with pytest.raises(nightly.NightlyInterrupted, match='SIGTERM'):
            with TemporaryDirectory(dir=tmp_path) as scratch:
                nightly.doc_walks(tree, tmp_path / 'tools', Path(scratch), env, steps, stop_when_stand_is_ready)

    browser, shots, stopped = marker.read_text().splitlines()
    assert stopped == 'stopped'
    assert not Path(browser).exists() and not Path(shots).exists()
    assert 'doc_walk_shop' not in steps
    docs = steps['doc_walk_docs']
    assert (docs['status'], docs['shots_passed'], docs['shots_total']) == ('failed', 1, 2)
    assert 'SIGTERM' in docs['errors'][0]


def test_warmup_waits_for_503_and_checks_query_parameters(monkeypatch):
    import httpx
    from scripts import smoke
    attempts = []

    def respond(request):
        attempts.append(request.url)
        assert request.method == 'GET'
        if request.url.path == '/api/v3/pnl':
            assert request.url.params['months'] == '2026-10'
            return httpx.Response(503 if len(attempts) == 1 else 200)
        return httpx.Response(200)

    monkeypatch.setattr(smoke, 'sleep', lambda *_: None)
    with httpx.Client(base_url='https://fixture.invalid', transport=httpx.MockTransport(respond)) as client:
        paths = [path.format(month='2026-10') for path in smoke.WARMUP]
        assert smoke.warmup(client, sorted(paths, key=lambda path: '/pnl?' not in path), smoke.monotonic()+30)
    assert len(attempts) == len(smoke.WARMUP) + 1
