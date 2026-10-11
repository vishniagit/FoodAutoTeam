# PostgreSQL: synthetic logical backup и восстановление

`python -m scripts.check_postgres_restore` проверяет custom-format logical dump
только на локальном тестовом PostgreSQL. Источник — новая synthetic database,
а не существующая рабочая база. Скрипт не реализует production backup service.

## Что делает проверка

`TEST_DATABASE_URL` должен указывать на control database `postgres`, иметь driver
`postgresql+psycopg`, literal loopback host `127.0.0.1` или `::1`, явный test port и
credentials. Query overrides запрещены. `DATABASE_URL` не читается. Создаются две
новые базы `backup_source_<uuid>` и `backup_restore_<uuid>`; ранее существовавшие
business databases не являются источником или назначением.

В первой базе выполняется миграция до head и записываются synthetic строки SKU,
задачи, поставщика, документа качества, RFQ, его события, milestone и audit.
`pg_dump -Fc` сохраняет полный logical dump в `artifacts/backups/postgres-test-<uuid>.dump`.
`pg_restore --single-transaction --exit-on-error --no-owner --no-privileges`
восстанавливает его в отдельную пустую базу. Dump не фильтруется и не переписывается.

Проверяются Alembic head, полное совпадение записей восьми непустых таблиц, два
tenant, точный Decimal `999999999999.99`, audit/evidence и шесть отказов direct SQL
UPDATE/DELETE восстановленных append-only таблиц. После отказов записи снова
сравниваются с исходными. JSON report содержит counts, checksum, размер и исход
очистки, без credentials и содержимого исходных SQL/CLI ошибок.

В `finally` имена проверяются по строгому prefix+UUID и списку именно созданных
этим запуском баз; текущий database OID должен совпасть с записанным при создании.
Завершаются соединения только этих двух баз. При смене OID удаление отклоняется.
Dump и report сохраняются в игнорируемом `artifacts/`. Сам portable server
останавливается отдельной командой runner; при проверке этой сессии он остановлен.

## Повторить на portable test server

Из workspace PowerShell:

```powershell
./scripts/test_postgres_local.ps1 -Mode Start
# Start печатает путь уникального session.json и PID; пароль не печатается.
$testSession = Get-Content '<выведенный путь>/session.json' -Raw | ConvertFrom-Json
$env:TEST_DATABASE_URL = "postgresql+psycopg://slimteam_test:$($testSession.password)@127.0.0.1:$($testSession.port)/postgres"
try {
    ./.venv/Scripts/python.exe -m scripts.check_postgres_restore
} finally {
    Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
    ./scripts/test_postgres_local.ps1 -Mode Stop -SessionPath '<тот же путь>/session.json'
}
```

Binaries по умолчанию: `.tools/postgresql/pgsql/bin`. Можно явно задать `PG_BIN` на
другой установленный официальный Windows PostgreSQL bin directory. Скрипт
использует `pg_dump.exe`/`pg_restore.exe`, проверяет version output и ограничивает
каждый CLI процесс 60 секундами, connection timeout пятью секундами. Пароль
передаётся только через отдельный subprocess env `PGPASSWORD`; connection URL или
password отсутствуют в CLI argv. Inherited `PGHOST`, `PGOPTIONS`, `PGSERVICE` и
прочие connection overrides в CLI env не передаются.

Официальные основания: [pg_dump custom format](https://www.postgresql.org/docs/17/app-pgdump.html),
[pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html),
[libpq environment variables](https://www.postgresql.org/docs/17/libpq-envars.html).
`PGPASSWORD` выбран здесь для одноразового synthetic test credential; PostgreSQL
указывает, что environment может быть доступно другим процессам на некоторых ОС.
Это не рекомендация хранения реальных production паролей. Источник dump доверенный
и создан этим скриптом; arbitrary untrusted dumps могут выполнять SQL источника.

## Evidence 6 октября 2026

PostgreSQL 17.11 / pg_dump 17.11, v0.24 head `dbe14c7c2a10`: logical restore прошёл.
Counts: SKU2, task1, supplier1, quality document1, RFQ1, RFQ event1, milestone1,
audit1. Decimal совпал; шесть append-only mutation attempts отклонены. Обе test
базы удалены с проверкой OID. Owned portable PID23076 штатно остановлен.

Артефакты:

- `artifacts/backups/postgres-test-ee362bf3013244abad2661e4c33b7bc6.dump`, 206717 байт.
- `artifacts/backups/postgres-test-ee362bf3013244abad2661e4c33b7bc6.json`.
- SHA256 dump: `fb3974a360bac806721e6eba48130c2a69332d0ae8a9fb695fdd288f120f4358`.

## Ограничения

Проверена текущая схема и ограниченный synthetic dataset на той же версии
PostgreSQL, а не все реальные бизнес-состояния и concurrent writes в момент dump.
Logical dump не включает global roles/tablespaces; ACL/ownership намеренно не
восстанавливаются этой проверкой. Physical backup/WAL, PITR, encryption, offsite
storage, scheduled backup, retention и фактические RPO/RTO не реализованы этим
скриптом. Реальные объёмы, production credentials, отдельный restore host,
совместимость другой версии, monitoring/alerts и регулярный disaster recovery
exercise требуют отдельной серверной приёмки.
