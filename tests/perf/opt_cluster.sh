#!/usr/bin/env bash
# Own one PostgreSQL cluster for a series of measurements on the same data.
set -euo pipefail
case "${1:-}" in start|stop) ;; *) echo 'Usage: opt_cluster.sh start|stop /tmp/codex-OPT-NAME [as-of] [page-bytes]' >&2; exit 2;; esac
if [[ ! "${2:-}" =~ ^/tmp/codex-OPT-[a-zA-Z0-9_-]+$ || -L "$2" ]]; then
  echo 'Use a private /tmp/codex-OPT-NAME directory' >&2
  exit 2
fi
cd "$(dirname "$0")/../.."
root="$2"
runtime="$PWD/.tools/postgresql/runtime/usr"
pg_bin="${OPT_PG_BIN:-$runtime/lib/postgresql/18/bin}"
pg_share="${OPT_PG_SHARE:-$runtime/share/postgresql/18}"
export LD_LIBRARY_PATH="${OPT_PG_LIB:-$runtime/lib/x86_64-linux-gnu}"
export TMPDIR="$root"
url="postgresql+psycopg://opt_perf@/opt_perf?host=$root/socket"
export PYTHONDONTWRITEBYTECODE=1
if [[ "$1" == stop ]]; then
  "$pg_bin/pg_ctl" -D "$root/data" -m fast -w stop
  exit
fi
day="${3:-$(TZ=Europe/Moscow date +%F)}"
page_bytes="${4:-256}"
[[ "$page_bytes" =~ ^[1-9][0-9]{0,4}$ ]]
mkdir -m 700 "$root"
mkdir -m 700 "$root/socket"
trap '"$pg_bin/pg_ctl" -D "$root/data" -m fast -w stop >> "$root/postgres.log" 2>&1 || true' ERR
env -i PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" TMPDIR="$TMPDIR" LC_ALL=C TZ=UTC \
  "$pg_bin/initdb" -D "$root/data" -L "$pg_share" -U opt_perf --auth-local=trust --auth-host=reject \
  --no-locale -E UTF8 --no-sync > "$root/initdb.log"
"$pg_bin/pg_ctl" -D "$root/data" -l "$root/postgres.log" -o \
  "-c listen_addresses='' -k $root/socket -c unix_socket_permissions=0700 -c jit=off -c shared_buffers=64MB -c max_connections=20 -c max_locks_per_transaction=1024 -c statement_timeout=120000" -w start
env -i PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" \
  "$pg_bin/createdb" -h "$root/socket" -U opt_perf opt_perf
env -i PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" TMPDIR="$TMPDIR" PYTHONDONTWRITEBYTECODE=1 \
  DATABASE_URL="$url" .venv/bin/python -m alembic upgrade head > "$root/migration.log" 2>&1
day0="$(date -u -d "$day yesterday" +%F)"
env -i PATH="$PATH" LD_LIBRARY_PATH="$LD_LIBRARY_PATH" "$pg_bin/psql" -X -h "$root/socket" -U opt_perf -d opt_perf \
  -v ON_ERROR_STOP=1 -v day0="$day0" -v page_bytes="$page_bytes" -f tests/perf/opt_seed.sql > "$root/seed.log" 2>&1
printf '%s\n' "$url"
