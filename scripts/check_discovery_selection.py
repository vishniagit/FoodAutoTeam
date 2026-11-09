"""Run isolated research checks and stop only their explicitly tagged processes."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/discovery-selection'
NODE = ROOT / '.tools/node/bin/node'


def owned():
    result = []
    for path in Path('/proc').iterdir():
        if not path.name.isdigit() or int(path.name) == os.getpid(): continue
        try:
            values = dict(part.split(b'=', 1) for part in (path / 'environ').read_bytes().split(b'\0') if b'=' in part)
            command = (path / 'cmdline').read_bytes()
            dist = values.get(b'NEXT_DIST_DIR', b'')
            database = values.get(b'DATABASE_URL', b'')
            preview_db = database.startswith(('sqlite:///' + str(OUT / 'runtime') + '/preview-').encode())
            matching = dist in (b'.next-discovery-selection', b'.next-discovery-selection-build')
            web_check = b'vitest' in command and b'artifacts/discovery-selection/web-tests.json' in command
            backend_check = b'pytest' in command and any(tag in command for tag in (
                b'artifacts/discovery-selection-verified-backend', b'artifacts/discovery-selection-final-proof'))
            if (matching and (b'node' in command or b'next' in command)) or (preview_db and b'uvicorn' in command) or web_check or backend_check:
                result.append(int(path.name))
        except (OSError, ValueError): pass
    return result


def cleanup():
    ids = set()
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        current = set(owned())
        if not current: break
        for pid in current - ids:
            try: os.kill(pid, signal.SIGTERM)
            except ProcessLookupError: pass
        ids |= current
        time.sleep(.1)
    for pid in owned():
        try: os.kill(pid, signal.SIGKILL)
        except ProcessLookupError: pass
    return sorted(ids)


def run(phase):
    cleanup()
    env = dict(os.environ, PATH=str(NODE.parent) + os.pathsep + os.environ.get('PATH', ''), NEXT_TELEMETRY_DISABLED='1')
    if phase == 'build':
        env['NEXT_DIST_DIR'] = '.next-discovery-selection-build'
        command = [NODE, ROOT / 'apps/web/node_modules/next/dist/bin/next', 'build']
        cwd = ROOT / 'apps/web'
    elif phase == 'web':
        command = [NODE, ROOT / 'apps/web/node_modules/vitest/vitest.mjs', 'run', '--maxWorkers=2', '--reporter=json', '--outputFile=' + str(OUT / 'web-tests.json')]
        cwd = ROOT / 'apps/web'
    else:
        command = [NODE, ROOT / 'tools/browser-smoke/node_modules/@playwright/test/cli.js', 'test', '--config', 'discovery-selection.config.mjs', '--max-failures=1']
        cwd = ROOT / 'tools/browser-smoke'
    with (OUT / (phase + '.log')).open('w') as log:
        child = subprocess.Popen([str(x) for x in command], cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = child.wait(timeout=900)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGTERM); child.wait(timeout=10); code = 124
        finally: cleanup()
    print(json.dumps({'phase': phase, 'exit': code, 'remaining_owned': owned(), 'log': str(OUT / (phase + '.log'))}), flush=True)
    return code


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['cleanup', 'status', 'build', 'browser', 'web'])
    phase = parser.parse_args().phase
    OUT.mkdir(parents=True, exist_ok=True)
    if phase in ('build', 'browser', 'web'): raise SystemExit(run(phase))
    stopped = cleanup() if phase == 'cleanup' else []
    ports = []
    for port in (8883, 3113):
        with socket.socket() as probe:
            probe.settimeout(.2)
            if probe.connect_ex(('127.0.0.1', port)) == 0: ports.append(port)
    print(json.dumps({'stopped': stopped, 'remaining_owned': owned(), 'listening_test_ports': ports}))
