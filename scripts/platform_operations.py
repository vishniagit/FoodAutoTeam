"""Operator entry points. Dry runs perform read-only preflight checks."""
import argparse
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import quote

from apps.api.services.backup_receipts import LOCAL_BACKUP, OFFSITE_BACKUP, receipts

UNITS = ('slimteam-worker', 'slimteam-ai', 'slimteam-finance-sources',
         'slimteam-platform-api', 'slimteam-platform-snapshots')
MIGRATIONS = 'apps/api/migrations/versions/'
PROD_ORIGIN = 'https://platform.slimteam.ru'
STAND_ORIGIN = 'http://127.0.0.1:13110'
STAND_API_SHA = 'api-sha.txt'
API_PATHS = ('apps/api/', 'alembic.ini', 'pyproject.toml', 'requirements*.txt')
SECTION_ROUTING = 'apps/platform/src/experience/section-routing.ts'
PROD_DB_URL = 'postgresql+psycopg://{user}@/slimteam?host={socket}'
HEAD_CODE = ('from alembic.config import Config; from alembic.script import ScriptDirectory; '
             'print(ScriptDirectory.from_config(Config("alembic.ini")).get_current_head())')
DB_HEAD_CODE = '''
import os
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
with create_engine(os.environ["DATABASE_URL"]).connect() as conn:
    print(MigrationContext.configure(conn).get_current_revision() or "")
'''
STAND_CHECK = '''
import os
from pathlib import Path
import sys
from sqlalchemy.engine import make_url
url = make_url(os.environ["DATABASE_URL"])
socket = url.query.get("host", url.host)
port = url.query.get("port", url.port)
local_socket = isinstance(socket, str) and Path(socket).resolve() == Path(sys.argv[1]).resolve()
loopback = socket in ("127.0.0.1", "localhost", "::1")
if (url.get_backend_name() != "postgresql" or not (local_socket or loopback)
        or str(port) != "5441" or not url.database or url.database == "slimteam"
        or not set(url.query) <= {"host", "port", "connect_timeout"}):
    sys.exit("Небезопасное подключение: нужен локальный PostgreSQL стенда на порту 5441.")
'''
SHA = re.compile(r'[0-9a-f]{7,40}\Z')
DUMP = re.compile(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.dump\Z')


class OperationsError(Exception):
    pass


def utc():
    return datetime.now(timezone.utc)


class Layout:
    def __init__(self):
        home = Path.home()
        self.dev = Path(os.getenv('SLIMTEAM_DEV_DIR', home / 'Foodautoteam'))
        worktrees = Path(os.getenv('SLIMTEAM_WORKTREES_DIR', home / 'Foodautoteam-wt'))
        self.merge = (self.dev, worktrees / 'MSI')
        self.prod = Path(os.getenv('SLIMTEAM_PROD_DIR', home / 'Foodautoteam-platform'))
        self.dist = Path(os.getenv('SLIMTEAM_DIST_DIR', home / 'Foodautoteam-platform-dist'))
        self.stand = worktrees / 'INT'
        self.stand_root = Path(os.getenv('SLIMTEAM_STAND_DIR', home / 'Foodautoteam-stand'))
        self.nightly = worktrees / 'NIGHTLY'
        self.builder = worktrees / 'BUILD'
        self.releases = self.dev / 'artifacts/releases'
        self.nightlies = self.dev / 'artifacts/nightly'
        self.env = dict(os.environ)
        tools = self.dev / '.tools'
        self.env['PATH'] = f"{tools}/node/bin:{tools}/pnpm/node_modules/.bin:{self.env['PATH']}"
        self.env['PYTHONDONTWRITEBYTECODE'] = '1'

    def production_env(self):
        owner = quote(self.dev.parent.name, safe='')
        socket = quote(str(self.dev / '.tools/postgresql/production/socket'), safe='/')
        env = {key: value for key, value in self.env.items() if not key.startswith('PG')}
        return dict(env, DATABASE_URL=PROD_DB_URL.format(user=owner, socket=socket))


@contextmanager
def lock(path, shared=False):
    # All entry points use the same directory inode even if scripts are run from
    # different worktrees. Opening it for flock leaves dry runs read-only.
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OperationsError('Занят lock операций: идёт выпуск, откат или ночная проверка.') from None
        yield
    finally:
        os.close(fd)


def run(args, *, cwd=None, env=None, timeout=120, capture=False, label=None, output=None):
    args = [str(arg) for arg in args]
    name = label or ' '.join(shlex.quote(arg) for arg in args[:3])
    if output is not None:
        with output.open('ab+') as stream:
            stream.write(f'\n{utc().isoformat()} {name} ({cwd})\n'.encode())
            stream.flush()
            start = stream.tell()
            try:
                subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=True,
                               stdout=stream, stderr=subprocess.STDOUT)
            except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as error:
                stream.seek(start)
                for line in deque(stream, maxlen=20):
                    print(line.decode('utf-8', errors='replace').rstrip('\r\n'), file=sys.stderr, flush=True)
                if isinstance(error, KeyboardInterrupt):
                    raise
                detail = (f'код выхода {error.returncode}' if isinstance(error, subprocess.CalledProcessError)
                          else 'процесс недоступен или истёк срок ожидания')
                raise OperationsError(f'{name}: {detail}. Вывод в {output}.') from None
        return
    try:
        result = subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=False, text=True,
                                capture_output=capture)
    except (OSError, subprocess.TimeoutExpired):
        raise OperationsError(f'{name}: процесс недоступен или истёк срок ожидания.') from None
    if result.returncode:
        raise OperationsError(f'{name}: код выхода {result.returncode}.')
    return result.stdout.strip() if capture else None


def git(tree, *args):
    return run(['git', '--no-optional-locks', *args], cwd=tree, capture=True, label='git ' + args[0])


def resolve(tree, sha):
    if not SHA.fullmatch(sha):
        raise OperationsError('Укажите SHA коммита (от 7 до 40 шестнадцатеричных символов).')
    try:
        return git(tree, 'rev-parse', '--verify', sha + '^{commit}')
    except OperationsError:
        raise OperationsError(f'Коммит {sha} не найден или сокращение неоднозначно.') from None


def require_ancestor(tree, old, new):
    try:
        git(tree, 'merge-base', '--is-ancestor', old, new)
    except OperationsError:
        raise OperationsError(f'{tree.name}: {new[:12]} не содержит {old[:12]}, fast-forward невозможен.') from None


def tracked_changes(tree, new, allowed=()):
    dirty = set(git(tree, 'diff', '--name-only', 'HEAD', '--').splitlines())
    dirty.update(git(tree, 'diff', '--cached', '--name-only', '--').splitlines())
    staged = set(git(tree, 'diff', '--cached', '--name-only', '--').splitlines())
    changed = set(git(tree, 'diff', '--name-only', 'HEAD', new, '--').splitlines())
    unsafe = (dirty - set(allowed)) | (dirty & changed) | staged
    if unsafe:
        raise OperationsError(f'{tree.name}: незакоммиченные файлы: {", ".join(sorted(unsafe))}.')
    return sorted(dirty)


def resources(*paths):
    for path in paths:
        if shutil.disk_usage(path).free < 10 * 1024**3:
            raise OperationsError(f'На диске {path} требуется не менее 10 ГиБ свободного места.')
    memory = Path('/proc/meminfo').read_text(encoding='utf-8')
    if int(re.search(r'^MemAvailable:\s+(\d+)', memory, re.M)[1]) * 1024 < 6 * 1024**3:
        raise OperationsError('Требуется не менее 6 ГиБ доступной памяти.')


def revisions(tree, old, new):
    edits = git(tree, 'diff', '--name-status', '--no-renames', old, new, '--', MIGRATIONS)
    result = []
    for line in edits.splitlines():
        mode, path = line.split('\t', 1)
        if not path.endswith('.py'):
            continue
        if mode != 'A':
            raise OperationsError(f'Изменена существующая миграция {path}; требуется ручная проверка.')
        result.append(Path(path).name)
    return result


def linked_dist(link, directory):
    target = link.resolve()
    if not link.is_symlink() or target.parent != directory.resolve() or not (target / 'index.html').is_file():
        raise OperationsError(f'{link}: не найден действующий симлинк на сборку.')
    return target


class ReleaseLog:
    def __init__(self, directory, values):
        directory.mkdir(parents=True, exist_ok=True)
        self.journal = directory / 'releases.jsonl'
        self.human = directory / f"{utc():%Y%m%dT%H%M%S.%fZ}-{values['new_sha'][:8]}.log"
        self.output = self.human.with_suffix('.commands.log')
        self.values = values

    def write(self, message):
        print(message, flush=True)
        with self.human.open('a', encoding='utf-8') as log:
            log.write(f'{utc().isoformat()} {message}\n')

    def step(self, name, action):
        self.write('Начало. ' + name)
        self.values['step'] = name
        action()
        self.values.setdefault('completed', []).append(name)
        self.write('Готово. ' + name)

    def checkpoint(self, result):
        row = {'at': utc().isoformat(), **self.values, 'result': result, 'log': self.human.name}
        if self.output.exists():
            row['commands_log'] = self.output.name
        with self.journal.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())


def systemctl(*args):
    run(['systemctl', '--user', *args], timeout=3900)


def verified_backup(layout, log):
    started = utc()
    systemctl('start', LOCAL_BACKUP)
    local = sorted(receipts(LOCAL_BACKUP, 'archive_readable', started), reverse=True, key=lambda item: item[0])
    if not local:
        raise OperationsError('В журнале нет подтверждения читаемости нового локального бэкапа.')
    body = local[0][1]
    name = Path(body.get('backup') or '').name
    directory = layout.dev / 'artifacts/backups/postgresql'
    dump = directory / name
    if not DUMP.fullmatch(name) or not dump.is_file() or not dump.with_suffix('.dump.json').is_file():
        raise OperationsError('Файл проверенного бэкапа или его манифест отсутствует.')
    log.values['backup'] = name
    log.write('Локальный бэкап ' + name)


def verified_offsite(layout, log):
    started = utc()
    systemctl('start', OFFSITE_BACKUP)
    directory = layout.dev / 'artifacts/backups/postgresql'
    name = log.values['backup']
    size = (directory / name).stat().st_size
    for _, body in receipts(OFFSITE_BACKUP, 'verified', started):
        if body.get('backup') == name and body.get('bytes') == size:
            return
        # The previous version of the unit uploads the newest local archive
        # and its success receipt has a byte count but no file name.
        if ('backup' not in body and body.get('bytes') == size
                and max((p.name for p in directory.glob('*.dump')), default='') == name):
            return
    raise OperationsError('В журнале нет подтверждения offsite для нового бэкапа.')


def check_blocks(layout, tree, *, output=None):
    # Cheap ratchet on block boundaries: a lost or stale baseline fails here, not in the next nightly run.
    run([layout.dev / '.venv/bin/python', 'tools/blocks/check.py', 'python'], cwd=tree, env=layout.env,
        timeout=300, label='Границы блоков (Python)', output=output)
    run(['node', 'tools/blocks/frontend.mjs'], cwd=tree, env=layout.env, timeout=300,
        label='Границы блоков (TypeScript)', output=output)


def build(layout, tree, destination, sha, *, output=None):
    if git(tree, 'rev-parse', 'HEAD') != sha:
        raise OperationsError(f'{tree.name}: HEAD изменился до начала сборки.')
    marker = destination / 'release-sha.txt'
    if destination.exists():
        if marker.is_file() and marker.read_text().strip() == sha and (destination / 'index.html').is_file():
            return
        raise OperationsError(f'Каталог сборки {destination} уже занят.')
    partial = destination.with_name('.' + destination.name + f'.build-{os.getpid()}')
    # A dedicated build tree may have no or stale node_modules: install from the local cache first.
    run(['pnpm', 'install', '--offline', '--frozen-lockfile'], cwd=tree, env=layout.env, timeout=900,
        label='Установка зависимостей', output=output)
    check_blocks(layout, tree, output=output)
    build_env = dict(layout.env, P2_DIST_DIR=str(partial))
    installed = layout.dev / '.tools/photocraft'
    released = layout.dist / 'current/vendor/photocraft'
    for source in (installed, released):
        if source.is_dir():
            build_env.setdefault('PHOTOCRAFT_SRC', str(source))
            break
    partial.mkdir()
    try:
        run(['systemd-run', '--user', '--scope', '-q', '-p', 'MemoryMax=6G',
             'pnpm', '--dir', 'apps/platform', '-s', 'build'], cwd=tree,
            env=build_env, timeout=1800, label='Сборка платформы', output=output)
        if not (partial / 'index.html').is_file():
            raise OperationsError('Сборка не создала index.html.')
        if git(tree, 'rev-parse', 'HEAD') != sha:
            raise OperationsError(f'{tree.name}: HEAD изменился во время сборки.')
        (partial / marker.name).write_text(sha + '\n')
        partial.rename(destination)
    finally:
        if partial.exists():
            shutil.rmtree(partial)


def build_tree(layout, sha):
    # The dev tree carries no frontend dependencies; releases are built in their own detached worktree.
    if not layout.builder.exists():
        run(['git', 'worktree', 'add', '--detach', layout.builder, sha], cwd=layout.dev)
    tracked_changes(layout.builder, sha)
    checkout(layout.builder, sha)
    return layout.builder


def replace_link(link, target):
    next_link = link.with_name(f'.{link.name}-{os.getpid()}')
    next_link.symlink_to(target)
    try:
        next_link.replace(link)
    finally:
        next_link.unlink(missing_ok=True)


def checkout(tree, sha):
    run(['git', 'checkout', '--detach', sha], cwd=tree)


def switch(tree, sha, link, target):
    checkout(tree, sha)
    replace_link(link, target)


def health(origin, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            code = run(['curl', '--disable', '-s', '-o', '/dev/null', '-w', '%{http_code}',
                        '--max-time', '5', origin + '/api/health'], capture=True, timeout=6)
            if code == '200':
                return
        except OperationsError:
            pass
        time.sleep(2)
    raise OperationsError('Платформа не ответила HTTP 200 на /api/health.')


def python(tree, *args, env=None, capture=False, label=None):
    return run([tree / '.venv/bin/python', *args], cwd=tree, timeout=900,
               env=env, capture=capture, label=label)


def code_head(tree):
    return python(tree, '-c', HEAD_CODE, capture=True, label='Чтение ревизии Alembic из кода')


def db_head(layout):
    return python(layout.prod, '-c', DB_HEAD_CODE, env=layout.production_env(), capture=True,
                  label='Чтение ревизии Alembic из базы')


def verify_stand_api(layout, old, new):
    receipt = layout.stand_root / STAND_API_SHA
    # Older stand installations did not record the last successful API restart.
    # Require a receipt for API releases, even if INT is already on the new SHA.
    if receipt.is_file():
        deployed = receipt.read_text(encoding='utf-8').strip()
    elif not git(layout.dev, 'diff', '--name-only', old, new, '--', *API_PATHS):
        deployed = git(layout.stand, 'rev-parse', 'HEAD')
    else:
        deployed = ''
    if (not SHA.fullmatch(deployed)
            or git(layout.dev, 'diff', '--name-only', deployed, new, '--', *API_PATHS)
            or git(layout.stand, 'diff', '--name-only', new, '--', *API_PATHS)):
        raise OperationsError(f'API стенда не подтверждён для этого выпуска. '
                              f'Выполните scripts/stand-update.sh {new} --api-only.')


def ui_census(layout, log, old, new, candidate):
    verify_stand_api(layout, old, new)
    link = layout.stand_root / 'dist-current'
    baseline = linked_dist(link, layout.stand_root / 'dist-releases')
    original_link = link.readlink()
    marker = baseline / 'release-sha.txt'
    marked = marker.is_file()
    baseline_sha = resolve(layout.dev, marker.read_text(encoding='utf-8').strip()) if marked else old
    if baseline_sha == new:
        raise OperationsError('На стенде уже включена сборка выпуска. '
                              'Верните предыдущую сборку в dist-current для сравнения.')
    accounts = layout.stand_root / 'accounts.env'
    if not accounts.is_file():
        raise OperationsError('Не найден accounts.env dev-стенда для входа stand-head.')
    log.values['ui_census_baseline'] = baseline_sha
    log.write(f'Перепись DOM. Базовая сборка {baseline.name}, кандидат {new[:8]}.')
    loader = r"""
set +x
set -eu
accounts=$1
shift
set -a
. "$accounts" >/dev/null 2>&1
set +a
export CENSUS_LOGIN=stand-head CENSUS_PASSWORD="${STAND_HEAD_PASSWORD:?В accounts.env отсутствует пароль стенда}"
exec "$@"
"""
    # Chromium does not start with its profile and temp files under the release directory;
    # keep browser scratch in the system temp, and only the census JSON next to the release log.
    with TemporaryDirectory(prefix='ui-census-', dir=layout.releases) as scratch, \
            TemporaryDirectory(prefix='slimteam-ui-census-') as browser_tmp:
        work = Path(scratch)
        routing = work / 'baseline.ts'
        routing.write_text(git(layout.dev, 'show', f'{baseline_sha}:{SECTION_ROUTING}') + '\n', encoding='utf-8')
        before, after = work / 'before.json', work / 'after.json'
        scripts = Path(__file__).resolve().parent
        env = dict(layout.env, TMPDIR=browser_tmp, XDG_CACHE_HOME=browser_tmp, XDG_CONFIG_HOME=browser_tmp,
                   CENSUS_TOOLS=str(layout.dev / '.tools'),
                   CENSUS_NODE_MODULES=str(layout.builder / 'node_modules'))
        env.pop('CH', None)
        env.pop('PW', None)
        command = ['bash', '--noprofile', '--norc', '-c', loader, 'ui-census', accounts,
                   'node', scripts / 'ui-census.cjs', '--origin', STAND_ORIGIN]
        baseline_args = ['--expect-sha', baseline_sha] if marked else []

        def interrupted(_signum, _frame):
            raise KeyboardInterrupt('Перепись интерфейса прервана.')

        previous = signal.signal(signal.SIGTERM, interrupted)
        try:
            run([*command, '--output', before, '--routing', routing, *baseline_args],
                cwd=layout.dev, env=env, timeout=900, label='Перепись прежней сборки', output=log.output)
            try:
                replace_link(link, candidate.resolve())
                run([*command, '--output', after, '--routing', layout.dev / SECTION_ROUTING,
                     '--baseline', before, '--expect-sha', new],
                    cwd=layout.dev, env=env, timeout=900, label='Перепись новой сборки', output=log.output)
                run([sys.executable, scripts / 'ui-census-compare.py', before, after],
                    timeout=30, label='Сравнение интерфейса', output=log.output)
            finally:
                replace_link(link, original_link)
                log.write('Прежняя сборка стенда восстановлена.')
        finally:
            signal.signal(signal.SIGTERM, previous)


def release(layout, args):
    new = resolve(layout.dev, args.sha)
    old = git(layout.prod, 'rev-parse', 'HEAD')
    if new == old:
        raise OperationsError('Этот коммит уже развёрнут.')
    require_ancestor(layout.dev, old, new)
    for tree in layout.merge:
        require_ancestor(tree, git(tree, 'rev-parse', 'HEAD'), new)
        tracked_changes(tree, new)
    tracked_changes(layout.prod, new)
    resources(layout.dev, layout.prod, layout.dist)
    link = layout.dist / 'current'
    old_dist = linked_dist(link, layout.dist)
    target = layout.dist / new[:8]
    migrations = revisions(layout.dev, old, new)
    print('Миграции: ' + (', '.join(migrations) if migrations else 'нет'))
    health_step, smoke_step = 'Ожидание здоровья', 'Смоук'
    steps = (
        'Локальный бэкап с проверкой', 'Offsite с проверкой', 'Fast-forward двух рабочих деревьев',
        'Сборка', 'Перепись интерфейса на стенде', 'Переключение кода и dist',
        'Миграция' if migrations else 'Проверка ревизии без миграции',
        'Перезапуск пяти юнитов', health_step, smoke_step, 'Прогрев снимков (до 5 минут)',
    )
    if args.dry_run:
        print(f'Пробный выпуск {old} → {new}\n' + '\n'.join(steps))
        if args.skip_ui_census:
            print(f'Запрошен пропуск переписи интерфейса. Причина: {args.skip_ui_census}')
        print('Юниты: ' + ', '.join(UNITS))
        print(f'Откат: scripts/rollback.sh {old}')
        return
    log = ReleaseLog(layout.releases, {'action': 'release', 'old_sha': old, 'new_sha': new,
        'migrations': migrations, 'backup': None, 'old_dist': str(old_dist), 'new_dist': str(target),
        'rollback': f'scripts/rollback.sh {old}'})

    def advance():
        for tree in layout.merge:
            require_ancestor(tree, git(tree, 'rev-parse', 'HEAD'), new)
            run(['git', 'merge', '--ff-only', new], cwd=tree, label='git merge', output=log.output)
            if git(tree, 'rev-parse', 'HEAD') != new:
                raise OperationsError(f'{tree.name}: HEAD отличается от целевого SHA после merge.')
            log.write(f'{tree.name} теперь на {new}.')

    def publish():
        log.values['old_head'] = code_head(layout.prod)
        if log.values['old_head'] != db_head(layout):
            raise OperationsError('Ревизия базы отличается от кода текущего выпуска.')
        desired = code_head(layout.dev)
        if (desired != log.values['old_head']) != bool(migrations):
            raise OperationsError('Список новых файлов расходится с изменением ревизии Alembic.')
        log.values['new_head'] = desired
        log.checkpoint('switching')
        switch(layout.prod, new, link, target)

    def census():
        if args.skip_ui_census:
            log.values['ui_census_skip_reason'] = args.skip_ui_census
            log.write(f'Перепись интерфейса пропущена. Причина: {args.skip_ui_census}')
            log.checkpoint('ui_census_skipped')
        else:
            ui_census(layout, log, old, new, target)

    def migrate():
        log.checkpoint('migrating' if migrations else 'switched')
        if migrations:
            python(layout.prod, '-m', 'apps.api.migrate', env=layout.production_env(), label='Миграция базы')
        if db_head(layout) != log.values['new_head']:
            raise OperationsError('База не дошла до целевой ревизии.')

    actions = (
        lambda: verified_backup(layout, log), lambda: verified_offsite(layout, log), advance,
        lambda: build(layout, build_tree(layout, new), target, new, output=log.output), census, publish, migrate,
        lambda: systemctl('restart', *UNITS), lambda: health(PROD_ORIGIN),
        lambda: run([layout.dev / 'scripts/smoke.sh'], env=layout.env, timeout=240, label='Смоук'),
        lambda: run([layout.dev / 'scripts/smoke.sh', '--warmup'], env=layout.env, timeout=305, label='Прогрев'),
    )
    result = 'failed'
    try:
        for name, action in zip(steps, actions, strict=True):
            log.step(name, action)
        log.write('Выпуск завершён.')
        result = 'ok'
    except (OperationsError, OSError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        log.write(f'Выпуск остановлен на шаге «{log.values["step"]}». {error}')
        log.write('Завершённые шаги: ' + (', '.join(log.values.get('completed', [])) or 'нет'))
        if log.values['step'] in (health_step, smoke_step) and not migrations:
            try:
                switch(layout.prod, old, link, old_dist)
                systemctl('restart', *UNITS)
                health(PROD_ORIGIN)
                log.write('Предыдущий выпуск восстановлен; /api/health вернул 200.')
                result = 'auto_rolled_back'
            except (OperationsError, OSError) as rollback_error:
                log.write(f'Автооткат остановлен. {rollback_error}')
        log.write(f'Команда отката после переключения: {log.values["rollback"]} (сначала --dry-run).')
        if migrations:
            log.write('Откат выполняет downgrade кодом выпущенного коммита до смены checkout.')
        raise OperationsError('Выпуск завершился с ошибкой. Журнал ' + str(log.human)) from None
    finally:
        log.checkpoint(result)


def release_record(layout, old, current, current_dist):
    journal = layout.releases / 'releases.jsonl'
    if journal.is_file():
        for line in reversed(journal.read_text(encoding='utf-8').splitlines()):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if (row.get('action') == 'release' and row.get('old_sha') == old and row.get('old_head')
                    and row.get('result') != 'auto_rolled_back'
                    and (row.get('new_sha') == current or
                         (current == old and str(current_dist) == row.get('new_dist')))):
                return row
    raise OperationsError('Журнал не содержит перехода от указанного SHA к текущему выпуску.')


def rollback(layout, args):
    current = git(layout.prod, 'rev-parse', 'HEAD')
    old = resolve(layout.prod, args.sha)
    link = layout.dist / 'current'
    current_dist = linked_dist(link, layout.dist)
    row = release_record(layout, old, current, current_dist)
    target = Path(row['old_dist'])
    if target.parent.resolve() != layout.dist.resolve() or not (target / 'index.html').is_file():
        raise OperationsError('Предыдущая сборка из журнала недоступна.')
    tracked_changes(layout.prod, old)
    print(f'Откат {current} → {old}. Сборка {target}.')
    print('Downgrade до ' + row['old_head'] + ' при изменении ревизии базы.')
    print('Переключение checkout и симлинка, перезапуск ' + ', '.join(UNITS) + ', ожидание здоровья.')
    if args.dry_run:
        return
    log = ReleaseLog(layout.releases, {'action': 'rollback', 'old_sha': current, 'new_sha': old,
                                     'migrations': row['migrations'], 'backup': row['backup'], 'rollback': None})

    def downgrade():
        if db_head(layout) == row['old_head']:
            return
        if not row['migrations'] or current != row['new_sha']:
            raise OperationsError('Ревизия базы не соответствует журналу, нужен ручной откат.')
        python(layout.prod, '-m', 'alembic', 'downgrade', row['old_head'],
               env=layout.production_env(), label='Downgrade базы')
        if db_head(layout) != row['old_head']:
            raise OperationsError('База не вернулась к прежней ревизии.')

    result = 'failed'
    try:
        log.step('Возврат ревизии базы', downgrade)
        log.step('Возврат checkout и сборки', lambda: switch(layout.prod, old, link, target))
        log.step('Перезапуск юнитов', lambda: systemctl('restart', *UNITS))
        log.step('Ожидание здоровья', lambda: health(PROD_ORIGIN))
        result = 'ok'
    except (OperationsError, OSError, KeyboardInterrupt) as error:
        log.write(f'Откат остановлен на шаге «{log.values["step"]}». {error}')
        log.write('Завершённые шаги: ' + (', '.join(log.values.get('completed', [])) or 'нет'))
        raise OperationsError('Проверьте журнал ' + str(log.human)) from None
    finally:
        log.checkpoint(result)


def stand_update(layout, args):
    new = resolve(layout.stand, args.sha)
    current = git(layout.stand, 'rev-parse', 'HEAD')
    tracked_changes(layout.stand, new)
    releases = layout.stand_root / 'dist-releases'
    link = layout.stand_root / 'dist-current'
    old_dist = linked_dist(link, releases)
    target = releases / new[:8]
    resources(layout.stand, releases)
    frontend = 'Сборка и переключение dist-current.' if not args.api_only else 'Сохранение dist-current.'
    print(f'Стенд {current} → {new}. Checkout, миграция стенда, перезапуск API и снимков, health. {frontend}')
    if args.dry_run:
        return
    step = 'checkout'
    receipt = layout.stand_root / STAND_API_SHA
    try:
        receipt.write_text('pending\n', encoding='utf-8')
        checkout(layout.stand, new)
        if not args.api_only:
            step = 'сборка'
            build(layout, layout.stand, target, new)
        step = 'миграция'
        guard = r"""
set +x
set -eu
set -a
. "$1"
set +a
unset PGHOST PGHOSTADDR PGPORT PGDATABASE PGSERVICE PGSERVICEFILE
"$2" -c "$3" "$4"
exec "$2" -m apps.api.migrate
"""
        run(['bash', '-c', guard, 'stand-migrate', layout.stand_root / 'stand.env',
             layout.stand / '.venv/bin/python', STAND_CHECK, layout.stand_root / 'socket'],
            cwd=layout.stand, env=layout.env, timeout=900, label='Миграция базы стенда')
        if not args.api_only:
            step = 'переключение сборки'
            replace_link(link, target)
        step = 'перезапуск и health'
        systemctl('restart', 'slimteam-platform-stand', 'slimteam-platform-stand-snapshots')
        health(STAND_ORIGIN)
        receipt.write_text(new + '\n', encoding='utf-8')
    except (OperationsError, OSError, KeyboardInterrupt) as error:
        if step in ('checkout', 'сборка'):
            checkout(layout.stand, current)
        raise OperationsError(f'Обновление стенда остановлено. Шаг «{step}». {error} '
                              f'Предыдущий SHA {current}, сборка {old_dist}.') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('release', 'rollback', 'stand-update'):
        command = sub.add_parser(name)
        command.add_argument('sha')
        command.add_argument('--dry-run', action='store_true')
        if name == 'release':
            command.add_argument('--skip-ui-census', metavar='ПРИЧИНА',
                                 help='Пропустить перепись интерфейса с записью причины в журнал.')
        if name == 'stand-update':
            command.add_argument('--api-only', action='store_true', help='Обновить API, сохранив сборку стенда.')
    nightly_command = sub.add_parser('nightly-check')
    nightly_command.add_argument('--cleanup', action='store_true', help='Remove scratch after the service has stopped.')
    args = parser.parse_args()
    if args.command == 'release' and args.skip_ui_census is not None:
        args.skip_ui_census = args.skip_ui_census.strip()
        if not args.skip_ui_census or not args.skip_ui_census.isprintable():
            parser.error('Для --skip-ui-census укажите причину одной строкой.')
    os.umask(0o077)
    layout = Layout()
    try:
        if args.command == 'nightly-check':
            from scripts.platform_nightly import cleanup_nightly, nightly
            if args.cleanup:
                return cleanup_nightly(layout)
            return nightly(layout)
        with lock(layout.dev):
            {'release': release, 'rollback': rollback, 'stand-update': stand_update}[args.command](layout, args)
        return 0
    except (OperationsError, OSError, KeyboardInterrupt) as error:
        print(f'Операция остановлена. {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
