#!/usr/bin/env bash
# See docs/platform/OPERATIONS.md for the PostgreSQL and browser checks.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.tools/node/bin:$PWD/.tools/pnpm/node_modules/.bin:$PATH"

pnpm typecheck
pnpm lint
pnpm build
pnpm test:web --maxWorkers=2
pnpm --dir apps/platform help:coverage --strict
if [[ "${1:-}" != --quick ]]; then
  scripts/run-pytest.sh
fi
