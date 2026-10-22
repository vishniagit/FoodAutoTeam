#!/bin/bash
# Full acceptance check before a release or after each Codex step. Changes nothing
# except its own report in .tools/audit-<UTC date-time>/ (summary.txt + one log per step).
# Usage: scripts/full-check.sh [--quick] [paths]
#   --quick  skip pytest and screenshots (~5 min instead of ~45)
#   paths    comma-separated routes for the UI checks (default: tools/ui-check/run.sh list)
# UI checks run against the live :3000 (BASE overrides). Exit 1 if any required step fails.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2
quick=0; [ "${1:-}" = --quick ] && { quick=1; shift; }
paths=${1:-}
stamp=$(date -u +%Y%m%d-%H%M)
out=.tools/audit-$stamp
mkdir -p "$out"
export PATH=$PWD/.tools/node/bin:$PATH
failed=0

step() { # step <name> <required:1|0> <command...>
  local name=$1 required=$2; shift 2
  local start=$SECONDS
  "$@" >"$out/$name.txt" 2>&1
  local status=$? took=$((SECONDS-start))
  local verdict=PASS
  if [ $status != 0 ]; then
    if [ "$required" = 1 ]; then verdict=FAIL; failed=1; else verdict=WARN; fi
  fi
  printf '%-10s %-4s %4ss  %s\n' "$name" "$verdict" "$took" "$(tail -1 "$out/$name.txt" | cut -c1-120)" | tee -a "$out/summary.txt"
}

echo "full-check $stamp, commit $(git rev-parse --short HEAD)$(git diff --quiet || echo ' +uncommitted')" | tee "$out/summary.txt"
step typecheck 1 bash -c 'cd apps/web && node_modules/.bin/tsc --noEmit'
step lint      1 bash -c 'cd apps/web && node ../../tools/lint/run.mjs'
step vitest    1 bash -c 'cd apps/web && node_modules/.bin/vitest run --maxWorkers=2'
[ $quick = 1 ] || step pytest 1 scripts/run-pytest.sh
step preflight 1 scripts/preflight.sh
step drift     0 scripts/release-drift.sh
if curl -sf -o /dev/null "${BASE:-http://127.0.0.1:3000}/login"; then
  step overflow 1 bash tools/ui-check/run.sh overflow $paths
  step overlap  1 bash tools/ui-check/run.sh overlap $paths
  step axe      1 bash tools/ui-check/run.sh axe $paths
  step errors   1 bash tools/ui-check/run.sh errors $paths
  [ $quick = 1 ] || PHASE=audit-$stamp step shots 0 bash tools/ui-check/run.sh shots $paths
else
  echo "ui         SKIP  сайт ${BASE:-:3000} не отвечает" | tee -a "$out/summary.txt"
fi
echo "итог: $([ $failed = 0 ] && echo PASS || echo FAIL) · отчёт $out" | tee -a "$out/summary.txt"
exit $failed
