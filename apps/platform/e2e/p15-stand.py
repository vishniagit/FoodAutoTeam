"""Start only P15 child servers; cleanup processes and all temporary files."""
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
    parser.add_argument('--mode', choices=['fixture', 'stand'], required=True)
    args = parser.parse_args()
    config = stand_environment()
    from sqlalchemy.engine import make_url
    assert make_url(config['DATABASE_URL']).database == 'slimteam_stand'
    for port in (13114, 13115):
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
    temporary = Path(tempfile.mkdtemp(prefix='codex-P15-browser-'))
    from reportlab.pdfgen.canvas import Canvas
    quality = temporary/'quality.pdf'
    canvas = Canvas(str(quality)); canvas.drawString(20, 20, 'P15 quality document'); canvas.save()
    shared = {**os.environ, 'PATH': str(ROOT/'.tools/node/bin')+':'+os.environ['PATH'], 'TMPDIR': str(temporary),
        'PYTHONDONTWRITEBYTECODE': '1', 'P4_CACHE_DIR': str(temporary/'vite'), 'P2_DIST_DIR': str(temporary/'dist'),
        'P4_API_ORIGIN': 'http://127.0.0.1:13115', 'P15_OUTPUT_DIR': str(temporary/'results'), 'P15_BROWSER_MODE': args.mode,
        'P15_BROWSER_DATABASE': str(temporary/'browser.db'), 'P15_QUALITY_PDF': str(quality), 'FONTCONFIG_FILE': str(ROOT/'.tools/browser-libs/fonts.conf'),
        'LD_LIBRARY_PATH': ':'.join(str(ROOT/path) for path in ('.tools/browser-libs/root/usr/lib/x86_64-linux-gnu', '.tools/browser-libs/root/lib/x86_64-linux-gnu', '.tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu'))}
    api_env = {**shared, **config, 'WEB_ORIGIN': 'http://127.0.0.1:13114', 'PLATFORM_MODE': 'true', 'AUTO_MIGRATE': 'false',
        'AUTOPILOT_LIVE_WRITES': 'false', 'AUTOPILOT_LIVE_KINDS': '', 'TELEGRAM_REPORT_MENU_ENABLED': 'false'}
    if args.mode == 'stand':
        api_env['PGOPTIONS'] = '-c lock_timeout=5000 -c statement_timeout=30000'
    processes = []; handles = []
    node = str(ROOT/'.tools/node/bin/node')
    try:
        def launch(command, name, cwd, env):
            handle = (temporary/(name+'.log')).open('w'); handles.append(handle)
            process = subprocess.Popen(command, cwd=cwd, env=env, stdout=handle, stderr=handle); processes.append(process)
            return process
        build = launch([node, 'node_modules/vite/bin/vite.js', 'build'], 'build', ROOT/'apps/platform', shared)
        if build.wait() != 0: raise RuntimeError('P15 build failed')
        target = 'tests.platform_catalog_browser_fixture:create_app' if args.mode == 'fixture' else 'apps.api.main:app'
        launch([sys.executable, '-m', 'uvicorn', target, *(['--factory'] if args.mode == 'fixture' else []), '--host', '127.0.0.1', '--port', '13115', '--log-level', 'warning', '--no-access-log'], 'api', ROOT, api_env)
        launch([node, 'node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', '13114', '--strictPort'], 'vite', ROOT/'apps/platform', shared)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for address in ['http://127.0.0.1:13115/openapi.json', 'http://127.0.0.1:13114/']:
            for _ in range(300):
                try:
                    with opener.open(address, timeout=1) as response:
                        if response.status == 200: break
                except Exception: time.sleep(.1)
            else: raise RuntimeError('P15 local server failed to start')
        result = subprocess.run([node, 'node_modules/@playwright/test/cli.js', 'test', '--config', 'playwright.p15.config.ts'], cwd=ROOT/'apps/platform', env=shared)
        workbook = temporary/'results/catalog.xlsx'
        if result.returncode == 0 and workbook.exists():
            import json
            from decimal import Decimal
            import sqlite3
            from openpyxl import load_workbook
            book = load_workbook(workbook); sheet = book['Товары']; headers = [c.value for c in sheet[1]]
            rows = list(sheet.iter_rows(min_row=2, values_only=True))
            with sqlite3.connect(shared['P15_BROWSER_DATABASE']) as db:
                source = dict(db.execute('SELECT id, price FROM skus').fetchall())
            total = Decimal(0)
            for row in rows:
                value = Decimal(str(row[headers.index('Цена')]))
                assert value == Decimal(str(source[row[headers.index('ID платформы')]]))
                total += value
            evidence = {'opened_by': 'openpyxl', 'rows': len(rows), 'catalog_price_sum': str(total), 'every_price_matches_source': True, 'has_conditions': 'Условия выгрузки' in book.sheetnames}
            (ROOT/'docs/platform/reports/P15-evidence/export.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+'\n')
        return result.returncode
    except Exception:
        for log in temporary.glob('*.log'):
            # Server logs contain no access log or credentials.
            print(log.name, log.read_text()[-5000:])
        raise
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=8)
                except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=3)
        for handle in handles: handle.close()
        shutil.rmtree(temporary)


if __name__ == '__main__': raise SystemExit(main())
