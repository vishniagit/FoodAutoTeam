"""Build a dedicated P&L candidate. Does not publish or touch any running service."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'artifacts/pnl-c1-c6-20261108'


def excluded(directory, names):
    return [name for name in names if name in {'node_modules', '__pycache__', '.pytest_cache'}
            or name.startswith(('.next', '.env')) or name.endswith(('.pyc', '.tsbuildinfo', '.db', '.dump'))]


def main():
    candidate = ROOT / '.tools/public-demo' / ('candidate-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-pnl-c1-c6')
    candidate.mkdir()
    for name in ('apps', 'packages'):
        shutil.copytree(ROOT / name, candidate / name, ignore=excluded)
    for name in ('package.json', 'pnpm-lock.yaml', 'pnpm-workspace.yaml', 'tsconfig.json'):
        if (ROOT / name).is_file(): shutil.copy2(ROOT / name, candidate / name)
    (candidate / 'node_modules').symlink_to(ROOT / 'node_modules', target_is_directory=True)
    (candidate / 'apps/web/node_modules').symlink_to(ROOT / 'apps/web/node_modules', target_is_directory=True)
    source_hashes = {}
    for name in ('apps/api', 'apps/worker', 'apps/web', 'packages'):
        for path in (candidate / name).rglob('*'):
            relative = path.relative_to(candidate)
            if path.is_file() and 'node_modules' not in relative.parts:
                source_hashes[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    report = {'candidate': str(candidate.relative_to(ROOT)), 'source_hashes': source_hashes,
              'previous_build': (ROOT / '.tools/public-demo/release/apps/web/.next/BUILD_ID').read_text().strip()}
    (REPORT / 'candidate.json').write_text(json.dumps(report, indent=2))
    env = {**os.environ, 'API_URL': 'http://127.0.0.1:8766', 'NEXT_DIST_DIR': '.next', 'NEXT_TELEMETRY_DISABLED': '1'}
    with (REPORT / 'candidate-build.log').open('w') as output:
        result = subprocess.run([str(ROOT / '.tools/node/bin/node'), str(ROOT / 'apps/web/node_modules/next/dist/bin/next'), 'build', '--webpack'],
                                cwd=candidate / 'apps/web', env=env, stdout=output, stderr=subprocess.STDOUT)
    if result.returncode: raise SystemExit(result.returncode)
    web = candidate / 'apps/web'; bundle = web / '.next/standalone/apps/web'
    shutil.copytree(web / 'public', bundle / 'public', dirs_exist_ok=True)
    shutil.copytree(web / '.next/static', bundle / '.next/static', dirs_exist_ok=True)
    report.update(build=(web / '.next/BUILD_ID').read_text().strip(), build_passed=True)
    (REPORT / 'candidate.json').write_text(json.dumps(report, indent=2))
    print(json.dumps({key: report[key] for key in ('candidate', 'build', 'build_passed')}))


if __name__ == '__main__': main()
