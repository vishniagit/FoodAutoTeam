# PostgreSQL: проверка схемы v0.26

2026-10-06: revision `c871df3e90a2`, предыдущая `ae7825934a51`.
Рабочая SQLite БД и production API этой проверкой не изменялись.
PostgreSQL 17.11 запущен на loopback `127.0.0.1:55432` в новом owned cluster.
Каждый тест использовал отдельную UUID-схему; backup/restore — две новые UUID-базы.
Пароли не публикуются и передавались через временную TEST_DATABASE_URL.

Проверено:

- 42 теста v25/v26 migration и restore safety прошли на SQLite и PostgreSQL.
  Из них 14 v26 случаев: metadata/индексы/unique constraints, пустой roundtrip,
  запрет downgrade при данных в каждой таблице и их паре, SQL/ORM UPDATE/DELETE,
  rollback изменения расписания при запрещённом изменении delivery.
- V26 compare_metadata всей актуальной Base не нашёл расхождений.
  Историческая v25 проверка исключает только две будущие digest-таблицы.
- Четыре существующих PostgreSQL теста и полный base/head roundtrip прошли.
  Прямые изменения пяти evidence таблиц запрещены после новой миграции.
- Ruff для миграции, focused tests и обоих PostgreSQL скриптов прошёл.

Synthetic logical dump/restore сохранил revision, точный Decimal и данные
13 таблиц, включая digest_schedules и digest_deliveries. После восстановления
12 попыток UPDATE/DELETE audit/evidence отвергнуты. Обе тестовые базы удалены
только после подтверждения исходных OID.

Артефакты:

- `artifacts/backups/postgres-test-76fa597cd32048049b8eba559f81be6a.json`
- `artifacts/backups/postgres-test-76fa597cd32048049b8eba559f81be6a.dump`, 222775 байт.
- SHA-256: `76bf51f0fb454441f8bd165dbfc34db1e94d027e81382a552c89146b6d339c99`.

Первая попытка roundtrip выявила слишком длинное синтетическое значение
frequency (fixture, не ошибка схемы). Генератор ограничен длиной колонки;
повторный полный roundtrip прошёл. Owned сервер PID2492 штатно остановлен;
его data/logs сохранены. Рабочая миграция применяется отдельно владельцем проекта.

Это локальная проверка synthetic данных на PostgreSQL 17.11, без утверждений
о production PITR/WAL/offsite restore, реальных RPO/RTO или hosted CI.
