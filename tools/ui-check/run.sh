#!/usr/bin/env bash
# UI checks on the running site: bash tools/ui-check/run.sh overflow|axe|errors|shots|computed [paths]
# shots/computed take the phase name in PHASE (default now): PHASE=before bash tools/ui-check/run.sh shots
# Paths default to the new workspace screens; pass a comma-separated list to narrow.
set -euo pipefail
cd "$(dirname "$0")/../.."
R=$PWD/.tools/browser-libs/root
export LD_LIBRARY_PATH=$R/usr/lib/x86_64-linux-gnu:$R/lib/x86_64-linux-gnu FONTCONFIG_FILE=$PWD/.tools/browser-libs/fonts.conf
export CH=$PWD/.tools/browsers/chromium-1243/chrome-linux64/chrome
export PW=$(ls -d $PWD/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | tail -1)
export AXE=$(ls -d $PWD/node_modules/.pnpm/axe-core@*/node_modules/axe-core | tail -1)/axe.min.js
export PATHS=${2:-/,/tasks,/products,/products/content,/products/quality,/sales,/sales/signals,/sales/prices,/sales/prices/index,/sales/reviews,/sales/reviews/insights,/sales/reviews/questions,/sales/reviews/templates,/sales/ads,/supply,/supply/stock,/supply/ozon,/finance,/finance/unit,/finance/payouts,/team,/team/workload,/settings,/settings/integrations,/settings/automation,/settings/access}
case "$1" in shots|computed) MODE=$1 exec .tools/node/bin/node tools/ui-check/shots.cjs;; esac
exec .tools/node/bin/node "tools/ui-check/${1:?overflow or axe}.cjs"
