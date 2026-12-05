#!/usr/bin/env bash
# Full visual sweep: bash tools/ui-check/sweep.sh  (env: BASE ROLES WIDTHS THEMES ROUTES OUT, <ROLE>_LOGIN/_PASSWORD)
set -euo pipefail
cd "$(dirname "$0")/../.."
runtime_tools=${DOC_TOOLS_DIR:-$PWD/.tools}
R=$runtime_tools/browser-libs/root
export LD_LIBRARY_PATH=$R/usr/lib/x86_64-linux-gnu:$R/lib/x86_64-linux-gnu:$runtime_tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu FONTCONFIG_FILE=$runtime_tools/browser-libs/fonts.conf
export CH=${CH:-$(ls -d $runtime_tools/browsers/chromium-*/chrome-linux64/chrome | tail -1)}
export PW=${PW:-$(ls -d $PWD/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | tail -1)}
exec "$runtime_tools/node/bin/node" tools/ui-check/sweep.cjs
