#!/usr/bin/env bash
set -euo pipefail
caller=$PWD
cd "$(dirname "$0")/../../.."
repo=$PWD
mode=${1:-check}
# Unfiltered shots use the profile's scenarios: shop/site in shop, the rest in docs.
case "$mode" in shots|check|sweep|census) ;; *) echo "Использование: $0 shots [фильтр id] | check | sweep [адреса через запятую] | census <сборка> <сборка> [...]" >&2; exit 2 ;; esac
if [[ "$mode" == census ]]; then
  if (( $# < 3 )) || [[ -z "${DOC_CENSUS_OUT:-}" ]]; then
    echo 'Для переписи задайте DOC_CENSUS_OUT и передайте хотя бы две сборки.' >&2
    exit 2
  fi
  census_builds=()
  for dist in "${@:2}"; do
    [[ "$dist" == /* ]] || dist="$caller/$dist"
    if [[ ! -f "$dist/index.html" ]]; then
      echo "Не найдена сборка $dist." >&2
      exit 2
    fi
    census_builds+=("$dist")
  done
fi
profile=${DOC_PROFILE:-docs}
case "$profile" in
  docs) api_port=13297; preview_port=13296; work_prefix=codex-DOCS-browser ;;
  err) api_port=13297; preview_port=13296; work_prefix=codex-ERR-browser ;;
  ux4) api_port=13303; preview_port=13302; work_prefix=codex-UX4-browser ;;
  ext1) api_port=13313; preview_port=13312; work_prefix=codex-EXT1-browser ;;
  aig) api_port=13311; preview_port=13310; work_prefix=codex-AIG-browser ;;
  shop) api_port=13299; preview_port=13298; work_prefix=codex-SHOP2-browser ;;
  *) echo 'Неизвестный профиль учебного стенда.' >&2; exit 2 ;;
esac
work_prefix=${DOC_WORK_PREFIX:-$work_prefix}
if [[ ! "$work_prefix" =~ ^codex-[A-Z0-9]+-browser$ ]]; then
  echo 'Недопустимый префикс учебного стенда.' >&2
  exit 2
fi
work=${DOC_WORK_DIR:-}
if [[ -z "$work" ]]; then
  work=$(mktemp -d "/tmp/$work_prefix-XXXXXXXX")
elif [[ ! "$work" =~ ^/tmp/$work_prefix-[a-zA-Z0-9_]+$ || ! -d "$work" || -L "$work" ||
        ! -O "$work" || -n $(find "$work" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
  echo 'Недопустимый временный каталог учебного стенда.' >&2
  exit 2
fi
port_filter="( sport = :$preview_port or sport = :$api_port )"
api_pid= preview_pid= browser_pid= pg_pid=
cleanup() {
  local status=$? pid active deadline=$((SECONDS + 10))
  trap '' INT TERM HUP
  for pid in "$browser_pid" "$preview_pid" "$api_pid" "$pg_pid"; do
    if [[ -n "$pid" ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  while (( SECONDS < deadline )); do
    active=0
    for pid in "$browser_pid" "$preview_pid" "$api_pid" "$pg_pid"; do
      if [[ -n "$pid" ]] && { kill -0 -- "-$pid" 2>/dev/null || kill -0 "$pid" 2>/dev/null; }; then active=1; fi
    done
    if (( ! active )); then break; fi
    sleep 0.1
  done
  for pid in "$browser_pid" "$preview_pid" "$api_pid" "$pg_pid"; do
    if [[ -n "$pid" ]]; then
      kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  if [[ "$status" != 0 ]]; then tail -n 22 "$work/api.log" "$work/preview.log" "$work/postgres.log" 2>/dev/null || true; fi
  python3 -c 'from pathlib import Path; import shutil, sys; path = Path(sys.argv[1]); assert path.parent == Path("/tmp") and path.name.startswith(sys.argv[2] + "-") and not path.is_symlink(); shutil.rmtree(path)' "$work" "$work_prefix"
  ss -ltn "$port_filter"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
port_deadline=$((SECONDS + 600))
while :; do
  listeners=$(ss -H -ltn "$port_filter")
  if [[ -z "$listeners" ]]; then break; fi
  if [[ "${DOC_NIGHTLY:-}" != 1 ]]; then
    echo 'Порты учебного стенда уже заняты.' >&2
    exit 1
  fi
  if (( SECONDS >= port_deadline )); then
    echo 'DOC_SKIP: порты учебного стенда заняты'
    exit 75
  fi
  echo 'Ожидание свободных портов учебного стенда.'
  sleep 15
done

runtime_tools=${DOC_TOOLS_DIR:-$repo/.tools}
export PATH="$runtime_tools/node/bin:$runtime_tools/pnpm/node_modules/.bin:$PATH"
export TMPDIR="$work" XDG_CACHE_HOME="$work/cache" XDG_CONFIG_HOME="$work/config"
export PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export P2_API_ORIGIN="http://127.0.0.1:$api_port" P4_API_ORIGIN="http://127.0.0.1:$api_port" P4_CACHE_DIR="$work/vite" P2_DIST_DIR="${DOC_BUILD_DIR:-$work/dist}"
export DOC_PROFILE="$profile" DOC_WORK_PREFIX="$work_prefix" DOC_MODE="$mode" DOC_FILTER="${2:-}" DOC_ORIGIN="http://127.0.0.1:$preview_port"
export DOC_EXT1_SCENARIOS=0
if [[ "$profile" == ext1 || ( "$profile" == docs && "$mode" == shots && "${DOC_NIGHTLY:-}" == 1 ) ]]; then
  DOC_EXT1_SCENARIOS=1
fi
export DOC_SHOTS="${DOC_SHOTS:-$repo/apps/platform/public/help}"
if [[ "$DOC_SHOTS" != /* ]]; then DOC_SHOTS="$caller/$DOC_SHOTS"; fi
browser_libs="$runtime_tools/browser-libs/root"
export LD_LIBRARY_PATH="$browser_libs/usr/lib/x86_64-linux-gnu:$browser_libs/lib/x86_64-linux-gnu:$runtime_tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$runtime_tools/browser-libs/fonts.conf"
export DOC_CHROMIUM="${CH:-$runtime_tools/browsers/chromium-1243/chrome-linux64/chrome}"
cat > "$work/chromium" <<'SH'
#!/usr/bin/env bash
exec "$DOC_CHROMIUM" --disable-background-networking --disable-component-update --disable-quic \
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1' \
  --proxy-server="$DOC_ORIGIN" "$@"
SH
chmod +x "$work/chromium"
export CH="$work/chromium"

if [[ "$mode" == census ]]; then
  export P2_DIST_DIR="$work/dist-current"
  ln -s "${census_builds[0]}" "$P2_DIST_DIR"
elif [[ -n "${DOC_BUILD_DIR:-}" && ! -f "$DOC_BUILD_DIR/index.html" ]]; then
  echo 'В DOC_BUILD_DIR отсутствует сборка платформы.' >&2
  exit 2
fi
if [[ "$mode" != census && -z "${DOC_BUILD_DIR:-}" ]]; then
  (cd apps/platform && node_modules/.bin/vite build --configLoader runner)
fi

# Private Unix socket in a mode-0700 directory. This cluster has no TCP listener.
pg_runtime="$runtime_tools/postgresql/runtime"
pg_bin="$pg_runtime/usr/lib/postgresql/18/bin"
pg_lib="$pg_runtime/usr/lib/x86_64-linux-gnu"
mkdir -m 700 "$work/socket"
LD_LIBRARY_PATH="$pg_lib" "$pg_bin/initdb" -D "$work/pg" -U doc --auth-local=trust \
  --auth-host=scram-sha-256 --no-locale --encoding=UTF8 \
  -L "$pg_runtime/usr/share/postgresql/18" >"$work/initdb.log" 2>&1
setsid setpriv --pdeathsig TERM env LD_LIBRARY_PATH="$pg_lib" "$pg_bin/postgres" \
  -D "$work/pg" -h '' -k "$work/socket" -c shared_buffers=16MB -c max_connections=16 \
  -c max_locks_per_transaction=1024 -c jit=off >"$work/postgres.log" 2>&1 &
pg_pid=$!
for attempt in {1..30}; do
  if LD_LIBRARY_PATH="$pg_lib" "$pg_bin/pg_isready" -h "$work/socket" -U doc -d postgres >/dev/null; then break; fi
  if ! kill -0 "$pg_pid" 2>/dev/null || [[ "$attempt" == 30 ]]; then exit 1; fi
  sleep 1
done

setsid setpriv --pdeathsig TERM env -i PATH=/usr/bin:/bin LANG=C.UTF-8 TMPDIR="$work" \
  PYTHONDONTWRITEBYTECODE=1 DOC_PROFILE="$profile" DOC_WORK_PREFIX="$work_prefix" \
  DOC_EXT1_SCENARIOS="$DOC_EXT1_SCENARIOS" DOC_SCHEMA_CHECK="${DOC_SCHEMA_CHECK:-0}" \
  "$repo/.venv/bin/python" apps/platform/e2e/doc-fixture.py >"$work/api.log" 2>&1 &
api_pid=$!
(cd apps/platform && exec setsid setpriv --pdeathsig TERM node node_modules/vite/bin/vite.js preview \
  --configLoader runner --host 127.0.0.1 --port "$preview_port" --strictPort) >"$work/preview.log" 2>&1 &
preview_pid=$!
for attempt in {1..90}; do
  if curl --noproxy '*' --max-time 2 -fsS "$DOC_ORIGIN/api/health" >/dev/null 2>&1; then break; fi
  if ! kill -0 "$api_pid" 2>/dev/null || ! kill -0 "$preview_pid" 2>/dev/null || [[ "$attempt" == 90 ]]; then exit 1; fi
  sleep 1
done
free -g
memory_deadline=$((SECONDS + 900))
while (( $(free -g | awk '/^Mem:/ { print $7 }') < 6 )); do
  if [[ "${DOC_NIGHTLY:-}" == 1 ]] && (( SECONDS >= memory_deadline )); then
    echo 'DOC_SKIP: доступно меньше 6 ГиБ памяти для браузера'
    exit 75
  fi
  echo 'Ожидание 6 ГБ доступной памяти перед запуском браузера.'
  sleep 15
done
if [[ "$mode" == census ]]; then
  export CENSUS_LOGIN=doc-head CENSUS_PASSWORD=doc-local-fixture-only
  mkdir -p "$DOC_CENSUS_OUT"
  status=0
  for i in "${!census_builds[@]}"; do
    ln -sfn "${census_builds[i]}" "$P2_DIST_DIR"
    output="$DOC_CENSUS_OUT/census-$i.json"
    args=()
    if (( i > 0 )); then args=(--baseline "$DOC_CENSUS_OUT/census-0.json"); fi
    setsid setpriv --pdeathsig TERM node scripts/ui-census.cjs --origin "$DOC_ORIGIN" --output "$output" "${args[@]}" &
    browser_pid=$!
    wait "$browser_pid"
    browser_pid=
    if (( i > 0 )); then
      echo "Сравнение учебных сборок 0 и $i"
      python3 scripts/ui-census-compare.py "$DOC_CENSUS_OUT/census-0.json" "$output" || status=$?
    fi
  done
  exit "$status"
elif [[ "$mode" == sweep ]]; then
  export BASE="$DOC_ORIGIN" WIDTHS=1440,390 THEMES=light,dark SWEEP_ENTRY_ROUTE=/help ROLES=head
  export ROUTES
  ROUTES=$(node apps/platform/scripts/export-guide.mjs --sweep-routes)
  export SWEEP_LOCAL_EVENTS=1 OUT="$work/sweep" EVIDENCE=none PAGES=none PARALLEL_CONTEXTS=1 REDUCED_MOTION=reduce
  export HEAD_LOGIN=doc-head HEAD_PASSWORD=doc-local-fixture-only
  if [[ "$profile" == err ]]; then
    export ROLES=head,manager,designer MANAGER_LOGIN=doc-manager MANAGER_PASSWORD=doc-local-fixture-only
    export DESIGNER_LOGIN=doc-designer DESIGNER_PASSWORD=doc-local-fixture-only
    export THEMES=light MAX_TABS=0 MATRIX=1 CHECKS=console SPA_NAVIGATION=1
    ROUTES=$(node --input-type=module -e '
      import {sectionTabs} from "./apps/platform/src/experience/section-routing.ts";
      const routes = ["/home", "/help", ...Object.entries(sectionTabs).flatMap(([section, tabs]) =>
        tabs.map(tab => `/${section}?tab=${tab}`))];
      for (const priceTab of ["own", "competition", "promos", "floors", "economics"])
        routes.push(`/sales?tab=prices&priceTab=${priceTab}`);
      for (const sitePane of ["access", "shop", "products", "categories", "facts", "reviews", "brand"])
        routes.push(`/settings?tab=site&sitePane=${sitePane}`);
      console.log(routes.join(","));
    ')
  fi
  if [[ "$profile" == shop ]]; then
    export ROLES=head,manager MANAGER_LOGIN=doc-manager MANAGER_PASSWORD=doc-local-fixture-only
    export MAX_TABS=0 MATRIX=1
    ROUTES='/settings?tab=site'
    for pane in access shop products categories facts reviews brand; do
      ROUTES+=",/settings?tab=site&sitePane=$pane"
    done
    ROUTES+=',/help?section=settings'
  fi
  if [[ "$profile" == ux4 ]]; then
    export ROLES=head,manager MANAGER_LOGIN=doc-manager MANAGER_PASSWORD=doc-local-fixture-only
    export MAX_TABS=0 MATRIX=1 SWEEP_ENTRY_ROUTE=/settings
    export ROUTES='/finance?tab=close,/products?tab=import,/products?tab=matrix,/autopilot?tab=queue,/settings?tab=integrations'
  fi
  if [[ "$profile" == aig ]]; then
    export ROLES=head,manager MANAGER_LOGIN=doc-manager MANAGER_PASSWORD=doc-local-fixture-only
    export MAX_TABS=0 MATRIX=1 SWEEP_ENTRY_ROUTE=/settings
    export ROUTES='/settings?tab=ai'
  fi
  if [[ "${DOC_SWEEP_ROLES:-}" == head,manager ]]; then
    export ROLES=head,manager MANAGER_LOGIN=doc-manager MANAGER_PASSWORD=doc-local-fixture-only
    export MAX_TABS=0 MATRIX=1
  fi
  ROUTES=${2:-$ROUTES}
  setsid setpriv --pdeathsig TERM bash tools/ui-check/sweep.sh &
else
  args=()
  if [[ "$profile" == shop && "$mode" == check ]]; then
    "$repo/.venv/bin/python" apps/platform/e2e/shop-smoke.py
    args=(--grep 'Интернет-магазин на учебном стенде')
  fi
  if [[ "$profile" == ux4 && "$mode" == check ]]; then
    args=(--grep 'UX4|UXC4')
  fi
  if [[ "$profile" == aig && "$mode" == check ]]; then
    args=(--grep 'AIG')
  fi
  if [[ "$profile" == aig && "$mode" == shots ]]; then
    args=(--grep 'учебные иллюстрации и обход справки')
  fi
  if [[ -n "${DOC_BROWSER_GREP:-}" ]]; then args=(--grep "$DOC_BROWSER_GREP"); fi
  (cd apps/platform && exec setsid setpriv --pdeathsig TERM node_modules/.bin/playwright test \
    --config e2e/doc-playwright.config.ts --reporter=line "${args[@]}") &
fi
browser_pid=$!
status=0
wait "$browser_pid" || status=$?
if [[ "$mode" == sweep && -f "$OUT/defects.json" ]]; then
  node -e 'const fs = require("node:fs"); const file = (name) => JSON.parse(fs.readFileSync(process.argv[1] + "/" + name + ".json")); const defects = file("defects"); console.log("Проверено состояний:", file("coverage").length); console.log("Дефектов:", defects.length); for (const item of defects) console.log(JSON.stringify(item)); if (defects.length) process.exitCode = 1;' "$OUT" || status=1
fi
exit "$status"
