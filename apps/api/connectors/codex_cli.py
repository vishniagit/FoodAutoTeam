"""Headless Codex CLI as a text model for the system assistant.

Runs ``codex exec`` with the server user's ChatGPT sign-in: read-only sandbox,
no session files, no user config or exec rules, an empty working directory on
disk (not the shared tmpfs /tmp). The prompt goes through stdin; the answer is
the last agent message. No retry: a timed-out run may still have consumed quota.
"""
import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

from .http import ConnectorError, TransientError

ROOT = Path(__file__).resolve().parents[3]
_slots = asyncio.Semaphore(2)


def binary():
    configured = os.getenv('ASSISTANT_CODEX_BIN', '').strip()
    candidates = [configured] if configured else [shutil.which('codex') or '', str(Path.home() / '.local/bin/codex'),
        str(Path.home() / '.codex/packages/standalone/current/codex')]
    return next((path for path in candidates if path and os.access(path, os.X_OK)), None)


def workspace():
    root = Path(os.getenv('ASSISTANT_CODEX_TMPDIR', str(ROOT / 'output/codex-assistant/.tmp')))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return tempfile.TemporaryDirectory(prefix='assistant-', dir=root)


def parse(stdout):
    """(last agent message, usage) from the JSONL event stream."""
    text, usage, failure = '', {}, ''
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get('type')
        if kind == 'item.completed' and (event.get('item') or {}).get('type') == 'agent_message':
            text = event['item'].get('text') or text
        elif kind == 'turn.completed':
            usage = event.get('usage') or {}
        elif kind in ('error', 'turn.failed'):
            failure = str(event.get('message') or event.get('error') or '')[:300]
    return text.strip(), usage, failure


async def complete(prompt, *, timeout=150.0, model=None):
    path = binary()
    if path is None:
        raise ConnectorError('codex_missing')
    async with _slots:
        with workspace() as workdir:
            command = [path, 'exec', '--json', '--skip-git-repo-check', '--ephemeral', '--ignore-user-config', '--ignore-rules',
                       '-s', 'read-only', '-c', 'model_reasoning_effort="low"', '-C', workdir,
                       *(['-m', model] if model else []), '-']
            process = await asyncio.create_subprocess_exec(*command, cwd=workdir, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env={**os.environ, 'TMPDIR': workdir})
            try:
                stdout, _ = await asyncio.wait_for(process.communicate(prompt.encode()), timeout)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise TransientError('codex_timeout') from None
    text, usage, failure = parse(stdout.decode(errors='replace'))
    if not text:
        raise ConnectorError('codex_failed' if failure or process.returncode else 'codex_empty')
    return text, usage
