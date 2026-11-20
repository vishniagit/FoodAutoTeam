#!/usr/bin/env bash
# Audit the built MS5 platform against the synthetic loopback stand.
set -euo pipefail
cd "$(dirname "$0")/../.."
repo=$PWD
platform=${MS5_PLATFORM_DIR:-$repo/apps/platform}
deps=${MS5_NODE_MODULES:-$repo/node_modules}
work=$(mktemp -d /tmp/codex-MS5-browser-XXXXXXXX)
api_pid= web_pid= browser_pid=

cleanup() {
  local status=$? pid
  trap '' INT TERM
  for pid in "$browser_pid" "$api_pid" "$web_pid"; do
    if [[ -n $pid ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  rm -rf -- "$work"
  if [[ -n $api_pid || -n $web_pid ]] && [[ -n $(ss -H -ltn '( sport = :13254 or sport = :13255 )') ]]; then
    echo 'После остановки один из портов MS5 остаётся занят.' >&2
    exit 1
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ -n $(ss -H -ltn '( sport = :13254 or sport = :13255 )') ]]; then
  ss -ltn '( sport = :13254 or sport = :13255 )' >&2
  exit 1
fi

export TMPDIR="$work" XDG_CACHE_HOME="$work/cache" XDG_CONFIG_HOME="$work/config"
export PYTHONDONTWRITEBYTECODE=1 PATH="$repo/.tools/node/bin:$PATH"
export P2_DIST_DIR="${MS5_DIST_DIR:-$platform/dist}" P4_CACHE_DIR="$work/vite-cache" P4_API_ORIGIN=http://127.0.0.1:13255
test -f "$P2_DIST_DIR/index.html"

setsid setpriv --pdeathsig TERM "$repo/.venv/bin/python" tools/ui-check/ms5-stand.py "$work" >"$work/api.log" 2>&1 &
api_pid=$!
(cd "$platform" && exec setsid setpriv --pdeathsig TERM node node_modules/vite/bin/vite.js preview \
  --configLoader runner --host 127.0.0.1 --port 13254 --strictPort) >"$work/preview.log" 2>&1 &
web_pid=$!
for attempt in {1..40}; do
  if curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:13254/api/health >/dev/null 2>&1; then break; fi
  if ! kill -0 "$api_pid" "$web_pid" 2>/dev/null || [[ $attempt == 40 ]]; then
    tail -n 40 "$work/api.log" "$work/preview.log" >&2
    exit 1
  fi
  sleep 1
done

browser_libs="$repo/.tools/browser-libs/root"
export LD_LIBRARY_PATH="$browser_libs/usr/lib/x86_64-linux-gnu:$browser_libs/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$repo/.tools/browser-libs/fonts.conf"
export CH="$repo/.tools/browsers/chromium-1243/chrome-linux64/chrome"
export PW="$(ls -d "$deps"/.pnpm/playwright-core@*/node_modules/playwright-core | sort -V | tail -n 1)"
export AXE="$(ls -d "$deps"/.pnpm/axe-core@*/node_modules/axe-core | sort -V | tail -n 1)/axe.min.js"
export MS5_WORK="$work"

free -g
setsid setpriv --pdeathsig TERM node tools/ui-check/ms5-browser.cjs &
browser_pid=$!
status=0
wait "$browser_pid" || status=$?
browser_pid=
if compgen -G "$work/shots/*.png" >/dev/null; then
  mkdir -p "$repo/docs/platform/reports/MS5-shots"
  cp "$work/shots/"*.png "$repo/docs/platform/reports/MS5-shots/"
fi
if ((status)); then tail -n 35 "$work/api.log" >&2; fi
exit "$status"
