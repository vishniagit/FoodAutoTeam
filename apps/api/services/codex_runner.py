"""Runs a saved Codex design request headlessly: `codex exec` draws, the result is saved as projects."""
import base64
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import UUID, uuid4

from . import codex_design

ROOT = Path(__file__).resolve().parents[3]


def enabled():
    return os.getenv('PACKAGING_CODEX_AUTORUN', 'false') == 'true' and binary() is not None


def binary():
    configured = os.getenv('PACKAGING_CODEX_BIN', '').strip()
    candidates = [configured] if configured else [shutil.which('codex') or '',
        str(Path.home() / '.codex/packages/standalone/current/codex')]
    return next((path for path in candidates if path and os.access(path, os.X_OK)), None)


def run_path(tenant, request_id):
    return codex_design.directory(tenant) / (str(UUID(str(request_id))) + '.run')


def read_run(tenant, request_id):
    try:
        value = json.loads(run_path(tenant, request_id).read_text())
    except (FileNotFoundError, ValueError, UnicodeError):
        return None
    return value if isinstance(value, dict) else None


def write_run(tenant, request_id, value):
    path = run_path(tenant, request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / ('.' + str(uuid4()) + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, path)


def alive(pid):
    try:
        os.kill(pid, 0)
    except (OSError, TypeError):
        return False
    return True


def state(tenant, request_id):
    """Public run state: None, queued, running, failed or done; a dead worker counts as failed."""
    value = read_run(tenant, request_id)
    if not value:
        return None
    if value.get('state') in ('queued', 'running') and not alive(value.get('pid')):
        return {'state': 'failed', 'error': 'Генерация прервалась. Запустите её снова.', 'started_at': value.get('started_at')}
    return {key: value.get(key) for key in ('state', 'error', 'started_at', 'finished_at')}


def start(tenant, request_id, user):
    current = state(tenant, request_id)
    if current and current['state'] in ('queued', 'running', 'done'):
        return current
    log = (codex_design.directory(tenant) / (str(UUID(str(request_id))) + '.log')).open('w')
    process = subprocess.Popen([sys.executable, '-m', 'apps.api.services.codex_runner', tenant, str(request_id)],
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    log.close()
    # Reap the child when it exits; it keeps running in its own session across API reloads.
    threading.Thread(target=process.wait, daemon=True).start()
    write_run(tenant, request_id, {'state': 'queued', 'pid': process.pid, 'started_at': time.time(), 'error': None,
        'user': {key: user[key] for key in ('id', 'roles', 'tenant_id', 'demo') if key in user}})
    return state(tenant, request_id)


def instructions(prompt, variants, references):
    count = 'одно изображение' if variants == 1 else f'ровно {variants} разных изображения, каждое отдельным вызовом'
    text = (f'Сгенерируй {count} встроенным инструментом генерации изображений. '
            'Формат каждого — вертикальный 2:3 (1024 × 1536). '
            'Не запускай команды, не читай и не изменяй файлы, ничего не спрашивай — только сгенерируй изображения. ')
    if references:
        text += 'Приложенные изображения — референсы: первое основное, остальные дополнительные. '
    if variants > 1:
        text += 'Варианты должны заметно отличаться композицией. '
    return text + '\n\nЗадание:\n' + prompt


def generate(value, references, workdir):
    """Returns PNG bytes of the images Codex generated for this request."""
    variants = value['input'].get('variants', 1)
    files = []
    for index, data in enumerate(references):
        path = Path(workdir) / f'reference-{index + 1}.png'
        path.write_bytes(data)
        files.append('--image=' + str(path))
    command = [binary(), 'exec', '--json', '--skip-git-repo-check', '--ephemeral', '-s', 'read-only',
               '-C', str(workdir), *files, '-']
    try:
        result = subprocess.run(command, input=instructions(value['prompt'], variants, references),
            capture_output=True, text=True, timeout=360 + 180 * variants, cwd=workdir,
            env={**os.environ, 'TMPDIR': str(workdir)})
    except subprocess.TimeoutExpired:
        raise RuntimeError('Codex не успел создать изображения за отведённое время.') from None
    thread, failure = None, ''
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('type') == 'thread.started':
            thread = event.get('thread_id')
        elif event.get('type') in ('error', 'turn.failed'):
            failure = str(event.get('message') or event.get('error') or '')[:300]
    if not thread:
        raise RuntimeError('Codex не запустился: ' + (failure or result.stderr.strip()[-300:] or 'нет ответа'))
    folder = Path(os.getenv('CODEX_HOME', str(Path.home() / '.codex'))) / 'generated_images' / thread
    images = sorted(folder.glob('*.png'), key=lambda path: path.stat().st_mtime) if folder.is_dir() else []
    if len(images) < variants:
        raise RuntimeError(f'Codex создал {len(images)} из {variants} изображений' + (': ' + failure if failure else '.'))
    return [path.read_bytes() for path in images[-variants:]]


def temporary_workspace():
    # Image workers and their child processes must not depend on a shared /tmp quota.
    root = Path(os.getenv('PACKAGING_CODEX_TMPDIR', str(ROOT / 'output/codex-design/.tmp')))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return tempfile.TemporaryDirectory(prefix='codex-design-', dir=root)


def main(tenant, request_id):
    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from ..domains.packaging_ai import GenerationInput, launch_prefix, save_generated, saved, prepare, codex_request_allowed
    from ..security import enabled_actor
    from .report_summary import fresh_user
    from . import ai_global, packaging_ai as provider
    run = read_run(tenant, request_id) or {}
    user = run.get('user')
    lock = codex_design.directory(tenant).parent / '.codex-runner.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open('w') as handle:
        # One headless Codex at a time; later requests wait in the queue.
        fcntl.flock(handle, fcntl.LOCK_EX)
        write_run(tenant, request_id, {**run, 'state': 'running', 'pid': os.getpid()})
        try:
            value = codex_design.read(tenant, request_id)
            body = GenerationInput(**value['input'])
            url = os.getenv('DATABASE_URL', 'sqlite:///./slimteam.db')
            engine = create_engine(url, connect_args={'check_same_thread': False} if url.startswith('sqlite') else {})
            with Session(engine) as db:
                user = fresh_user(db, user) if value.get('platform_editor') is True else enabled_actor(db, user)
                codex_request_allowed(user, value)
                ai_global.require_enabled(db, tenant)
                if saved(db, tenant, launch_prefix(body)):
                    write_run(tenant, request_id, {**run, 'state': 'done', 'pid': os.getpid(), 'finished_at': time.time()})
                    return
                _, assets, _, _ = prepare(db, user, body)
                references = [bytes(asset.data) for asset in assets]
                db.rollback()
            with temporary_workspace() as workdir:
                images = generate(value, references, workdir)
            pngs = [provider.normalize(base64.b64encode(data).decode()) for data in images]
            with Session(engine) as db:
                user = fresh_user(db, user) if value.get('platform_editor') is True else enabled_actor(db, user)
                codex_request_allowed(user, value)
                save_generated(db, user, body, pngs, engine='Codex · запуск из интерфейса')
            engine.dispose()
            write_run(tenant, request_id, {**run, 'state': 'done', 'pid': os.getpid(), 'finished_at': time.time(), 'error': None})
        except HTTPException as error:
            write_run(tenant, request_id, {**run, 'state': 'failed', 'pid': os.getpid(), 'finished_at': time.time(), 'error': str(error.detail)})
        except Exception as error:  # noqa: BLE001 - every failure must reach the page
            message = str(error) if isinstance(error, RuntimeError) else 'Не удалось сохранить изображения Codex.'
            write_run(tenant, request_id, {**run, 'state': 'failed', 'pid': os.getpid(), 'finished_at': time.time(), 'error': message})
            raise


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
