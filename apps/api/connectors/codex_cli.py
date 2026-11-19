"""Headless Codex CLI as a text model for the system assistant.

Runs ``codex exec`` with the server user's ChatGPT sign-in: read-only sandbox,
no session files, no user config or exec rules, an empty working directory on
disk (not the shared tmpfs /tmp). The prompt goes through stdin; the answer is
the last agent message. No retry: a timed-out run may still have consumed quota.
"""
import asyncio
import contextlib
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
    text, usage, failure, _ = events(stdout)
    return text, usage, failure


def events(stdout):
    """parse() plus the pages the web_search tool actually returned (url, title)."""
    text, usage, failure, found = '', {}, '', []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get('type')
        item = event.get('item') or {}
        if kind == 'item.completed' and item.get('type') == 'agent_message':
            text = item.get('text') or text
        elif kind == 'item.completed' and item.get('type') == 'web_search':
            found += [{'url': str(r.get('url') or ''), 'title': str(r.get('title') or '')} for r in item.get('results') or [] if isinstance(r, dict)]
        elif kind == 'turn.completed':
            usage = event.get('usage') or {}
        elif kind in ('error', 'turn.failed'):
            failure = str(event.get('message') or event.get('error') or '')[:300]
    return text.strip(), usage, failure, found


async def run(prompt, *, timeout=150.0, model=None, search=False, limited=True, effort='low', web_only=False):
    """(text, usage, pages found by web search). search=True enables Codex live web search.
    limited=False skips the shared two-slot limit, which belongs to the API/runner event loop;
    callers on their own loop (one discovery run at a time) pass it. Web-only runs
    disable command execution and delegation for untrusted source material."""
    if effort not in ('low', 'medium', 'high'): effort = 'low'
    path = binary()
    if path is None:
        raise ConnectorError('codex_missing')
    async with (_slots if limited else contextlib.nullcontext()):
        with workspace() as workdir:
            command = [path, *(['--search'] if search else []), 'exec', '--json', '--skip-git-repo-check', '--ephemeral', '--ignore-user-config', '--ignore-rules',
                       '-s', 'read-only',
                       *(['-c', 'features.shell_tool=false', '-c', 'features.unified_exec=false',
                          '-c', 'features.multi_agent=false'] if web_only else []),
                       *(['-c', 'web_search="disabled"'] if web_only and not search else []),
                       '-c', f'model_reasoning_effort="{effort}"', '-C', workdir,
                       *(['-m', model] if model else []), '-']
            process = await asyncio.create_subprocess_exec(*command, cwd=workdir, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env={**os.environ, 'TMPDIR': workdir})
            try:
                stdout, _ = await asyncio.wait_for(process.communicate(prompt.encode()), timeout)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise TransientError('codex_timeout') from None
            except asyncio.CancelledError:
                # The caller's own timeout: do not leave Codex running without a reader.
                process.kill()
                await process.wait()
                raise
    text, usage, failure, found = events(stdout.decode(errors='replace'))
    if not text:
        raise ConnectorError('codex_failed' if failure or process.returncode else 'codex_empty')
    return text, usage, found


async def complete(prompt, *, timeout=150.0, model=None):
    text, usage, _ = await run(prompt, timeout=timeout, model=model)
    return text, usage
