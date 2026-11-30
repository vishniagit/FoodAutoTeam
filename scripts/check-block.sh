#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PATH="$PWD/.tools/node/bin:$PWD/.tools/pnpm/node_modules/.bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
exec "${BLOCK_CHECK_PYTHON:-.venv/bin/python}" tools/blocks/check.py run "$@"
