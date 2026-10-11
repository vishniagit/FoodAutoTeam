# PostgreSQL: проверка схемы v0.25

2026-10-06: revision `ae7825934a51`, предыдущая `dbe14c7c2a10`.
Рабочая SQLite БД и production API не изменялись. Portable PostgreSQL 17.11
запущен только на loopback `127.0.0.1:55432`; каждый тест миграции использовал
собственную UUID-схему. Временные пароли и session.json не публикуются.

Проверено:

- 16 migration tests прошли на SQLite и PostgreSQL: пустой downgrade/upgrade,
  отказ downgrade при данных в каждой из трёх таблиц и паре map/version,
  прямые SQL UPDATE/DELETE immutable evidence, ORM snapshot guards.
- `compare_metadata` не нашёл расхождений; индексы и unique constraints совпали.
- Четыре существующих PostgreSQL теста и disposable base/head roundtrip прошли.
  SQL UPDATE/DELETE отвергнуты для RFQ events, expiry milestones,
  process-map versions и dashboard snapshots.
- 42 теста dashboard history и проверок безопасности restore прошли; Ruff прошёл.

Synthetic logical dump/restore сохранил точный Decimal, revision и записи
11 таблиц, включая process_maps, process_map_versions, dashboard_snapshots.
Десять попыток SQL-изменения audit/evidence после restore отвергнуты.
Обе базы успешного прогона удалены только после совпадения исходного OID.

Артефакты успешного прогона:

- `artifacts/backups/postgres-test-5d8a2583f22d4c7eb9c2a0a3009823f4.json`
- `artifacts/backups/postgres-test-5d8a2583f22d4c7eb9c2a0a3009823f4.dump`, 216502 байт.
- SHA-256: `30d2d86d61561f20f970ee4e7e5d42ffd414af6d90c192b47e112398f6ad1882`.

Первый restore-прогон `1ffd13626c204da8a1cb6101921ffa75` проверил данные,
но получил timeout10 с при удалении тестовых баз во время forced checkpoint.
Его report сохраняет `status=failed`; эти UUID-базы оставлены в принадлежащем
проверке временном кластере, поскольку старый report не сохранял исходные OID.
Теперь cleanup имеет ограничение30 с и сохраняет созданные OID для диагностики.
Повторный последовательный прогон прошёл полностью. Owned сервер PID22752
штатно остановлен; cluster data/logs сохранены.

Это проверка локального synthetic dataset на одной версии PostgreSQL.
Она не доказывает production PITR/WAL/offsite restore, реальные RPO/RTO,
корпоративную приёмку процессов, качество реальных метрик или hosted CI.
