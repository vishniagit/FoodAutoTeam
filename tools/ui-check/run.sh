#!/usr/bin/env bash
# UI checks: bash tools/ui-check/run.sh overflow|overlap|axe|errors|network|tabs|shots|computed [paths]
# shots/computed take the phase name in PHASE (default now): PHASE=before bash tools/ui-check/run.sh shots
# Paths default to the new workspace screens; pass a comma-separated list to narrow.
set -euo pipefail
cd "$(dirname "$0")/../.."
R=$PWD/.tools/browser-libs/root
export LD_LIBRARY_PATH=$R/usr/lib/x86_64-linux-gnu:$R/lib/x86_64-linux-gnu FONTCONFIG_FILE=$PWD/.tools/browser-libs/fonts.conf
export CH=${CH:-$PWD/.tools/browsers/chromium-1243/chrome-linux64/chrome}
export PW=${PW:-$(ls -d $PWD/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | tail -1)}
export AXE=${AXE:-$(ls -d $PWD/node_modules/.pnpm/axe-core@*/node_modules/axe-core | tail -1)/axe.min.js}
export PATHS=${2:-/,/tasks,/products,/products/content,/products/quality,/sales,/sales/signals,/sales/prices,/sales/prices/index,/sales/reviews,/sales/reviews/insights,/sales/reviews/questions,/sales/reviews/templates,/sales/ads,/supply,/supply/parameters,/supply/stock,/supply/ozon,/finance,/finance/unit,/finance/payouts,/finance/calculations,/finance/calculations/sources,/finance/calculations/costs,/finance/calculations/budget,/finance/expenses,/finance/supplier-payments,/finance/wb,/finance/lot-costs,/finance/wb-fees,/team,/team/workload,/settings,/settings/integrations,/settings/automation,/settings/access}
case "$1" in button-text-self-test) exec .tools/node/bin/node --test tools/ui-check/button-text.test.cjs;; esac
case "$1" in empty-fields-self-test) exec .tools/node/bin/node --test tools/ui-check/empty-fields.test.cjs;; esac
case "$1" in empty-table-self-test) exec .tools/node/bin/node --test tools/ui-check/empty-table.test.cjs;; esac
case "$1" in ui-census-self-test) exec .tools/node/bin/node --test tools/ui-check/ui-census.test.cjs;; esac
case "$1" in overlap-self-test) exec .tools/node/bin/node --test tools/ui-check/overlap.test.cjs;; esac
case "$1" in overflow-self-test) exec .tools/node/bin/node --test tools/ui-check/overflow.test.cjs;; esac
case "$1" in tabs-self-test) exec .tools/node/bin/node --test tools/ui-check/tabs.test.cjs;; esac
case "$1" in block-rules-self-test) exec .tools/node/bin/node --test tools/ui-check/block-rules.test.cjs;; esac
case "$1" in table-text-cut-self-test) exec .tools/node/bin/node --test tools/ui-check/table-text-cut.test.cjs;; esac
case "$1" in menu-offscreen-self-test) exec .tools/node/bin/node --test tools/ui-check/menu-offscreen.test.cjs;; esac
case "$1" in layout-rhythm-self-test) exec .tools/node/bin/node --test tools/ui-check/layout-rhythm.test.cjs;; esac
case "$1" in interaction-self-test) exec .tools/node/bin/node --test tools/ui-check/interactions.test.cjs;; esac
case "$1" in v20-self-test) exec .tools/node/bin/node --test tools/ui-check/v20.test.cjs;; esac
case "$1" in v20-interaction-self-test) exec .tools/node/bin/node --test tools/ui-check/v20-interactions.test.cjs;; esac
case "$1" in sweep-self-test) exec .tools/node/bin/node --test tools/ui-check/sweep-footer.test.cjs;; esac
case "$1" in view-shadow-self-test) exec .tools/node/bin/node --test tools/ui-check/view-shadow.test.cjs;; esac
case "$1" in shots|computed) MODE=$1 exec .tools/node/bin/node tools/ui-check/shots.cjs;; esac
exec .tools/node/bin/node "tools/ui-check/${1:?overflow or axe}.cjs"
