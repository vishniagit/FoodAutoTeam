# PostgreSQL: проверка схемы v0.28

2026-10-06: revision `e309c5d217b8`, предыдущая `f6a237bc8910`.
Добавлены import_defects и import_defect_decisions. Уникальный tenant/fingerprint
сохраняет идентичность дефекта; decisions защищены ORM и SQLite/PG SQL triggers.
Downgrade проверяет обе таблицы до удаления guards/DDL, с сериализацией записей.

Проверка использовала новый owned PostgreSQL17.11 на 127.0.0.1:55432,
UUID-схемы и две новые UUID-базы для каждого restore. Пароли не публиковались.
Рабочую БД/production API этим PG-прогоном не меняли; live SQLite migration
выполнялась отдельно владельцем проекта.

Проверено:

- 72 migration/restore safety tests (v25–v28) прошли на SQLite и реальном PG.
- Current metadata, индексы и unique constraints совпали; исторические tests
  исключают только будущие таблицы/колонку, сохраняя свои evidence proofs.
- UPDATE/DELETE decisions отвергаются; downgrade populated queue/decisions
  запрещён; SQL-ошибка decisions откатывает изменение mutable queue.
- Четыре существующих PG tests и полный disposable base/head roundtrip прошли.
- 39 API/SKU regression tests прошли отдельно: repeat/config/stale sources,
  tenant/employee/roles, task CAS против конкурирующего assignment, privacy
  SELECT projection, audit rollback и malformed XLSX. Ruff прошёл.

Synthetic dump/restore сравнил 15 таблиц, exact Decimal, digest JSON sections,
source fingerprints и immutable defect decisions. После restore 14 прямых
UPDATE/DELETE audit/evidence отвергнуты. Обе UUID DB успешного прогона удалены
с подтверждением исходных OID. Owned PG PID21376 штатно остановлен.

Успешные артефакты:

- `artifacts/backups/postgres-test-68d0918e622d4d539ccfc70ef912009c.json`
- `artifacts/backups/postgres-test-68d0918e622d4d539ccfc70ef912009c.dump`, 229363 байт.
- SHA-256: `54dfa066efa60acee6794bedfb847216323662e1df0700b248af368d3c43b571`.

Первый run `2f6955c4764346fcb9b7df9801e84897` сохраняет status=failed:
данные/14 guards прошли, но cleanup первой DB получил OperationalError timeout.
Её точная UUID DB затем удалена отдельно после подтверждения исходного OID52418;
вторая была удалена самим первым run. Повторный полный run прошёл без ошибок.
Не скрываем cleanup failure и не меняем его исходный report.

Это synthetic локальный logical restore, без production PITR/WAL/offsite,
реальных RPO/RTO и корпоративной сверки матрицы≈84/277. Неопознанные комплекты
без явного bundle mapping/фактов не выдумываются; это остаётся вне этой очереди.
