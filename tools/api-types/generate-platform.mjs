import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = fileURLToPath(new URL('../../', import.meta.url));
const temporary = mkdtempSync(path.join(tmpdir(), 'codex-P2-openapi-'));
const schema = path.join(temporary, 'openapi.json');
function run(command, args) {
  const result = spawnSync(command, args, { cwd: root, stdio: 'inherit' });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} exited with status ${result.status}`);
}
try {
  run(process.env.PYTHON || path.join(root, '.venv/bin/python'), ['scripts/export_openapi.py', '--output', path.join(root, 'packages/shared-types/openapi.json')]);
  run(process.env.PYTHON || path.join(root, '.venv/bin/python'), ['scripts/export_openapi.py', '--platform', '--output', schema]);
  run(process.execPath, [fileURLToPath(new URL('./node_modules/openapi-typescript/bin/cli.js', import.meta.url)), schema,
    '-o', path.join(root, 'apps/platform/src/api/schema.d.ts')]);
} finally {
  rmSync(temporary, { recursive: true, force: true });
}
