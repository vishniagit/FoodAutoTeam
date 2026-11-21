#!/usr/bin/env bash
# Use the built platform and a disposable local database for MS7.
set -euo pipefail
cd "$(dirname "$0")/../.."
repo=$PWD
work=$(mktemp -d /tmp/codex-MS7-browser-XXXXXXXX)
api_pid= web_pid= browser_pid=
export MS7_PREVIEW_PORT="${MS7_PREVIEW_PORT:-13260}"

cleanup() {
  local status=$? pid
  trap '' INT TERM
  for pid in "$browser_pid" "$api_pid" "$web_pid"; do
    if [[ -n $pid ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  python3 -c 'from pathlib import Path; import shutil, sys; path = Path(sys.argv[1]); assert path.parent == Path("/tmp") and path.name.startswith("codex-MS7-browser-"); shutil.rmtree(path)' "$work"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ -n $(ss -H -ltn "( sport = :$MS7_PREVIEW_PORT or sport = :13261 )") ]]; then
  echo 'Порты стенда MS7 уже заняты.' >&2
  exit 1
fi

export TMPDIR="$work" XDG_CACHE_HOME="$work/cache" XDG_CONFIG_HOME="$work/config"
export PYTHONDONTWRITEBYTECODE=1 PATH="$repo/.tools/node/bin:$PATH"
export P2_DIST_DIR="${MS7_DIST_DIR:-$work/dist}" P4_CACHE_DIR="$work/vite-cache" P4_API_ORIGIN=http://127.0.0.1:13261
if [[ ! -f "$P2_DIST_DIR/index.html" ]]; then
  (cd apps/platform && node_modules/.bin/tsc --noEmit && node_modules/.bin/vite build --configLoader runner)
fi

setsid setpriv --pdeathsig TERM "$repo/.venv/bin/python" tools/ui-check/ms7-stand.py "$work" >"$work/api.log" 2>&1 &
api_pid=$!
(cd apps/platform && exec setsid setpriv --pdeathsig TERM node node_modules/vite/bin/vite.js preview \
  --configLoader runner --host 127.0.0.1 --port "$MS7_PREVIEW_PORT" --strictPort) >"$work/preview.log" 2>&1 &
web_pid=$!
for attempt in {1..40}; do
  if curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:13261/health >/dev/null 2>&1 &&
     curl --noproxy '*' --max-time 2 -fsS "http://127.0.0.1:$MS7_PREVIEW_PORT/api/health" >/dev/null 2>&1; then break; fi
  if ! kill -0 "$api_pid" "$web_pid" 2>/dev/null || [[ $attempt == 40 ]]; then
    tail -n 50 "$work/api.log" "$work/preview.log" >&2
    exit 1
  fi
  sleep 1
done

browser_libs="$repo/.tools/browser-libs/root"
export LD_LIBRARY_PATH="$browser_libs/usr/lib/x86_64-linux-gnu:$browser_libs/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$repo/.tools/browser-libs/fonts.conf"
export CH="${CH:-$repo/.tools/browsers/chromium-1243/chrome-linux64/chrome}"
export PW="$(ls -d "$repo"/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | sort -V | tail -n 1)"
export AXE="$(ls -d "$repo"/node_modules/.pnpm/axe-core@*/node_modules/axe-core | sort -V | tail -n 1)/axe.min.js"
export MS7_WORK="$work"

while [[ $(free -g | awk '/^Mem:/ {print $NF}') -lt 6 ]]; do sleep 15; done
free -g
setsid setpriv --pdeathsig TERM node tools/ui-check/ms7-browser.cjs &
browser_pid=$!
status=0
wait "$browser_pid" || status=$?
browser_pid=
if [[ $status == 0 ]]; then
  mkdir -p docs/platform/reports/MS7-shots
  cp "$work/shots/"*.png docs/platform/reports/MS7-shots/
else
  tail -n 50 "$work/api.log" "$work/preview.log" >&2
fi
exit "$status"
