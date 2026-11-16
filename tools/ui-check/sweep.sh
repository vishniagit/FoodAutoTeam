#!/usr/bin/env bash
# Full visual sweep: bash tools/ui-check/sweep.sh  (env: BASE ROLES WIDTHS THEMES ROUTES OUT, <ROLE>_LOGIN/_PASSWORD)
set -euo pipefail
cd "$(dirname "$0")/../.."
R=$PWD/.tools/browser-libs/root
export LD_LIBRARY_PATH=$R/usr/lib/x86_64-linux-gnu:$R/lib/x86_64-linux-gnu:$PWD/.tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu FONTCONFIG_FILE=$PWD/.tools/browser-libs/fonts.conf
export CH=${CH:-$(ls -d $PWD/.tools/browsers/chromium-*/chrome-linux64/chrome | tail -1)}
export PW=${PW:-$(ls -d $PWD/node_modules/.pnpm/playwright-core@*/node_modules/playwright-core | tail -1)}
exec .tools/node/bin/node tools/ui-check/sweep.cjs
