#!/usr/bin/env bash
set +x
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
export PYTHONDONTWRITEBYTECODE=1
set -a
. "${SLIMTEAM_DEV_DIR:-$HOME/Foodautoteam}/.env.ui-check"
set +a
exec "$root/.venv/bin/python" "$root/scripts/smoke.py" "$@"
