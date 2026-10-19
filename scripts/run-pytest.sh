#!/bin/bash
# pytest with its temp dirs on disk (not in the tmpfs /tmp), one dir per run, removed afterwards.
# Usage: scripts/run-pytest.sh [pytest args]   e.g. scripts/run-pytest.sh tests/test_telegram_report.py
set -uo pipefail
cd "$(dirname "$0")/.."
base=.tools/pytest-tmp/$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$base"
.venv/bin/python -m pytest -q --basetemp="$base" "$@"
status=$?
rm -rf "$base"
exit $status
