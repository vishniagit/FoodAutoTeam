# PostgreSQL: проверка схемы v0.29

2026-10-06: revision `b32749dc15af`, предыдущая `e309c5d217b8`.
Добавлены receipt_evidence и lot_charge_allocations. SQLite/PG SQL triggers
запрещают UPDATE/DELETE обеих таблиц и фотографий с object_type=receipt.
Изменение classification в receipt или из receipt также запрещено;
остальные attachment записи сохраняют прежнее поведение.
Downgrade до любого DDL проверяет обе новые таблицы и receipt attachments.

Использован новый owned PostgreSQL17.11 PID3448 на 127.0.0.1:55432,
UUID-схемы и две новые UUID-базы. Рабочую БД этим PG-прогоном не меняли.
Пароли и URL с credentials не публиковались.

- 96 migration/history/restore safety tests v25–v29 прошли на SQLite и PG.
- После исправления portable PG Cyrillic case search все 10 search tests прошли
  (5 SQLite + 5 PG); первый общий запуск сохраняет 105 PASS/1 search FAIL.
- Четыре existing PG tests и полный disposable base/head roundtrip прошли.
- Прямые UPDATE/DELETE evidence проверены для девяти таблиц, включая receipt photos.
- 30 allocation API/calculation tests и Ruff прошли отдельно: точное сохранение
  копеек, declared weight, CAS/idempotency, tenant chain, rollback и bounded options.
- Lock order Order → SKU → Receipt проверен через SQLAlchemy execution hook;
  Supplier labels не блокируются. Это проверка порядка, не нагрузочный benchmark.

Synthetic dump/restore сравнил 18 таблиц, Decimal и JSON/binary evidence.
После restore отвергнуты 20 UPDATE/DELETE audit/evidence; обе UUID-базы
успешного прогона удалены после проверки исходных OID. Owned PID3448 остановлен.

Артефакты успешного прогона:

- `artifacts/backups/postgres-test-e7bc8d34bff94fb1974235aab5826bc5.json`
- `artifacts/backups/postgres-test-e7bc8d34bff94fb1974235aab5826bc5.dump`, 237671 байт.
- SHA-256: `87bcfe9d51a1fdad1201bcc03c51b2762813a62a32b72541c528469c0b159d06`.

Первый restore `c6dc354d13294c028944b93064e13c76` сохраняет status=failed:
данные и 20 guards прошли, но cleanup source DB получил timeout.
Точная synthetic source DB удалена отдельно после проверки исходного OID65158;
restore DB удалена первым run. Повторный полный restore прошёл. Failed report не изменён.

Это локальная synthetic logical backup/restore проверка. Production PITR/WAL,
offsite backup, корпоративные RPO/RTO и приёмка реальных данных не подтверждались.
Распределения сохраняют ручное свидетельство, не изменяют LotCost или ledger.
