"""Build and run local P13c browser checks; always reap our child processes."""
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tests.platform_autopilot_browser_fixture import stand_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('fixture', 'stand'), required=True)
    parser.add_argument('--host', choices=('127.0.0.1', '127.0.0.2'), default='127.0.0.1')
    args = parser.parse_args()
    config = stand_environment()
    from sqlalchemy.engine import make_url
    assert make_url(config['DATABASE_URL']).database == 'slimteam_stand'
    assert config.get('AUTOPILOT_LIVE_WRITES', 'false').lower() != 'true'
    assert not config.get('AUTOPILOT_LIVE_KINDS', '')
    for port in (13118, 13119):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((args.host, port))
    temporary = Path(tempfile.mkdtemp(prefix='codex-P13c-browser-'))
    node = str(ROOT/'.tools/node/bin/node')
    origin = f'http://{args.host}:13118'
    shared = {**os.environ, 'PATH': str(ROOT/'.tools/node/bin')+':'+os.environ['PATH'],
        'PYTHONDONTWRITEBYTECODE': '1', 'TMPDIR': str(temporary),
        'P13C_BROWSER_MODE': args.mode, 'P13C_BIND_HOST': args.host,
        'P13C_BROWSER_DATABASE': str(temporary/'browser.db'),
        'P13C_OUTPUT_DIR': str(temporary/'results'),
        'P4_API_ORIGIN': f'http://{args.host}:13119',
        'P4_CACHE_DIR': str(temporary/'vite'), 'P2_DIST_DIR': str(temporary/'dist'),
        'FONTCONFIG_FILE': str(ROOT/'.tools/browser-libs/fonts.conf'),
        'LD_LIBRARY_PATH': ':'.join(str(ROOT/path) for path in (
            '.tools/browser-libs/root/usr/lib/x86_64-linux-gnu',
            '.tools/browser-libs/root/lib/x86_64-linux-gnu',
            '.tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu'))}
    api_env = {**shared, **config, 'WEB_ORIGIN': origin, 'AUTO_MIGRATE': 'false',
        'PLATFORM_MODE': 'true', 'TELEGRAM_REPORT_MENU_ENABLED': 'false'}
    processes = []
    handles = []
    try:
        def launch(command, *, cwd, env, name):
            log = (temporary/(name+'.log')).open('w')
            handles.append(log)
            process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=log)
            processes.append(process)
            return process
        # Only this new app is built; the legacy apps/web build is never invoked.
        built = launch([node, 'node_modules/vite/bin/vite.js', 'build'], cwd=ROOT/'apps/platform', env=shared, name='build')
        if built.wait() != 0:
            raise RuntimeError('P13c build failed')
        target = 'tests.platform_autopilot_browser_fixture:create_app' if args.mode == 'fixture' else 'apps.api.main:app'
        launch([sys.executable, '-m', 'uvicorn', target, *(['--factory'] if args.mode == 'fixture' else []),
            '--host', args.host, '--port', '13119', '--log-level', 'warning', '--no-access-log'], cwd=ROOT, env=api_env, name='api')
        launch([node, 'node_modules/vite/bin/vite.js', 'preview', '--host', args.host, '--port', '13118', '--strictPort'],
            cwd=ROOT/'apps/platform', env=shared, name='vite')
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for address in [f'http://{args.host}:13119/openapi.json', origin+'/']:
            for _ in range(200):
                try:
                    with opener.open(address, timeout=1) as response:
                        if response.status == 200: break
                except Exception:
                    time.sleep(.1)
            else:
                raise RuntimeError('P13c local server did not start')
        result = subprocess.run([node, 'node_modules/@playwright/test/cli.js', 'test', '--config', 'playwright.p13c.config.ts'],
            cwd=ROOT/'apps/platform', env=shared)
        return result.returncode
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
        for handle in handles: handle.close()
        shutil.rmtree(temporary)


if __name__ == '__main__':
    raise SystemExit(main())
