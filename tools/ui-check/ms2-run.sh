#!/usr/bin/env bash
# Build and run the isolated MS2 fixture and one Chromium audit.
set -euo pipefail
cd "$(dirname "$0")/../.."
repo=$PWD
ms2_work=$(mktemp -d /tmp/codex-MS2-browser-XXXXXXXX)
api_pid=
web_pid=
browser_pid=

cleanup() {
  local status=$? pid
  trap '' INT TERM
  for pid in "$browser_pid" "$api_pid" "$web_pid"; do
    if [[ -n "$pid" ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  for pid in "$browser_pid" "$api_pid" "$web_pid"; do
    if [[ -n "$pid" ]]; then
      wait "$pid" 2>/dev/null || true
    fi
  done
  python3 - "$ms2_work" <<'PY'
from pathlib import Path
import shutil
import sys

path = Path(sys.argv[1])
assert path.parent == Path('/tmp') and path.name.startswith('codex-MS2-browser-')
shutil.rmtree(path)
PY
  if [[ -n "$api_pid" || -n "$web_pid" ]] && ss -H -ltn '( sport = :13248 or sport = :13249 )' | read -r _; then
    echo 'После остановки один из портов MS2 остаётся занят.' >&2
    exit 1
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if ss -H -ltn '( sport = :13248 or sport = :13249 )' | read -r _; then
  echo 'Порты MS2 13248 и 13249 должны быть свободны.' >&2
  exit 1
fi

export TMPDIR="$ms2_work" XDG_CACHE_HOME="$ms2_work/cache" XDG_CONFIG_HOME="$ms2_work/config"
export PYTHONDONTWRITEBYTECODE=1
export PATH="$repo/.tools/node/bin:$repo/.tools/pnpm/node_modules/.bin:$PATH"
export P2_DIST_DIR="$ms2_work/dist" P4_CACHE_DIR="$ms2_work/vite-cache"
export P4_API_ORIGIN=http://127.0.0.1:13249
if ! pnpm --dir apps/platform run build >"$ms2_work/build.log" 2>&1; then
  tail -n 50 "$ms2_work/build.log" >&2
  exit 1
fi
tail -n 8 "$ms2_work/build.log"
setsid setpriv --pdeathsig TERM "$repo/.venv/bin/python" tools/ui-check/ms2-stand.py "$ms2_work" >"$ms2_work/api.log" 2>&1 &
api_pid=$!
printf '%s\n' "$api_pid" >"$ms2_work/api.pid"
(cd apps/platform && exec setsid setpriv --pdeathsig TERM node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 13248 --strictPort) >"$ms2_work/preview.log" 2>&1 &
web_pid=$!
printf '%s\n' "$web_pid" >"$ms2_work/preview.pid"
for attempt in {1..30}; do
  if curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:13248/api/health >/dev/null 2>&1; then
    break
  fi
  if ! kill -0 "$api_pid" "$web_pid" 2>/dev/null || [[ "$attempt" == 30 ]]; then
    tail -n 25 "$ms2_work/api.log" "$ms2_work/preview.log" >&2
    exit 1
  fi
  sleep 1
done

ms2_browser_libraries="$repo/.tools/browser-libs/root"
export LD_LIBRARY_PATH="$ms2_browser_libraries/usr/lib/x86_64-linux-gnu:$ms2_browser_libraries/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$repo/.tools/browser-libs/fonts.conf"
export CH="$repo/.tools/browsers/chromium-1243/chrome-linux64/chrome"
export PW="$(ls -d "$repo"/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | tail -n 1)"
export AXE="$(ls -d "$repo"/node_modules/.pnpm/axe-core@*/node_modules/axe-core | tail -n 1)/axe.min.js"
export MS2_WORK="$ms2_work" MS2_SHOTS="$ms2_work/shots"

free -g
setsid setpriv --pdeathsig TERM node tools/ui-check/ms2-browser.cjs &
browser_pid=$!
wait "$browser_pid"
browser_pid=
cp "$MS2_SHOTS"/*.png "$repo/docs/platform/reports/MS2-shots/"
