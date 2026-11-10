#!/bin/bash
# Run before `systemctl --user restart slimteam-{local,demo-api,worker}` or a reboot.
# Exit 0 = safe to restart. Changes nothing.
set -u
cd /home/vishnia/Foodautoteam || exit 2
fail=0
if [ -f .env.database ]; then set -a; . ./.env.database; set +a; else echo "БД: нет .env.database"; fail=1; fi
cur=$(.venv/bin/python -m alembic -c alembic.ini current 2>/dev/null | awk '{print $1}' | tail -1)
head=$(.venv/bin/python -m alembic -c alembic.ini heads 2>/dev/null | awk '{print $1}' | tail -1)
if [ -z "$cur" ] || [ "$cur" != "$head" ]; then echo "СХЕМА: БД '$cur', код '$head' — применить миграцию владельцем БД через сокет (см. docs/postgresql-production.txt)"; fail=1; fi
if ! .venv/bin/python -c 'import apps.api.main, apps.worker.main, apps.worker.marketplace_cron, apps.worker.finance_sources_main' >/dev/null 2>&1; then echo "ИМПОРТ: дерево не загружается (python -c 'import apps.api.main')"; fail=1; fi
for p in $(pgrep -f 'next(/dist/bin/next)? build' 2>/dev/null); do
  cwd=$(readlink /proc/"$p"/cwd 2>/dev/null)
  case "$cwd" in "$PWD/apps/web") echo "СБОРКА: next build PID $p в $cwd — сборки только в .tools/public-demo/candidate-*"; fail=1;; esac
done
[ -s .tools/public-demo/release/apps/web/.next/BUILD_ID ] || { echo "РЕЛИЗ: нет BUILD_ID в .tools/public-demo/release"; fail=1; }
n=$(pgrep -fc 'python -m pytest' 2>/dev/null); [ "${n:-0}" = 0 ] || echo "ВНИМАНИЕ: $n процессов pytest (чужие прогоны или зависшие)"
for u in foodautoteam-postgresql slimteam-demo-api slimteam-demo-web slimteam-local slimteam-worker slimteam-finance-sources slimteam-ai slimteam-postgres-backup.timer; do
  systemctl --user is-enabled -q "$u" 2>/dev/null || { echo "АВТОЗАПУСК: $u не enabled"; fail=1; }
done
[ "$fail" = 0 ] && echo "OK: схема $cur, импорт, сборки, релиз, автозапуск"
exit $fail
