# PostgreSQL: проверка схемы v0.27

2026-10-06: revision `f6a237bc8910`, предыдущая `c871df3e90a2`.
Добавлена nullable JSON колонка digest_deliveries.sections без backfill.
Прямые ADD/DROP COLUMN сохраняют существующие SQL append-only triggers;
SQLite требует DROP COLUMN >=3.35. Downgrade блокируется при любом SQL nonnull
sections, включая JSON null, пустые объект/массив. Перед проверкой берётся
PG ACCESS EXCLUSIVE lock; SQLite write transaction открывается no-row UPDATE.
Python None в модели JSON(none_as_null=True) сохраняется как SQL NULL.

Рабочая БД и production API этой проверкой не менялись. Новый owned PostgreSQL
17.11 запущен на 127.0.0.1:55432; миграционные тесты использовали UUID-схемы.
Пароли передавались через временную TEST_DATABASE_URL и не публикуются.

Проверено:

- 40 focused tests v26/v27/restore safety прошли на SQLite и PostgreSQL.
- Затем 16 v27 tests прошли повторно, включая добавленный Python None/SQL NULL
  случай. Legacy rows сравниваются целиком до/после upgrade/downgrade.
- Полный current metadata compare не нашёл дрейфа. Исторический v26 сравнивает
  прежнюю схему, исключая только будущую sections column; guards сохранены.
- Четыре existing PG tests и полный disposable base/head roundtrip прошли.
- Ruff для миграции, tests и restore script прошёл.

Synthetic logical backup/restore сравнил 13 таблиц, точный Decimal, revision
и JSON sections content. Двенадцать прямых UPDATE/DELETE audit/evidence
после restore отвергнуты. Обе UUID testDB удалены с проверкой исходных OID.

Артефакты:

- `artifacts/backups/postgres-test-ca8420a659a546adb5608154708f37eb.json`
- `artifacts/backups/postgres-test-ca8420a659a546adb5608154708f37eb.dump`, 222859 байт.
- SHA-256: `8d4ad53575a6100eba667843f171da57995ca494d8a3bee5b9d7c6bba0ea096f`.

Owned сервер PID132 штатно остановлен; data/logs сохранены.
Это локальные synthetic проверки, без утверждений о production PITR/WAL,
offsite restore, реальных RPO/RTO или hosted CI. Live миграция — отдельный шаг.
