#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
SA_ROOT=$PWD
SA_DIST=$(realpath "${1:?Pass the disposable platform build directory}")
case "$SA_DIST" in
  /tmp/codex-SA-*) ;;
  *) printf '%s\n' 'Use a build under /tmp/codex-SA-*' >&2; exit 2 ;;
esac
export PATH="$SA_ROOT/.tools/node/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
SA_TMP=$(.venv/bin/python -c 'import tempfile; print(tempfile.mkdtemp(prefix="codex-SA-browser-", dir="/tmp"))')
export TMPDIR="$SA_TMP"
SA_PIDS=()
cleanup() {
  for pid in "${SA_PIDS[@]}"; do kill -TERM -- "-$pid" 2>/dev/null || true; done
  for pid in "${SA_PIDS[@]}"; do wait "$pid" 2>/dev/null || true; done
  ss -ltn '( sport = :13292 or sport = :13293 or sport = :13294 )'
  .venv/bin/python - "$SA_TMP" <<'PY'
from pathlib import Path
import shutil
import sys
folder = Path(sys.argv[1])
if folder.parent == Path('/tmp') and folder.name.startswith('codex-SA-browser-'):
    shutil.rmtree(folder)
PY
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$SA_TMP/example"
setsid .venv/bin/python tools/ui-check/sa-stand.py "$SA_TMP" >"$SA_TMP/api.log" 2>&1 &
SA_PIDS+=("$!")
setsid env P2_API_ORIGIN=http://127.0.0.1:13293 P2_DIST_DIR="$SA_DIST" P4_CACHE_DIR="$SA_TMP/vite-cache" \
  "$SA_ROOT/apps/platform/node_modules/.bin/vite" preview --host 127.0.0.1 --port 13292 --strictPort --outDir "$SA_DIST" --config "$SA_ROOT/apps/platform/vite.config.ts" >"$SA_TMP/preview.log" 2>&1 &
SA_PIDS+=("$!")
setsid .venv/bin/python -m http.server 13294 --bind 127.0.0.1 --directory "$SA_TMP/example" >"$SA_TMP/site.log" 2>&1 &
SA_PIDS+=("$!")
for url in http://127.0.0.1:13293/public/v1/openapi.json http://127.0.0.1:13292/; do
  if ! curl -fsS --retry 45 --retry-connrefused --retry-delay 1 "$url" >/dev/null 2>"$SA_TMP/probe.log"; then
    tail -35 "$SA_TMP/api.log" "$SA_TMP/preview.log"
    exit 1
  fi
done
free -g
SA_LIB="$PWD/.tools/browser-libs/root"
export LD_LIBRARY_PATH="$SA_LIB/usr/lib/x86_64-linux-gnu:$SA_LIB/lib/x86_64-linux-gnu:$PWD/.tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$PWD/.tools/browser-libs/fonts.conf"
export CH=${CH:-$(ls -d "$PWD"/.tools/browsers/chromium-*/chrome-linux64/chrome | tail -1)}
export PW=${PW:-$(ls -d "$PWD"/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | tail -1)}
SA_BROWSER_DIR="$SA_TMP/example" node tools/ui-check/sa-browser.cjs
mkdir -p docs/platform/reports/SA-screenshots
cp "$SA_TMP/example/settings.png" "$SA_TMP/example/tilda.png" docs/platform/reports/SA-screenshots/
if [[ "${SA_SWEEP:-1}" == 1 ]]; then
  BASE=http://127.0.0.1:13292 ROLES=head,manager HEAD_LOGIN=sa-head MANAGER_LOGIN=sa-manager \
    HEAD_PASSWORD=sa-offline-fixture MANAGER_PASSWORD=sa-offline-fixture WIDTHS=1440,390 THEMES=light,dark \
    ROUTES='/settings?tab=site,/settings?tab=dictionaries,/settings?tab=integrations,/products' \
    MAX_TABS=0 MATRIX=1 OUT="$SA_TMP/sweep" EVIDENCE=none PAGES=none \
    AXE="$(ls -d "$PWD"/node_modules/.pnpm/axe-core@*/node_modules/axe-core/axe.min.js | tail -1)" \
    bash tools/ui-check/sweep.sh
  node - "$SA_TMP/sweep/defects.json" <<'JS'
const records = require(process.argv[2]);
for (const row of records.slice(0, 20)) {
  console.log(row.type, row.role, row.width, row.theme, row.route, row.text || row.selector || '');
}
if (records.length) process.exitCode = 1;
JS
fi
