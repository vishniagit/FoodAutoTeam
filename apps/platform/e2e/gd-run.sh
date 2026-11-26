#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
repo=$PWD
case ${GD_TMP_PREFIX:-codex-GD} in
  codex-GD|codex-R48) work=$(mktemp -d "/tmp/${GD_TMP_PREFIX:-codex-GD}-browser-XXXXXXXX") ;;
  *) echo "Укажите GD_TMP_PREFIX=codex-GD или GD_TMP_PREFIX=codex-R48." >&2; exit 1 ;;
esac
api_pid= preview_pid= browser_pid=
cleanup() {
  local status=$? pid
  trap '' INT TERM
  for pid in "$browser_pid" "$preview_pid" "$api_pid"; do
    if [[ -n $pid ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  if [[ $status != 0 ]]; then tail -n 45 "$work/api.log" "$work/preview.log" 2>/dev/null || true; fi
  python3 -c 'from pathlib import Path; import shutil, sys; path = Path(sys.argv[1]); assert path.parent == Path("/tmp") and path.name.startswith(("codex-GD-browser-", "codex-R48-browser-")) and not path.is_symlink(); shutil.rmtree(path)' "$work"
  ss -ltn '( sport = :13284 or sport = :13285 )'
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ -n $(ss -H -ltn '( sport = :13284 or sport = :13285 )') ]]; then
  echo "Порты стенда GD уже заняты." >&2
  exit 1
fi
export PATH="$repo/.tools/node/bin:$PATH" TMPDIR="$work" XDG_CACHE_HOME="$work/cache" XDG_CONFIG_HOME="$work/config"
export PYTHONDONTWRITEBYTECODE=1 P4_API_ORIGIN=http://127.0.0.1:13285
export P4_CACHE_DIR="$work/vite" P2_DIST_DIR="${GD_BUILD_DIR:-$work/dist}"
export CH="${CH:-$repo/.tools/browsers/chromium-1243/chrome-linux64/chrome}"
export PW="${PW:-$(ls -d "$repo"/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | sort -V | tail -n 1)}"
export AXE="${AXE:-$(ls -d "$repo"/node_modules/.pnpm/axe-core@*/node_modules/axe-core | sort -V | tail -n 1)/axe.min.js}"
browser_libs="$repo/.tools/browser-libs/root"
export LD_LIBRARY_PATH="$browser_libs/usr/lib/x86_64-linux-gnu:$browser_libs/lib/x86_64-linux-gnu:$repo/.tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$repo/.tools/browser-libs/fonts.conf"
if [[ ! -f "$P2_DIST_DIR/index.html" ]]; then
  (cd apps/platform && node_modules/.bin/tsc --noEmit && node_modules/.bin/vite build --configLoader runner)
fi
setsid setpriv --pdeathsig TERM "$repo/.venv/bin/python" apps/platform/e2e/gd-fixture.py >"$work/api.log" 2>&1 &
api_pid=$!
(cd apps/platform && exec setsid setpriv --pdeathsig TERM node node_modules/vite/bin/vite.js preview --configLoader runner --host 127.0.0.1 --port 13284 --strictPort) >"$work/preview.log" 2>&1 &
preview_pid=$!
for attempt in {1..60}; do
  if curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:13284/api/health >/dev/null 2>&1; then break; fi
  if ! kill -0 "$api_pid" "$preview_pid" 2>/dev/null || [[ $attempt == 60 ]]; then exit 1; fi
  sleep 1
done
free -g
mode=${1:-scenarios}
if [[ $mode == sweep ]]; then
  export BASE=http://127.0.0.1:13284 WIDTHS=1440,390 THEMES=light,dark SWEEP_ENTRY_ROUTE=/help
  if [[ ${GD_TMP_PREFIX:-codex-GD} == codex-R48 ]]; then
    export ROLES=head,manager ROUTES='/help,/settings?tab=guide,/settings?tab=calculations,/settings?tab=dictionaries'
    export SWEEP_LOCAL_EVENTS=0
  else
    export ROLES=head,manager,designer ROUTES='/settings?tab=guide,/help,/help?section=products#products-matrix'
    export SWEEP_LOCAL_EVENTS=1
  fi
  export OUT="$work/sweep" EVIDENCE=none PAGES=none PARALLEL_CONTEXTS=1 REDUCED_MOTION=reduce
  export HEAD_LOGIN=gd-head MANAGER_LOGIN=gd-manager DESIGNER_LOGIN=gd-designer
  export HEAD_PASSWORD=gd-local-fixture-only MANAGER_PASSWORD=gd-local-fixture-only DESIGNER_PASSWORD=gd-local-fixture-only
  setsid setpriv --pdeathsig TERM bash tools/ui-check/sweep.sh &
else
  (cd apps/platform && exec setsid setpriv --pdeathsig TERM node_modules/.bin/playwright test --config playwright.gd.config.ts --reporter=line) &
fi
browser_pid=$!
status=0
wait "$browser_pid" || status=$?
browser_pid=
if [[ $mode == sweep && -f "$work/sweep/defects.json" ]]; then
  node - "$work/sweep" <<'NODE'
const fs = require("node:fs");
const output = process.argv[2];
const defects = JSON.parse(fs.readFileSync(output + "/defects.json", "utf8"));
const coverage = JSON.parse(fs.readFileSync(output + "/coverage.json", "utf8"));
console.log("Проверено состояний: " + coverage.length);
for (const item of defects) console.log(JSON.stringify(item));
process.exitCode = defects.length ? 1 : 0;
NODE
fi
exit "$status"
